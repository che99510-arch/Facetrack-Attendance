"""
Session lifecycle service — institution-aware.
"""
import logging
from django.utils import timezone
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

logger = logging.getLogger('facetrack')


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

        from apps.notifications.services import NotificationService
        NotificationService.notify_session_opened(session)

        logger.info(f'Auto session created: {session.id} for {timetable.course.course_code}')
        return session

    @staticmethod
    def start_session(session, camera_source=None):
        """Activate a session — begins recognition."""
        from apps.sessions.models import AttendanceSession

        if session.status not in (AttendanceSession.Status.SCHEDULED,
                                   AttendanceSession.Status.PAUSED):
            raise ValueError(f'Cannot start session in status: {session.status}')

        if camera_source:
            session.camera_source = camera_source

        session.status = AttendanceSession.Status.ACTIVE
        session.start_time = timezone.now()
        session.save()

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
    def extend_session(session, new_end):
        """Extend a session's end time (spec §11: session extensions)."""
        from apps.sessions.models import AttendanceSession

        if session.status not in (AttendanceSession.Status.SCHEDULED,
                                  AttendanceSession.Status.ACTIVE):
            raise ValueError(f'Cannot extend session in status: {session.status}')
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
    def close_session(session, trigger='manual'):
        session.status = 'closed'
        session.end_time = session.end_time or timezone.now()
        session.save()
        SessionService._broadcast_status_change(session, 'session_closed')

    @staticmethod
    def _broadcast_status_change(session, event_type: str):
        """Broadcast session status change via WebSocket."""
        try:
            channel_layer = get_channel_layer()
            group_name = f'session_{session.id}'
            async_to_sync(channel_layer.group_send)(
                group_name,
                {
                    'type': 'session_status_update',
                    'data': {
                        'event': event_type,
                        'session_id': str(session.id),
                        'status': session.status,
                        'timestamp': timezone.now().isoformat(),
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
