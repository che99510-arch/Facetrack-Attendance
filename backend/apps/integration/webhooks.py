"""
Inbound webhooks from REAL school management systems.

A school system can push real-time changes (new enrollee, deactivation,
course or enrollment updates) to::

    POST /api/v1/integration/connections/<uuid>/inbound-webhook/

Authentication is HMAC-SHA256 over ``<timestamp>.<raw_body>`` using the
connection's stored webhook secret (never logged, never returned)::

    X-FaceTrack-Timestamp: <unix seconds>
    X-FaceTrack-Signature: sha256=<hex digest>

Supported ``event`` values: ``student.upserted``, ``student.deactivated``,
``course.upserted``, ``enrollment.upserted``. Unknown events are ACKed as
ignored so the sender does not retry forever.

Payload records are normalised through the same canonical mappers as full
sync, honouring the connection's ``field_mapping``.
"""
from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any, Dict, Tuple

SIGNATURE_HEADER = 'X-FaceTrack-Signature'
TIMESTAMP_HEADER = 'X-FaceTrack-Timestamp'
TIMESTAMP_TOLERANCE_SECONDS = 300

SUPPORTED_EVENTS = (
    'student.upserted',
    'student.deactivated',
    'course.upserted',
    'enrollment.upserted',
)


def compute_signature(secret: str, timestamp: str, raw_body: bytes) -> str:
    """Return the expected ``sha256=<hex>`` signature (secret never logged)."""
    mac = hmac.new(
        (secret or '').encode('utf-8'),
        f'{timestamp}.'.encode('utf-8') + (raw_body or b''),
        hashlib.sha256,
    )
    return 'sha256=' + mac.hexdigest()


def verify_webhook_signature(secret: str, timestamp: str,
                             signature: str, raw_body: bytes) -> str | None:
    """
    Verify timestamp freshness + HMAC signature.

    Returns None when valid, otherwise a safe (secret-free) error message.
    """
    if not timestamp or not signature:
        return 'Missing webhook signature headers.'
    try:
        sent_at = int(str(timestamp).strip())
    except (TypeError, ValueError):
        return 'Invalid webhook timestamp.'
    if abs(time.time() - sent_at) > TIMESTAMP_TOLERANCE_SECONDS:
        return 'Webhook timestamp is outside the allowed window.'
    if not secret:
        return 'Webhook secret is not configured for this connection.'
    expected = compute_signature(secret, str(timestamp).strip(), raw_body)
    if not hmac.compare_digest(expected, str(signature).strip()):
        return 'Invalid webhook signature.'
    return None


# ---------------------------------------------------------------------------
# Event application (institution-scoped, canonical-mapped upserts)
# ---------------------------------------------------------------------------

def _resolve_department(institution, code_or_name: str):
    from apps.institutions.models import Department
    value = (code_or_name or '').strip()
    if not value:
        return None
    return (
        Department.objects.filter(institution=institution, code__iexact=value).first()
        or Department.objects.filter(institution=institution, name__iexact=value).first()
    )


def _resolve_level(institution, name: str):
    from apps.institutions.models import AcademicLevel
    value = (name or '').strip()
    if not value:
        return None
    return AcademicLevel.objects.filter(
        institution=institution, name__iexact=value).first()


def _apply_student_upserted(institution, data: dict, mapping: dict) -> Dict[str, Any]:
    from apps.students.models import Student
    from .canonical import map_raw_to_person

    person = map_raw_to_person(data if isinstance(data, dict) else {}, mapping)
    if not person.student_id:
        raise ValueError('student.upserted requires a student_id.')
    student, created = Student.objects.update_or_create(
        institution=institution,
        student_id=person.student_id,
        defaults={
            'first_name': person.first_name or person.student_id,
            'last_name': person.last_name or '',
            'email': person.email or '',
            'phone': person.phone or '',
            'department': _resolve_department(institution, person.department_code),
            'level': _resolve_level(institution, person.level_name),
            'external_id': person.external_id or person.student_id,
            'is_active': True,
        },
    )
    return {'created': bool(created), 'student_id': student.student_id}


def _apply_student_deactivated(institution, data: dict, mapping: dict) -> Dict[str, Any]:
    from apps.students.models import Student
    from .canonical import map_raw_to_person

    person = map_raw_to_person(data if isinstance(data, dict) else {}, mapping)
    student = None
    if person.student_id:
        student = Student.objects.filter(
            institution=institution, student_id=person.student_id).first()
    if student is None and person.external_id:
        student = Student.objects.filter(
            institution=institution, external_id=person.external_id).first()
    if student is None:
        return {'created': False, 'student_id': person.student_id or '', 'found': False}
    student.is_active = False
    student.save(update_fields=['is_active', 'updated_at'])
    return {'created': False, 'student_id': student.student_id, 'found': True}


def _apply_course_upserted(institution, data: dict, mapping: dict) -> Dict[str, Any]:
    from apps.courses.models import Course
    from .canonical import map_raw_to_course

    course_dto = map_raw_to_course(data if isinstance(data, dict) else {}, mapping)
    if not course_dto.course_code:
        raise ValueError('course.upserted requires a course_code.')
    course, created = Course.objects.update_or_create(
        institution=institution,
        course_code=course_dto.course_code,
        defaults={
            'course_title': course_dto.course_title or course_dto.course_code,
            'credits': course_dto.credits,
            'department': _resolve_department(institution, course_dto.department_code),
            'level': _resolve_level(institution, course_dto.level_name),
            'external_id': course_dto.external_id or course_dto.course_code,
            'is_active': True,
        },
    )
    return {'created': bool(created), 'course_code': course.course_code}


def _apply_enrollment_upserted(institution, data: dict, mapping: dict) -> Dict[str, Any]:
    from apps.courses.models import Course, CourseRegistration
    from apps.students.models import Student
    from .canonical import map_raw_to_enrollment

    dto = map_raw_to_enrollment(data if isinstance(data, dict) else {}, mapping)
    student = None
    if dto.student_code:
        student = Student.objects.filter(
            institution=institution, student_id=dto.student_code).first()
    if student is None and dto.student_external_id:
        student = Student.objects.filter(
            institution=institution, external_id=dto.student_external_id).first()
    course = None
    if dto.course_code:
        course = Course.objects.filter(
            institution=institution, course_code=dto.course_code).first()
    if student is None or course is None:
        raise ValueError(
            'enrollment.upserted requires a known student and course '
            '(sync them first).')
    registration, created = CourseRegistration.objects.update_or_create(
        student=student,
        course=course,
        semester=dto.semester or 'Semester 1',
        academic_year=dto.academic_year or '2026/2027',
        defaults={
            'institution': institution,
            'external_id': dto.external_id or '',
            'status': dto.status or 'enrolled',
        },
    )
    return {'created': bool(created), 'registration_id': str(registration.id)}


_EVENT_HANDLERS = {
    'student.upserted': _apply_student_upserted,
    'student.deactivated': _apply_student_deactivated,
    'course.upserted': _apply_course_upserted,
    'enrollment.upserted': _apply_enrollment_upserted,
}


def apply_inbound_event(institution, event: str, data: dict,
                        mapping: dict) -> Tuple[bool, Dict[str, Any]]:
    """
    Apply one inbound school-system event.

    Returns (handled, result). Unknown events return (False, {}) so the
    caller can ACK them as ignored. Handler errors raise ValueError.
    """
    handler = _EVENT_HANDLERS.get(event or '')
    if handler is None:
        return False, {}
    return True, handler(institution, data or {}, mapping or {})
