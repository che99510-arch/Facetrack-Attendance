"""
Attendance service.

mark_attendance()       — compatibility shim (creates observations); used by
                          the existing recognition task until M3 recognition
                          task rewrite.
finalize_session()      — delegates to FinalizationService.
verify_observation()    — lecturer accepts/rejects a pending observation.
override_record()       — creates an audited AttendanceOverride and updates
                          the record status.
"""
import logging
from django.utils import timezone
from django.db import transaction
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

logger = logging.getLogger('facetrack')


class AttendanceService:

    @staticmethod
    @transaction.atomic
    def record_observation(session, student_id: str, confidence: float,
                           source: str = 'auto_high', observed_at=None,
                           enforce_dedup: bool = False, dedup_window_seconds=None,
                           skip_broadcast: bool = False):
        """
        Persist an AttendanceObservation.  This replaces the old mark_attendance
        single-detection pattern.  The recognition task calls this on every frame.

        When ``enforce_dedup`` is True, duplicate observations for the same
        ``(session, student)`` within ``dedup_window_seconds`` are suppressed
        (returning the existing observation after merging the live interval).
        """
        from .models import AttendanceObservation, AttendancePolicy
        from apps.students.models import Student
        from datetime import timedelta

        try:
            student = Student.objects.get(id=student_id)
        except Student.DoesNotExist:
            logger.error(f'Student {student_id} not found during observation')
            return None

        policy = AttendancePolicy.for_session(session)
        ts = observed_at or timezone.now()

        # Confidence & margin routing (spec §9 & Phase 4 margin check)
        if source == 'auto_low':
            if confidence >= policy.low_confidence_threshold:
                verification_state = AttendanceObservation.VerificationState.UNVERIFIED
                obs_source = 'auto_low'
            else:
                return None
        elif confidence >= policy.high_confidence_threshold:
            verification_state = AttendanceObservation.VerificationState.ACCEPTED
            obs_source = 'auto_high'
        elif confidence >= policy.low_confidence_threshold:
            verification_state = AttendanceObservation.VerificationState.UNVERIFIED
            obs_source = 'auto_low'
        else:
            # Below low threshold: not an observation (unknown face handled elsewhere)
            return None

        if enforce_dedup:
            window_sec = (
                int(dedup_window_seconds)
                if dedup_window_seconds is not None
                else getattr(policy, 'dedup_window_seconds', 15)
            )
            if window_sec > 0:
                cutoff = ts - timedelta(seconds=window_sec)
                recent = (
                    AttendanceObservation.objects.filter(
                        session=session,
                        student=student,
                        observed_at__gte=cutoff,
                        observed_at__lte=ts,
                    )
                    .order_by('-observed_at')
                    .first()
                )
                if recent is not None:
                    # Merge into the active interval without duplicating observation
                    AttendanceService._touch_live_interval(
                        session, student, ts, policy, recent.verification_state
                    )
                    return recent

        obs = AttendanceObservation.objects.create(
            session=session,
            student=student,
            observed_at=ts,
            confidence_score=confidence,
            source=obs_source,
            verification_state=verification_state,
        )

        # Update live interval in real-time
        AttendanceService._update_live_interval(session, student, obs, policy)
        if not skip_broadcast:
            AttendanceService._broadcast_observation(session, obs, student)

        return obs

    @staticmethod
    @transaction.atomic
    def _touch_live_interval(session, student, observed_at, policy, verification_state):
        """Extend or open a live PresenceInterval at ``observed_at`` (for deduplicated frames)."""
        from .models import PresenceInterval
        from datetime import timedelta

        gap = timedelta(seconds=policy.absence_gap_seconds)
        cutoff = observed_at - gap

        open_interval = PresenceInterval.objects.filter(
            session=session, student=student, is_open=True
        ).order_by('-last_seen_at').first()

        if open_interval and open_interval.last_seen_at >= cutoff:
            if observed_at > open_interval.last_seen_at:
                open_interval.last_seen_at = observed_at
                open_interval.save(update_fields=['last_seen_at', 'updated_at'])
            return open_interval

        if open_interval:
            open_interval.is_open = False
            open_interval.closed_at = open_interval.last_seen_at + gap
            open_interval.save(update_fields=['is_open', 'closed_at', 'updated_at'])

        return PresenceInterval.objects.create(
            session=session,
            student=student,
            arrived_at=observed_at,
            last_seen_at=observed_at,
            is_open=True,
            verification_state=verification_state,
        )

    @staticmethod
    @transaction.atomic
    def _update_live_interval(session, student, observation, policy):
        """Open or extend/merge the live PresenceInterval for real-time monitoring."""
        return AttendanceService._touch_live_interval(
            session, student, observation.observed_at, policy, observation.verification_state
        )

    @staticmethod
    @transaction.atomic
    def verify_observation(observation, accepted: bool, verified_by):
        """Lecturer accepts or rejects a pending (auto_low) observation."""
        from .models import AttendanceObservation, PresenceInterval

        if observation.verification_state != AttendanceObservation.VerificationState.UNVERIFIED:
            raise ValueError('Observation is not pending verification.')

        observation.verification_state = (
            AttendanceObservation.VerificationState.ACCEPTED
            if accepted else
            AttendanceObservation.VerificationState.REJECTED
        )
        observation.verified_by = verified_by
        observation.verified_at = timezone.now()
        observation.save(update_fields=[
            'verification_state', 'verified_by', 'verified_at'])

        # Synchronize live PresenceInterval verification state
        intervals = PresenceInterval.objects.filter(
            session=observation.session,
            student=observation.student,
            arrived_at__lte=observation.observed_at,
            last_seen_at__gte=observation.observed_at,
        )
        if accepted:
            intervals.update(verification_state=AttendanceObservation.VerificationState.ACCEPTED)
        else:
            # Only mark interval rejected if no other accepted/unverified observations cover it
            still_covered = AttendanceObservation.objects.filter(
                session=observation.session,
                student=observation.student,
                verification_state__in=[
                    AttendanceObservation.VerificationState.ACCEPTED,
                    AttendanceObservation.VerificationState.UNVERIFIED,
                ],
                observed_at__gte=observation.observed_at,
            ).exists()
            if not still_covered:
                intervals.update(verification_state=AttendanceObservation.VerificationState.REJECTED)
        return observation

    @staticmethod
    @transaction.atomic
    def override_record(record, new_status: str, reason: str, overridden_by):
        """
        Apply a manual override to a finalized attendance record.
        The original status is preserved in AttendanceOverride (spec §12).
        """
        from apps.audit.models import AttendanceOverride

        previous_status = record.status
        AttendanceOverride.objects.create(
            user=overridden_by,
            institution=record.session.institution,
            student=record.student,
            session=record.session,
            previous_status=previous_status,
            updated_status=new_status,
            reason=reason,
        )

        record.status = new_status
        record.is_overridden = True
        record.save(update_fields=['status', 'is_overridden', 'updated_at'])

        from .models import AttendanceRecord
        approved_count = AttendanceRecord.objects.filter(
            session=record.session,
            status__in=[AttendanceRecord.Status.PRESENT, AttendanceRecord.Status.LATE],
        ).count()
        record.session.total_approved = approved_count
        record.session.save(update_fields=['total_approved'])

        logger.info(
            f'Override: {record.student_id} session {record.session_id}: '
            f'{previous_status} → {new_status} by {overridden_by.id}')
        return record

    @staticmethod
    def finalize_session(session, finalized_by=None):
        """Delegate to FinalizationService."""
        from .finalization import FinalizationService
        return FinalizationService.finalize_session(session, finalized_by)

    # ── Legacy shim (used by old recognition task) ──────────────────────
    @staticmethod
    @transaction.atomic
    def mark_attendance(session, student_id: str, confidence: float,
                        method: str, requires_review: bool = False):
        """
        Compatibility shim — translates the old single-detection call into
        an observation.  Removed in the M3 recognition task rewrite.
        """
        source = 'auto_low' if requires_review else 'auto_high'
        return AttendanceService.record_observation(session, student_id,
                                                    confidence, source)

    @staticmethod
    def approve_record(record, approved_by):
        """Legacy approval → override to 'present' + notify the student."""
        record = AttendanceService.override_record(
            record, 'present', 'Lecturer approved', approved_by)
        from apps.notifications.services import NotificationService
        NotificationService.notify_attendance_approved(record)
        return record

    @staticmethod
    def reject_record(record, rejected_by, reason: str = ''):
        """Legacy rejection → override to 'absent' + notify the student."""
        record = AttendanceService.override_record(
            record, 'absent', reason or 'Lecturer rejected', rejected_by)
        from apps.notifications.services import NotificationService
        NotificationService.notify_attendance_rejected(
            record, reason or 'Lecturer rejected')
        return record

    @staticmethod
    def bulk_approve_session(session, approved_by):
        from .models import AttendanceRecord
        pending = AttendanceRecord.objects.filter(
            session=session,
            status=AttendanceRecord.Status.PENDING_VERIFICATION)
        count = 0
        for record in pending:
            AttendanceService.approve_record(record, approved_by)
            count += 1
        return count

    @staticmethod
    def _broadcast_observation(session, observation, student):
        try:
            from .models import AttendanceRecord
            record = AttendanceRecord.objects.filter(
                session=session, student=student
            ).only('id').first()
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f'session_{session.id}',
                {
                    'type': 'attendance_update',
                    'data': {
                        'id': str(record.id) if record else str(observation.id),
                        'observation_id': str(observation.id),
                        'record_id': str(record.id) if record else None,
                        'session_id': str(session.id),
                        'student_id': str(student.id),
                        'student_name': student.full_name,
                        'student_number': student.student_id,
                        'confidence': observation.confidence_score,
                        'source': observation.source,
                        'requires_review': (
                            observation.verification_state == 'unverified'),
                        'timestamp': timezone.now().isoformat(),
                    }
                }
            )
        except Exception as e:
            logger.error(f'Attendance broadcast failed: {e}')

    # ── Compatibility alias kept for existing tests ─────────────────────
    @staticmethod
    def _broadcast_attendance_update(session, record, student):
        pass
