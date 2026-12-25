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

        # Use frozen session roster snapshot when present so later SMS syncs
        # cannot retroactively alter finalized attendance. Fall back to live
        # CourseRegistration only for legacy sessions without a snapshot.
        from apps.sessions.services import SessionRosterService
        frozen_snapshots = SessionRosterService.get_frozen_students(session)
        if frozen_snapshots is not None:
            roster_students = [(snap.student, snap) for snap in frozen_snapshots]
        else:
            registrations = CourseRegistration.objects.filter(
                course=session.course,
                institution=session.institution,
                status='enrolled',
            ).select_related('student')
            roster_students = [(reg.student, None) for reg in registrations]

        records_created = 0
        records_updated = 0

        for student, snap in roster_students:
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

        # Lock the session and keep summary counters in sync with finalized records
        session.status = AttendanceSession.Status.FINALIZED
        session.end_time = session.end_time or session_end
        session.total_approved = AttendanceRecord.objects.filter(
            session=session,
            status__in=[AttendanceRecord.Status.PRESENT, AttendanceRecord.Status.LATE],
        ).count()
        session.save(update_fields=['status', 'end_time', 'total_approved'])

        # Issue immutable versioned receipt (v1) for finalized session
        receipt_summary = None
        try:
            from apps.audit.receipts import SessionReceiptService
            receipt = SessionReceiptService.issue_receipt(
                session,
                receipt_type='session_finalization',
                issued_by=finalized_by,
                reason='Session attendance finalized',
            )
            receipt_summary = {
                'id': str(receipt.id),
                'receipt_number': receipt.receipt_number,
                'version': receipt.version,
                'canonical_hash': receipt.canonical_hash,
                'signature_algorithm': receipt.signature_algorithm,
                'supersedes_receipt_id': (
                    str(receipt.supersedes_receipt_id) if receipt.supersedes_receipt_id else None
                ),
            }
        except Exception as e:
            logger.warning(f'Session receipt issuance failed during finalization: {e}')

        result = {
            'session_id': str(session.id),
            'records_created': records_created,
            'records_updated': records_updated,
            'receipt': receipt_summary,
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
