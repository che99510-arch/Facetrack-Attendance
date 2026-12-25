"""
Session lifecycle service & immutable frozen session roster snapshots.
"""
import logging
from django.db import transaction
from django.utils import timezone
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

logger = logging.getLogger('facetrack')


class SessionRosterService:
    """
    Freezes an immutable roster snapshot for an AttendanceSession on creation
    or start so subsequent SMS syncs (adding/dropping enrollments or editing
    student details) cannot retroactively alter historical session rosters.
    """

    @staticmethod
    def freeze_roster(session, registrations=None, section_slot=None, force_initial=False):
        """
        Capture frozen SessionRosterSnapshot rows for ``session`` (idempotent).
        Once frozen, existing snapshots are never overwritten.
        """
        from apps.sessions.models import SessionRosterSnapshot
        from apps.courses.models import CourseRegistration, Course

        existing = list(
            SessionRosterSnapshot.objects.filter(session=session)
            .select_related('student')
            .order_by('student_code')
        )
        if existing:
            return existing

        frozen_at = timezone.now()
        entries = []

        if registrations is not None:
            for reg in registrations:
                stu = getattr(reg, 'student', reg)
                crs = getattr(reg, 'course', None)
                slot = getattr(reg, 'section_slot', None) or section_slot
                entries.append((
                    stu,
                    getattr(crs, 'course_code', '') or (session.course.course_code if session.course_id else ''),
                    getattr(slot, 'slot_code', '') if slot else '',
                ))
        elif section_slot is not None:
            codes = [str(c).upper() for c in (section_slot.course_codes or []) if c]
            if section_slot.course_id and section_slot.course and section_slot.course.course_code:
                if section_slot.course.course_code.upper() not in codes:
                    codes.append(section_slot.course.course_code.upper())
            courses_qs = Course.objects.filter(institution=session.institution)
            if codes:
                courses_qs = courses_qs.filter(course_code__in=codes)
            elif session.course_id:
                courses_qs = courses_qs.filter(pk=session.course_id)
            regs = (
                CourseRegistration.objects.filter(
                    institution=session.institution,
                    course__in=courses_qs,
                    status='enrolled',
                )
                .select_related('student', 'course', 'section_slot')
                .order_by('student__student_id')
            )
            seen = set()
            for r in regs:
                if r.student_id in seen:
                    continue
                seen.add(r.student_id)
                entries.append((r.student, r.course.course_code, section_slot.slot_code))
        else:
            regs = (
                CourseRegistration.objects.filter(
                    course=session.course,
                    institution=session.institution,
                    status='enrolled',
                )
                .select_related('student', 'course', 'section_slot')
                .order_by('student__student_id')
            )
            seen = set()
            for r in regs:
                if r.student_id in seen:
                    continue
                seen.add(r.student_id)
                entries.append((
                    r.student,
                    r.course.course_code,
                    r.section_slot.slot_code if r.section_slot else '',
                ))

        snap_objs = []
        for stu, course_code, slot_code in entries:
            snap_objs.append(SessionRosterSnapshot(
                session=session,
                institution=session.institution,
                student=stu,
                student_code=stu.student_id,
                student_name=stu.full_name,
                course_code=course_code,
                external_student_id=stu.external_id or '',
                section_slot_code=slot_code,
                snapshot_version=1,
                frozen_at=frozen_at,
                is_enrolled_at_freeze=True,
            ))

        with transaction.atomic():
            if snap_objs:
                SessionRosterSnapshot.objects.bulk_create(
                    snap_objs, batch_size=200, ignore_conflicts=True,
                )
            frozen_count = SessionRosterSnapshot.objects.filter(session=session).count()
            if frozen_count and session.total_registered != frozen_count:
                session.total_registered = frozen_count
                session.save(update_fields=['total_registered'])

        return list(
            SessionRosterSnapshot.objects.filter(session=session)
            .select_related('student')
            .order_by('student_code')
        )

    @staticmethod
    def get_frozen_students(session):
        """Return frozen SessionRosterSnapshot queryset items, or None for legacy sessions."""
        from apps.sessions.models import SessionRosterSnapshot
        snaps = list(
            SessionRosterSnapshot.objects.filter(session=session)
            .select_related('student')
            .order_by('student_code')
        )
        return snaps if snaps else None


class SessionService:
    """Manages attendance session lifecycle."""

    @staticmethod
    def create_automatic_session(timetable):
        """Create a session automatically from a timetable entry."""
        from apps.sessions.models import AttendanceSession
        from apps.courses.models import CourseRegistration

        today = timezone.localdate()
        now = timezone.now()

        registered_count = CourseRegistration.objects.filter(
            course=timetable.course
        ).count()

        session = AttendanceSession.objects.create(
            institution=timetable.institution,
            timetable=timetable,
            course=timetable.course,
            lecturer=timetable.lecturer,
            classroom=timetable.classroom,
            session_date=today,
            start_time=now,
            scheduled_end_time=_scheduled_end(now, timetable),
            status=AttendanceSession.Status.SCHEDULED,
            trigger_type=AttendanceSession.TriggerType.AUTOMATIC,
            total_registered=registered_count,
        )

        SessionRosterService.freeze_roster(session)

        from apps.notifications.services import NotificationService
        NotificationService.notify_session_opened(session)

        logger.info(f'Auto session created: {session.id} for {timetable.course.course_code}')
        return session

    @staticmethod
    def start_session(session, camera_source=None):
        """Activate a session — begins recognition (ensures frozen roster snapshot)."""
        from apps.sessions.models import AttendanceSession

        if session.status not in (AttendanceSession.Status.SCHEDULED,
                                   AttendanceSession.Status.PAUSED):
            raise ValueError(f'Cannot start session in status: {session.status}')

        if camera_source:
            session.camera_source = camera_source

        session.status = AttendanceSession.Status.ACTIVE
        session.start_time = timezone.now()
        session.save()

        SessionRosterService.freeze_roster(session)

        from apps.embeddings.engine import EmbeddingCache
        EmbeddingCache.preload_course_embeddings(str(session.course_id))

        SessionService._broadcast_status_change(session, 'session_started')
        logger.info(f'Session started: {session.id}')
        return session

    @staticmethod
    def stop_session(session):
        """Stop an active session."""
        from apps.sessions.models import AttendanceSession

        session.status = AttendanceSession.Status.CLOSED
        session.end_time = timezone.now()
        session.save()

        SessionService._broadcast_status_change(session, 'session_stopped')
        logger.info(f'Session stopped: {session.id}')
        return session

    @staticmethod
    def pause_session(session):
        """Pause an active session (recognition halts; session can resume)."""
        from apps.sessions.models import AttendanceSession

        if session.status != AttendanceSession.Status.ACTIVE:
            raise ValueError(f'Cannot pause session in status: {session.status}')
        session.status = AttendanceSession.Status.PAUSED
        session.save()

        SessionService._broadcast_status_change(session, 'session_paused')
        logger.info(f'Session paused: {session.id}')
        return session

    @staticmethod
    def resume_session(session):
        """Resume a paused session back to active recognition."""
        from apps.sessions.models import AttendanceSession

        if session.status != AttendanceSession.Status.PAUSED:
            raise ValueError(f'Cannot resume session in status: {session.status}')
        session.status = AttendanceSession.Status.ACTIVE
        session.save()

        SessionService._broadcast_status_change(session, 'session_resumed')
        logger.info(f'Session resumed: {session.id}')
        return session

    @staticmethod
    def extend_session(session, new_end):
        """Extend a session's end time (spec §11: session extensions)."""
        from django.utils import timezone as tz
        from apps.sessions.models import AttendanceSession

        if session.status not in (AttendanceSession.Status.SCHEDULED,
                                  AttendanceSession.Status.ACTIVE,
                                  AttendanceSession.Status.PAUSED):
            raise ValueError(f'Cannot extend session in status: {session.status}')
        if tz.is_naive(new_end):
            new_end = tz.make_aware(new_end, tz.get_current_timezone())
        if new_end <= session.start_time:
            raise ValueError('New end time must be after the session start.')
        current_end = session.end_time or session.scheduled_end_time or session.start_time
        if new_end <= current_end:
            raise ValueError('New end time must be later than the current end time.')

        session.end_time = new_end
        session.extension_count += 1
        session.save()
        SessionService._broadcast_status_change(session, 'session_extended')
        return session

    @staticmethod
    def extend_session_by_minutes(session, minutes: int):
        """
        Server-authoritative extension (+15m / +30m / custom minutes).
        Computes the new end boundary strictly from the server clock and
        current session end so client clock drift can never corrupt a session.
        """
        from datetime import timedelta
        from apps.sessions.models import AttendanceSession

        mins = int(minutes)
        if mins <= 0 or mins > 600:
            raise ValueError('Extension minutes must be between 1 and 600.')
        if session.status not in (AttendanceSession.Status.SCHEDULED,
                                  AttendanceSession.Status.ACTIVE,
                                  AttendanceSession.Status.PAUSED):
            raise ValueError(f'Cannot extend session in status: {session.status}')

        now = timezone.now()
        if session.end_time and session.end_time > session.start_time:
            base = session.end_time
        elif session.scheduled_end_time and session.scheduled_end_time > session.start_time:
            base = session.scheduled_end_time
        else:
            base = max(session.start_time, now) if session.start_time else now
        if base < now and session.status == AttendanceSession.Status.ACTIVE:
            base = now
        new_end = base + timedelta(minutes=mins)
        return SessionService.extend_session(session, new_end)

    @staticmethod
    def get_clock_payload(session) -> dict:
        """
        Authoritative server timer snapshot for a session.
        Clients compute their countdown strictly against ``server_time``.
        """
        from datetime import timedelta
        from apps.sessions.models import AttendanceSession

        now = timezone.now()
        start_dt = session.start_time or session.created_at or now
        if session.end_time and session.status in (
            AttendanceSession.Status.CLOSED,
            AttendanceSession.Status.FINALIZED,
            AttendanceSession.Status.CANCELLED,
        ):
            effective_end = session.end_time
        elif session.end_time:
            effective_end = session.end_time
        elif session.scheduled_end_time:
            effective_end = session.scheduled_end_time
        else:
            default_mins = 60
            try:
                from apps.attendance.models import AttendancePolicy
                pol = AttendancePolicy.for_session(session)
                if pol and pol.late_threshold_minutes:
                    default_mins = max(60, int(pol.late_threshold_minutes) * 4)
            except Exception:
                pass
            effective_end = start_dt + timedelta(minutes=default_mins)

        elapsed = max(0, int((now - start_dt).total_seconds()))
        remaining = max(0, int((effective_end - now).total_seconds()))
        is_active = session.status == AttendanceSession.Status.ACTIVE
        is_expired = bool(is_active and now > effective_end)

        return {
            'session_id': str(session.id),
            'status': session.status,
            'server_time': now.isoformat(),
            'start_time': start_dt.isoformat() if start_dt else None,
            'scheduled_end_time': session.scheduled_end_time.isoformat() if session.scheduled_end_time else None,
            'end_time': session.end_time.isoformat() if session.end_time else None,
            'effective_end_time': effective_end.isoformat() if effective_end else None,
            'elapsed_seconds': elapsed,
            'remaining_seconds': remaining if is_active else 0,
            'is_expired': is_expired,
            'extension_count': session.extension_count,
            'can_extend': session.status in (
                AttendanceSession.Status.SCHEDULED,
                AttendanceSession.Status.ACTIVE,
                AttendanceSession.Status.PAUSED,
            ),
            'can_stop': session.status == AttendanceSession.Status.ACTIVE,
            'can_finalize': session.status in (
                AttendanceSession.Status.ACTIVE,
                AttendanceSession.Status.PAUSED,
                AttendanceSession.Status.CLOSED,
            ),
        }

    @staticmethod
    def close_session(session, trigger='manual'):
        session.status = 'closed'
        session.end_time = session.end_time or timezone.now()
        session.save()
        SessionService._broadcast_status_change(session, 'session_closed')

    @staticmethod
    def _broadcast_status_change(session, event_type: str):
        """Broadcast session status change via WebSocket with authoritative server clock."""
        try:
            channel_layer = get_channel_layer()
            group_name = f'session_{session.id}'
            clock = SessionService.get_clock_payload(session)
            async_to_sync(channel_layer.group_send)(
                group_name,
                {
                    'type': 'session_status_update',
                    'data': {
                        'event': event_type,
                        'session_id': str(session.id),
                        'status': session.status,
                        'timestamp': clock['server_time'],
                        'server_time': clock['server_time'],
                        'end_time': clock['end_time'],
                        'effective_end_time': clock['effective_end_time'],
                        'elapsed_seconds': clock['elapsed_seconds'],
                        'remaining_seconds': clock['remaining_seconds'],
                        'is_expired': clock['is_expired'],
                        'extension_count': session.extension_count,
                    }
                }
            )
        except Exception as e:
            logger.error(f'WebSocket broadcast failed: {e}')


def _scheduled_end(now, timetable):
    """Compute the scheduled end datetime for today's timetable slot."""
    from datetime import datetime
    local = timezone.localtime(now)
    end_dt = datetime.combine(local.date(), timetable.end_time)
    if end_dt.time() < timetable.start_time:
        # Slot crosses midnight
        from datetime import timedelta
        end_dt += timedelta(days=1)
    return timezone.make_aware(end_dt)
