"""
Notification service — creates in-app notifications, broadcasts WebSocket
events, and queues transactional emails (Phase C2).
"""
import logging
from django.utils import timezone
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

logger = logging.getLogger('facetrack')


class NotificationService:
    """Creates notifications and broadcasts them via WebSocket."""

    @staticmethod
    def create(recipient, notification_type: str, title: str, message: str, data: dict = None):
        """Create a notification and push it via WebSocket."""
        from apps.notifications.models import Notification

        notification = Notification.objects.create(
            recipient=recipient,
            notification_type=notification_type,
            title=title,
            message=message,
            data=data or {},
        )

        NotificationService._push_websocket(notification)
        return notification

    @staticmethod
    def notify_session_opened(session):
        """Notify lecturer that their session has been auto-opened."""
        NotificationService.create(
            recipient=session.lecturer,
            notification_type='session_opened',
            title='Attendance Session Opened',
            message=f'Attendance session for {session.course.course_code} has been automatically opened.',
            data={'session_id': str(session.id), 'course_code': session.course.course_code}
        )

    @staticmethod
    def notify_attendance_approved(record):
        """Notify student that their attendance was approved."""
        if record.student.user:
            NotificationService.create(
                recipient=record.student.user,
                notification_type='attendance_approved',
                title='Attendance Approved',
                message=f'Your attendance for {record.course.course_code} has been approved.',
                data={
                    'record_id': str(record.id),
                    'course_code': record.course.course_code,
                    'session_date': str(record.session.session_date),
                }
            )

    @staticmethod
    def notify_attendance_rejected(record, reason: str = ''):
        """Notify student that their attendance was rejected."""
        if record.student.user:
            NotificationService.create(
                recipient=record.student.user,
                notification_type='attendance_rejected',
                title='Attendance Rejected',
                message=f'Your attendance for {record.course.course_code} was not approved. {reason}'.strip(),
                data={
                    'record_id': str(record.id),
                    'course_code': record.course.course_code,
                    'reason': reason,
                }
            )

    @staticmethod
    def alert_unknown_face(session, frame, result, camera_source=None):
        """Alert lecturer about an unknown face detection (in-app + email)."""
        import cv2
        from apps.recognition.services import RecognitionLogService
        from apps.recognition.models import UnknownFace

        snapshot_path = RecognitionLogService._save_snapshot(
            frame, session.id, 'unknown_face')

        unknown = UnknownFace.objects.create(
            session=session,
            camera_source=camera_source,
            snapshot_path=snapshot_path or '',
            detected_at=timezone.now(),
            confidence_score=result.confidence,
        )

        # In-app notification
        NotificationService.create(
            recipient=session.lecturer,
            notification_type='unknown_face',
            title='Unknown Face Detected',
            message=(f'An unrecognized face was detected in '
                     f'{session.course.course_code} session.'),
            data={
                'session_id': str(session.id),
                'unknown_face_id': str(unknown.id),
                'confidence': result.confidence,
                'timestamp': timezone.now().isoformat(),
            }
        )

        # Email alert (async)
        from apps.notifications.tasks import send_unknown_face_alert_email
        send_unknown_face_alert_email.delay(str(session.id), result.confidence)

        # WebSocket broadcast
        try:
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f'session_{session.id}',
                {
                    'type': 'unknown_face_alert',
                    'data': {
                        'id': str(unknown.id),
                        'unknown_face_id': str(unknown.id),
                        'session_id': str(session.id),
                        'confidence': result.confidence,
                        'timestamp': timezone.now().isoformat(),
                    }
                }
            )
        except Exception as e:
            logger.error(f'Unknown face WS broadcast failed: {e}')

        unknown.alert_sent = True
        unknown.save(update_fields=['alert_sent'])
        return unknown

    @staticmethod
    def alert_unenrolled_face(session, student, result):
        """
        Broadcast a Tier-2 out-of-roster / unenrolled face detection alert
        over the live session WebSocket without crediting enrolled attendance.
        """
        payload = {
            'session_id': str(session.id),
            'student_id': str(student.id) if student else None,
            'student_name': student.full_name if student else '',
            'student_number': student.student_id if student else '',
            'confidence': getattr(result, 'confidence', 0.0),
            'margin': getattr(result, 'margin', 0.0),
            'match_tier': 'tier2_unenrolled',
            'enrolled_in_roster': False,
            'timestamp': timezone.now().isoformat(),
        }
        try:
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f'session_{session.id}',
                {
                    'type': 'unenrolled_face_alert',
                    'data': payload,
                }
            )
        except Exception as e:
            logger.error(f'Unenrolled face WS broadcast failed: {e}')
        return payload

    @staticmethod
    def _push_websocket(notification):
        """Push notification to user's WebSocket channel."""
        try:
            channel_layer = get_channel_layer()
            group_name = f'notifications_{notification.recipient_id}'
            async_to_sync(channel_layer.group_send)(
                group_name,
                {
                    'type': 'new_notification',
                    'data': {
                        'id': str(notification.id),
                        'type': notification.notification_type,
                        'title': notification.title,
                        'message': notification.message,
                        'data': notification.data,
                        'created_at': notification.created_at.isoformat(),
                    }
                }
            )
        except Exception as e:
            logger.error(f'Notification WebSocket push failed: {e}')
