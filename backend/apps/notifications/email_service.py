"""
FaceTrack Email Service — Phase C2.

Sends transactional emails using Django's email backend.
In development (EMAIL_BACKEND = console) all emails print to stdout.
In production use SMTP where ports are open, or the ESP HTTP backend
(facetrack.email_backend.ESPEmailBackend) on hosts that block SMTP
(e.g. Render Free) — see docs/deployment.md §Email.

All public methods are designed to be called from Celery tasks so they
never raise — they log errors and return False on failure.
"""
import logging
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags

logger = logging.getLogger('facetrack')

FRONTEND_URL = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
SUPPORT_EMAIL = getattr(settings, 'FACETRACK_SUPPORT_EMAIL', settings.DEFAULT_FROM_EMAIL)


def _send(subject: str, template: str, context: dict, to: list[str]) -> bool:
    """
    Render an HTML email template, produce a plain-text fallback,
    and send via the configured Django email backend.

    Returns True on success, False on any error.
    """
    try:
        html_body = render_to_string(f'emails/{template}', context)
        text_body = strip_tags(html_body)

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=to,
        )
        msg.attach_alternative(html_body, 'text/html')
        msg.send(fail_silently=False)

        logger.info(f'Email sent: "{subject}" → {to}')
        return True

    except Exception as e:
        logger.error(f'Email failed: "{subject}" → {to}: {e}')
        return False


# ---------------------------------------------------------------------------
# Welcome
# ---------------------------------------------------------------------------

def send_welcome(user, institution_name: str) -> bool:
    """Sent when a new institutional user account is created."""
    role_label = user.role.replace('_', ' ').title()
    return _send(
        subject=f'Welcome to FaceTrack, {user.first_name or user.email}!',
        template='welcome.html',
        context={
            'first_name': user.first_name or user.email,
            'email': user.email,
            'role': user.role,
            'role_label': role_label,
            'institution_name': institution_name,
            'login_url': f'{FRONTEND_URL}/login',
            'support_email': SUPPORT_EMAIL,
        },
        to=[user.email],
    )


# ---------------------------------------------------------------------------
# Password reset
# ---------------------------------------------------------------------------

def send_password_reset(user, reset_url: str, expiry_hours: int = 24) -> bool:
    return _send(
        subject='Reset your FaceTrack password',
        template='password_reset.html',
        context={
            'first_name': user.first_name or user.email,
            'email': user.email,
            'reset_url': reset_url,
            'expiry_hours': expiry_hours,
        },
        to=[user.email],
    )


# ---------------------------------------------------------------------------
# Session finalization summary  →  lecturer
# ---------------------------------------------------------------------------

def send_session_summary(session, finalization_result: dict) -> bool:
    """
    Emailed to the lecturer after a session is finalized.
    `finalization_result` is the dict returned by FinalizationService.
    """
    from apps.attendance.models import AttendanceRecord

    records = AttendanceRecord.objects.filter(session=session)
    total = records.count()
    present = records.filter(status='present').count()
    late = records.filter(status='late').count()
    absent = records.filter(status='absent').count()
    left_early = records.filter(status='left_early').count()
    pending = records.filter(status='pending_verification').count()

    attendance_rate = round((present + late) / total * 100, 1) if total > 0 else 0.0

    return _send(
        subject=f'Session Summary — {session.course.course_code} ({session.session_date})',
        template='session_summary.html',
        context={
            'course_code': session.course.course_code,
            'course_title': session.course.course_title,
            'session_date': str(session.session_date),
            'total_registered': total,
            'present_count': present,
            'late_count': late,
            'absent_count': absent,
            'left_early_count': left_early,
            'pending_count': pending,
            'attendance_rate': attendance_rate,
            'session_url': f'{FRONTEND_URL}/lecturer/sessions/{session.id}',
        },
        to=[session.lecturer.email],
    )


# ---------------------------------------------------------------------------
# Attendance eligibility warning  →  student
# ---------------------------------------------------------------------------

def send_eligibility_warning(student, course, stats: dict) -> bool:
    """
    Sent when a student's cumulative attendance drops below the warning
    threshold. `stats` must contain:
      sessions_attended, total_sessions, attendance_percentage,
      threshold, is_eligible, sessions_needed
    """
    if not student.email:
        return False

    return _send(
        subject=f'Attendance Warning — {course.course_code}',
        template='eligibility_warning.html',
        context={
            'student_name': student.full_name,
            'course_code': course.course_code,
            'course_title': course.course_title,
            **stats,
        },
        to=[student.email],
    )


# ---------------------------------------------------------------------------
# Sync failure alert  →  school admins
# ---------------------------------------------------------------------------

def send_sync_failure_alert(institution, record, error_message: str,
                             attempt_count: int) -> bool:
    """Alert school admins when an attendance push fails repeatedly."""
    from apps.users.models import User
    admin_emails = list(
        User.objects.filter(
            institution=institution,
            role__in=('super_admin', 'school_admin'),
            is_active=True,
        ).exclude(email='').values_list('email', flat=True)
    )
    if not admin_emails:
        return False

    last_attempt = (record.sync_logs.order_by('-last_attempt_at').first()
                    .last_attempt_at.strftime('%Y-%m-%d %H:%M UTC')
                    if record.sync_logs.exists() else 'Unknown')

    return _send(
        subject=f'[FaceTrack] Attendance Sync Failed — {record.course.course_code}',
        template='sync_failure.html',
        context={
            'institution_name': institution.name,
            'student_id': record.student.student_id,
            'course_code': record.course.course_code,
            'session_date': str(record.session.session_date),
            'last_attempt': last_attempt,
            'error_message': error_message,
            'attempt_count': attempt_count,
            'integrations_url': f'{FRONTEND_URL}/admin/integrations',
        },
        to=admin_emails,
    )


# ---------------------------------------------------------------------------
# Unknown face alert  →  lecturer
# ---------------------------------------------------------------------------

def send_unknown_face_alert(session, confidence: float) -> bool:
    return _send(
        subject=f'Unknown Face Detected — {session.course.course_code}',
        template='unknown_face_alert.html',
        context={
            'course_code': session.course.course_code,
            'course_title': session.course.course_title,
            'session_date': str(session.session_date),
            'detected_at': session.start_time.strftime('%H:%M UTC'),
            'confidence': round(confidence * 100, 1),
            'unknown_faces_url': f'{FRONTEND_URL}/admin/unknown-faces',
        },
        to=[session.lecturer.email],
    )


# ---------------------------------------------------------------------------
# Re-enrollment reminder  →  student
# ---------------------------------------------------------------------------

def send_reenrollment_required(student, institution_name: str,
                               period_days: int) -> bool:
    """
    Sent when a face template is older than the institution's configured
    re-enrollment period (Phase C5.5). Never raises.
    """
    if not student.email:
        return False

    return _send(
        subject=f'Please re-enroll your face template — {institution_name}',
        template='reenrollment_required.html',
        context={
            'student_name': student.full_name,
            'student_id': student.student_id,
            'institution_name': institution_name,
            'period_days': period_days,
            'enrollment_url': f'{FRONTEND_URL}/student/enrollment',
        },
        to=[student.email],
    )
