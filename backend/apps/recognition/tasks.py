"""
Celery tasks for asynchronous frame recognition processing — Phase C6.

Frame ingestion paths:
  process_recognition_frame  — lecturer browser WebSocket (demo edge client);
                                allowed only when the institution enables
                                browser-demo camera mode.
  process_camera_frame       — authenticated camera edge agent submitting
                                via POST /api/v1/cameras/submit-frame/ with
                                its API key; always allowed for active cameras.

Both funnel into _handle_frame(), which:
  1. decodes the base64 JPEG into an OpenCV frame
  2. loads the session's AttendancePolicy thresholds (InsightFace cosine scale)
  3. runs the context-aware InsightFace pipeline for that session's course
  4. routes each detected face:
       high confidence → accepted AttendanceObservation
       low confidence  → unverified AttendanceObservation (verification queue)
       unknown         → UnknownFace record + lecturer alert (email + WS)
"""
import base64
import logging
import cv2
from celery import shared_task
from django.utils import timezone
from django.conf import settings

logger = logging.getLogger('recognition')


def _decode_frame(frame_b64: str):
    """Decode a base64 JPEG string into an OpenCV BGR frame (or None)."""
    try:
        frame_bytes = base64.b64decode(frame_b64)
        frame_array = __import__('numpy').frombuffer(frame_bytes, dtype='uint8')
        return cv2.imdecode(frame_array, cv2.IMREAD_COLOR)
    except Exception as e:
        logger.error(f'Frame decode failed: {e}')
        return None


def _resolve_active_session(session_id):
    from apps.sessions.models import AttendanceSession
    try:
        return AttendanceSession.objects.select_related(
            'course', 'lecturer', 'institution').get(
                id=session_id, status='active')
    except AttendanceSession.DoesNotExist:
        return None


def _handle_frame(session_id: str, frame_b64: str, source: str):
    """Shared recognition core for browser-demo and camera-edge submissions."""
    from apps.recognition.engine import RecognitionEngine
    from apps.attendance.models import AttendancePolicy
    from apps.attendance.services import AttendanceService
    from apps.recognition.services import RecognitionLogService
    from apps.notifications.services import NotificationService

    session = _resolve_active_session(session_id)
    if session is None:
        logger.info(f'Session {session_id} not active; frame dropped')
        return {'status': 'dropped', 'reason': 'session_not_active'}

    frame = _decode_frame(frame_b64)
    if frame is None:
        return {'status': 'dropped', 'reason': 'undecodable_frame'}

    policy = AttendancePolicy.for_session(session)
    started = timezone.now()
    results = RecognitionEngine.recognize_faces_in_frame(
        frame,
        str(session.course_id),
        high_threshold=policy.high_confidence_threshold,
        low_threshold=policy.low_confidence_threshold,
    )
    processing_ms = int((timezone.now() - started).total_seconds() * 1000)

    recognized = unknown = 0
    for result in results:
        RecognitionLogService.log(
            session=session, result=result, processing_time_ms=processing_ms)

        if result.status == 'high_confidence':
            AttendanceService.record_observation(
                session=session,
                student_id=result.student_id,
                confidence=result.confidence,
                source='auto_high',
            )
            recognized += 1
        elif result.status == 'low_confidence':
            AttendanceService.record_observation(
                session=session,
                student_id=result.student_id,
                confidence=result.confidence,
                source='auto_low',
            )
            recognized += 1
        else:
            NotificationService.alert_unknown_face(session, frame, result)
            unknown += 1

    logger.info(
        f'Frame processed [{source}] session={session_id} '
        f'recognized={recognized} unknown={unknown} ms={processing_ms}')
    return {
        'status': 'processed',
        'source': source,
        'recognized': recognized,
        'unknown': unknown,
        'processing_ms': processing_ms,
    }


@shared_task(bind=True, queue='recognition', max_retries=2, acks_late=True)
def process_recognition_frame(self, session_id: str, frame_b64: str,
                                timestamp: str = ''):
    """
    Browser-demo path — the lecturer's browser webcam submits frames over
    the session WebSocket. Only honoured when the institution has enabled
    browser-demo camera mode in its settings.
    """
    from apps.sessions.models import AttendanceSession

    session = _resolve_active_session(session_id)
    if session is not None:
        settings_obj = getattr(session.institution, 'settings', None)
        browser_demo_enabled = (settings_obj.browser_demo_camera_enabled
                                 if settings_obj else True)
        if not browser_demo_enabled:
            logger.warning(
                f'Browser-demo camera disabled for institution '
                f'{session.institution_id}; frame rejected')
            return {'status': 'rejected', 'reason': 'browser_demo_disabled'}

    return _handle_frame(session_id, frame_b64, source='browser_demo')


@shared_task(bind=True, queue='recognition', max_retries=2, acks_late=True)
def process_camera_frame(self, session_id: str, frame_b64: str,
                          camera_id: str = ''):
    """
    Edge-agent path — an authenticated camera (or the computer driving it)
    submitted this frame with its API key. Frames were authenticated at the
    endpoint, so processing proceeds without further checks.
    """
    return _handle_frame(session_id, frame_b64, source='camera_edge')


@shared_task(queue='default')
def check_and_open_sessions():
    """
    Periodic task: open attendance sessions automatically from the timetable.
    """
    from apps.timetables.models import Timetable
    from apps.sessions.models import AttendanceSession
    from apps.sessions.services import SessionService
    from django.utils import timezone

    now = timezone.localtime()
    current_day = now.strftime('%A').lower()
    current_time = now.time()

    active_timetables = Timetable.objects.filter(
        is_active=True,
        day_of_week=current_day,
        start_time__lte=current_time,
        end_time__gte=current_time,
    ).select_related('course', 'lecturer')

    for timetable in active_timetables:
        today = now.date()
        existing = AttendanceSession.objects.filter(
            timetable=timetable,
            session_date=today,
            status__in=['scheduled', 'active', 'paused'],
        ).exists()

        if not existing:
            SessionService.create_automatic_session(timetable)
            logger.info(
                f'Auto-created session for {timetable.course.course_code} on {today}')


@shared_task(queue='default')
def auto_close_expired_sessions():
    """Periodic task: auto-close sessions past their scheduled end."""
    from apps.sessions.models import AttendanceSession
    from apps.sessions.services import SessionService
    from django.utils import timezone

    now = timezone.localtime()
    current_time = now.time()

    expired = AttendanceSession.objects.filter(
        status='active'
    ).select_related('timetable')

    close_minutes = settings.ATTENDANCE_SESSION['AUTO_CLOSE_MINUTES']
    for session in expired:
        if session.timetable and session.timetable.end_time < current_time:
            SessionService.close_session(session, trigger='auto_expired')
            logger.info(f'Auto-closed expired session {session.id}')
