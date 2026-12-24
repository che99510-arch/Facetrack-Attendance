"""
Student personal-data export (JSON) — Phase C7-F.

A student can download a structured copy of the personal data FaceTrack holds
about them: profile, consent record (with the policy version they agreed to),
whether a face template exists (never the template bytes), attendance
history, notifications, and their deletion receipts.

Never includes: encrypted embedding vectors, raw photos, or other students'
data.
"""
from __future__ import annotations

from django.utils import timezone


def build_student_export(student) -> dict:
    """Assemble the export JSON for one student (self-service)."""
    from apps.attendance.models import AttendanceRecord
    from apps.notifications.models import Notification
    from apps.embeddings.models import (
        BiometricConsent, FaceEmbedding, DataDeletionReceipt,
    )

    consent = BiometricConsent.objects.filter(student=student).first()
    templates = FaceEmbedding.objects.filter(student=student, is_active=True)

    attendance = []
    records = AttendanceRecord.objects.filter(
        student=student).select_related('course', 'session').order_by(
        '-session__session_date')[:500]
    for r in records:
        attendance.append({
            'course_code': r.course.course_code,
            'course_title': r.course.course_title,
            'session_date': str(r.session.session_date),
            'status': r.status,
            'attendance_percentage': r.attendance_percentage,
            'attended_seconds': r.attended_seconds,
            'first_seen_at': r.first_seen_at,
            'last_seen_at': r.last_seen_at,
        })

    notifications = []
    if getattr(student, 'user_id', None):
        for n in Notification.objects.filter(
                recipient=student.user).order_by('-created_at')[:200]:
            notifications.append({
                'type': n.notification_type,
                'title': n.title,
                'message': n.message,
                'is_read': n.is_read,
                'created_at': n.created_at,
            })

    receipts = [{
        'receipt_number': r.receipt_number,
        'trigger': r.trigger,
        'deleted_embeddings': r.deleted_embeddings,
        'deleted_photos': r.deleted_photos,
        'created_at': r.created_at,
    } for r in DataDeletionReceipt.objects.filter(student=student)]

    return {
        'exported_at': timezone.now().isoformat(),
        'student': {
            'student_id': student.student_id,
            'full_name': student.full_name,
            'email': student.email,
            'phone': student.phone,
            'institution': student.institution.name,
            'department': getattr(student.department, 'name', None),
            'level': getattr(student.level, 'name', None),
            'is_active': student.is_active,
            'created_at': student.created_at,
        },
        'biometric': {
            'consent_state': consent.state if consent else 'none',
            'consent_granted_at': consent.granted_at if consent else None,
            'consent_withdrawn_at': consent.withdrawn_at if consent else None,
            'consent_policy_version': consent.policy_version if consent else None,
            'consent_policy_text': consent.policy_text_snapshot if consent else None,
            'has_face_template': templates.exists(),
            'template_count': templates.count(),
            'embedding_trained': student.embedding_trained,
            'note': 'Face templates are encrypted and are not included in this export.',
        },
        'attendance': attendance,
        'notifications': notifications,
        'deletion_receipts': receipts,
    }
