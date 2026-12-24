"""
Celery tasks for async email delivery — Phase C2.

All tasks are queued on the 'notifications' queue.
They wrap the email_service functions so email sending never blocks
the main request/response cycle.
"""
import logging
from celery import shared_task

logger = logging.getLogger('facetrack')


@shared_task(queue='notifications', max_retries=3, default_retry_delay=60)
def send_welcome_email(user_id: str, institution_name: str):
    from apps.users.models import User
    from apps.notifications.email_service import send_welcome
    try:
        user = User.objects.get(id=user_id)
        send_welcome(user, institution_name)
    except User.DoesNotExist:
        logger.warning(f'send_welcome_email: user {user_id} not found')
    except Exception as e:
        logger.error(f'send_welcome_email failed: {e}')


@shared_task(queue='notifications', max_retries=3, default_retry_delay=60)
def send_session_summary_email(session_id: str, finalization_result: dict):
    from apps.sessions.models import AttendanceSession
    from apps.notifications.email_service import send_session_summary
    try:
        session = AttendanceSession.objects.select_related(
            'course', 'lecturer').get(id=session_id)
        send_session_summary(session, finalization_result)
    except AttendanceSession.DoesNotExist:
        logger.warning(f'send_session_summary_email: session {session_id} not found')
    except Exception as e:
        logger.error(f'send_session_summary_email failed: {e}')


@shared_task(queue='notifications', max_retries=3, default_retry_delay=60)
def send_sync_failure_email(institution_id: str, record_id: str,
                             error_message: str, attempt_count: int):
    from apps.institutions.models import Institution
    from apps.attendance.models import AttendanceRecord
    from apps.notifications.email_service import send_sync_failure_alert
    try:
        institution = Institution.objects.get(id=institution_id)
        record = AttendanceRecord.objects.select_related(
            'student', 'course', 'session').get(id=record_id)
        send_sync_failure_alert(institution, record, error_message, attempt_count)
    except Exception as e:
        logger.error(f'send_sync_failure_email failed: {e}')


@shared_task(queue='notifications', max_retries=3, default_retry_delay=60)
def send_eligibility_warning_email(student_id: str, course_id: str, stats: dict):
    from apps.students.models import Student
    from apps.courses.models import Course
    from apps.notifications.email_service import send_eligibility_warning
    try:
        student = Student.objects.get(id=student_id)
        course = Course.objects.get(id=course_id)
        send_eligibility_warning(student, course, stats)
    except Exception as e:
        logger.error(f'send_eligibility_warning_email failed: {e}')


@shared_task(queue='notifications', max_retries=3, default_retry_delay=60)
def send_unknown_face_alert_email(session_id: str, confidence: float):
    from apps.sessions.models import AttendanceSession
    from apps.notifications.email_service import send_unknown_face_alert
    try:
        session = AttendanceSession.objects.select_related(
            'course', 'lecturer').get(id=session_id)
        send_unknown_face_alert(session, confidence)
    except Exception as e:
        logger.error(f'send_unknown_face_alert_email failed: {e}')


@shared_task(queue='notifications')
def check_and_send_eligibility_warnings():
    """
    Periodic task — runs nightly.
    Checks every student's cumulative attendance per course and sends
    a warning email to any student who has dropped below 60% (configurable).
    Only sends one email per student per course per week to avoid spam.
    """
    from django.utils import timezone
    from datetime import timedelta
    from django.db.models import Avg, Count, Q
    from apps.attendance.models import AttendanceRecord, AttendancePolicy
    from apps.courses.models import CourseRegistration
    from apps.students.models import Student
    from apps.institutions.models import Institution

    WARNING_THRESHOLD = 60.0   # send warning below this percentage
    COOLDOWN_DAYS = 7           # don't re-warn within this window

    now = timezone.now()
    cooldown_cutoff = now - timedelta(days=COOLDOWN_DAYS)

    for institution in Institution.objects.filter(status='active'):
        policy = AttendancePolicy.objects.filter(
            institution=institution, course__isnull=True, is_active=True
        ).first()
        threshold = policy.min_eligibility_percent if policy else 75.0

        for reg in CourseRegistration.objects.filter(
                institution=institution).select_related('student', 'course'):

            student = reg.student
            course = reg.course

            records = AttendanceRecord.objects.filter(
                student=student, course=course,
                session__status='finalized',
            )
            total = records.count()
            if total == 0:
                continue

            present = records.filter(status__in=('present', 'late')).count()
            pct = round(present / total * 100, 1)

            if pct >= WARNING_THRESHOLD:
                continue

            # Check cooldown — did we already warn recently?
            from apps.notifications.models import Notification
            already_warned = Notification.objects.filter(
                recipient=student.user,
                notification_type='eligibility_warning',
                created_at__gte=cooldown_cutoff,
                data__course_id=str(course.id),
            ).exists() if student.user else False

            if already_warned:
                continue

            sessions_needed = max(
                0,
                int((threshold / 100 * total - present) + 0.999)
            )
            is_eligible = pct >= threshold

            stats = {
                'sessions_attended': present,
                'total_sessions': total,
                'attendance_percentage': pct,
                'threshold': threshold,
                'is_eligible': is_eligible,
                'sessions_needed': sessions_needed,
            }

            # Create in-app notification
            if student.user:
                from apps.notifications.services import NotificationService
                NotificationService.create(
                    recipient=student.user,
                    notification_type='eligibility_warning',
                    title=f'Attendance Warning — {course.course_code}',
                    message=(
                        f'Your attendance in {course.course_code} is {pct}%, '
                        f'below the {threshold}% required threshold.'
                    ),
                    data={'course_id': str(course.id), **stats},
                )

            # Send email
            send_eligibility_warning_email.delay(
                str(student.id), str(course.id), stats)

            logger.info(
                f'Eligibility warning: {student.student_id} '
                f'{course.course_code} {pct}%')
