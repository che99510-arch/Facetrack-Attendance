"""
FinalizationService — orchestrates interval computation, record creation,
and session locking (spec §11, §12).

Called when a lecturer/admin finalizes a session.  Can also be re-run
after manual corrections (overrides are recorded in the audit app; this
service re-evaluates the intervals and updates the AttendanceRecord).
"""
import logging
from django.db import transaction
from django.utils import timezone

from .interval_engine import IntervalEngine, ObservationRecord
from .policy_evaluator import evaluate_status

logger = logging.getLogger('facetrack')


class FinalizationService:

    @staticmethod
    @transaction.atomic
    def finalize_session(session, finalized_by=None):
        """
        Compute attendance for every enrolled student in a session, persist
        PresenceIntervals and AttendanceRecords, and mark the session FINALIZED.
        """
        from apps.sessions.models import AttendanceSession
        from apps.attendance.models import (
            AttendancePolicy, AttendanceObservation,
            PresenceInterval, AttendanceRecord)
        from apps.courses.models import CourseRegistration

        if session.status == AttendanceSession.Status.FINALIZED:
            raise ValueError('Session is already finalized.')

        policy = AttendancePolicy.for_session(session)

        # Session time bounds
        session_start = session.start_time
        session_end = session.end_time or timezone.now()

        # All accepted observations for this session
        observations_qs = AttendanceObservation.objects.filter(
            session=session,
            verification_state__in=['unverified', 'accepted'],
        ).select_related('student').order_by('student_id', 'observed_at')

        # Group by student
        from collections import defaultdict
        obs_by_student: dict = defaultdict(list)
        pending_by_student: dict = defaultdict(bool)

        for obs in observations_qs:
            sid = str(obs.student_id)
            obs_by_student[sid].append(ObservationRecord(
                observed_at=obs.observed_at,
                confidence=obs.confidence_score,
                source=obs.source,
            ))
            if obs.verification_state == 'unverified' and obs.source == 'auto_low':
                pending_by_student[sid] = True

        # All registered students for this session's course
        registrations = CourseRegistration.objects.filter(
            course=session.course,
            institution=session.institution,
        ).select_related('student')

        records_created = 0
        records_updated = 0

        for reg in registrations:
            student = reg.student
            sid = str(student.id)
            student_obs = obs_by_student.get(sid, [])

            # Compute intervals
            presence = IntervalEngine.compute(
                observations=student_obs,
                session_start=session_start,
                session_end=session_end,
                absence_gap_seconds=policy.absence_gap_seconds,
            )

            # Persist intervals (delete old ones from a re-finalization)
            PresenceInterval.objects.filter(
                session=session, student=student).delete()

            for iv in presence.intervals:
                PresenceInterval.objects.create(
                    session=session,
                    student=student,
                    arrived_at=iv.arrived_at,
                    last_seen_at=iv.last_seen_at,
                    closed_at=iv.closed_at,
                    is_open=False,
                )

            # Determine status
            status = evaluate_status(
                result=presence,
                policy=policy,
                session_start=session_start,
                session_end=session_end,
                has_pending_verification=pending_by_student.get(sid, False),
            )

            # Determine recognition method
            sources = {o.source for o in student_obs}
            if 'manual' in sources:
                method = 'manual'
            elif len(sources) > 1:
                method = 'mixed'
            elif 'auto_low' in sources or 'lecturer_verified' in sources:
                method = 'lecturer_verified'
            else:
                method = 'auto_high_confidence'

            record, created = AttendanceRecord.objects.update_or_create(
                session=session,
                student=student,
                defaults={
                    'course': session.course,
                    'status': status,
                    'attended_seconds': presence.attended_seconds,
                    'eligible_seconds': presence.eligible_seconds,
                    'attendance_percentage': presence.attendance_percentage,
                    'first_seen_at': presence.first_seen_at,
                    'last_seen_at': presence.last_seen_at,
                    'recognition_method': method,
                },
            )
            if created:
                records_created += 1
            else:
                records_updated += 1

        # Lock the session
        session.status = AttendanceSession.Status.FINALIZED
        session.end_time = session.end_time or session_end
        session.save(update_fields=['status', 'end_time'])

        result = {
            'session_id': str(session.id),
            'records_created': records_created,
            'records_updated': records_updated,
        }

        # Email summary to lecturer (async, never blocks finalization)
        try:
            from apps.notifications.tasks import send_session_summary_email
            send_session_summary_email.delay(str(session.id), result)
        except Exception as e:
            logger.warning(f'Session summary email queuing failed: {e}')

        logger.info(
            f'Session {session.id} finalized by {finalized_by}: '
            f'{records_created} created, {records_updated} updated')

        return result
