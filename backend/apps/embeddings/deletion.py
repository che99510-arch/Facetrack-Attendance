"""
Data deletion workflow + receipts — Phase C7-B & Phase 6 Compliance.

Erasing a student's biometric / personal data happens through one audited
entry point, ``erase_student_data``, which:

  1. computes and preserves anonymized historical attendance totals
     (AttendanceRecord rows are anonymized in-place with student=None,
     is_anonymized=True, non-identifying label — never cascade-deleted),
  2. deletes every FaceEmbedding for the student (the templates),
  3. deletes any retained enrollment photos (StudentPhoto + files),
  4. resets the student's ``embedding_trained`` flag,
  5. issues an immutable ``DataDeletionReceipt`` (receipt number, what was
     deleted, preserved anonymized historical totals, who asked, when) and
     writes an audit-log entry,
  6. optionally removes the student's personal profile entirely.

The receipt keeps only non-sensitive identifiers (student_id, institution
name, anonymized totals) so it does not reintroduce the data it attests was
erased.
"""
from __future__ import annotations

import hashlib
import logging
import uuid

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger('facetrack')


def _receipt_number() -> str:
    """Human-readable, unique receipt number: DEL-<date>-<short uuid>."""
    return f"DEL-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"


def anonymized_student_label(student) -> str:
    """Deterministic, non-identifying label for anonymized historical attendance rows."""
    raw = f"{getattr(student, 'institution_id', '')}:{getattr(student, 'id', '')}:{getattr(student, 'student_id', '')}"
    digest = hashlib.sha256(raw.encode('utf-8')).hexdigest()[:8].upper()
    return f"ANON-{digest}"


def compute_student_historical_totals(student) -> dict:
    """
    Compute anonymized historical attendance totals for a student using
    portable ORM + Python aggregation (100% SQLite & PostgreSQL parity).
    """
    from apps.attendance.models import AttendanceRecord

    records = list(
        AttendanceRecord.objects.filter(student=student)
        .values('session_id', 'course_id', 'status', 'attendance_percentage')
    )
    total_records = len(records)
    present_count = sum(1 for r in records if r['status'] in ('present', 'late'))
    late_count = sum(1 for r in records if r['status'] == 'late')
    absent_count = sum(1 for r in records if r['status'] == 'absent')
    left_early_count = sum(1 for r in records if r['status'] == 'left_early')
    pending_count = sum(1 for r in records if r['status'] == 'pending_verification')
    sessions_count = len({r['session_id'] for r in records if r['session_id']})
    courses_count = len({r['course_id'] for r in records if r['course_id']})
    avg_pct = (
        round(sum(float(r['attendance_percentage'] or 0.0) for r in records) / total_records, 1)
        if total_records else 0.0
    )
    return {
        'total_records': total_records,
        'present_count': present_count,
        'late_count': late_count,
        'absent_count': absent_count,
        'left_early_count': left_early_count,
        'pending_verification_count': pending_count,
        'sessions_count': sessions_count,
        'courses_count': courses_count,
        'avg_attendance_pct': avg_pct,
        'anonymized_preserved': True,
    }


def preview_student_biometric_erasure(student) -> dict:
    """
    Step 1 of two-step biometric erasure: returns exact impact preview
    without mutating any database records.
    """
    from apps.students.models import StudentPhoto
    from .models import BiometricConsent, FaceEmbedding

    embeddings_count = FaceEmbedding.objects.filter(student=student).count()
    photos_count = StudentPhoto.objects.filter(student=student).count()
    consent = BiometricConsent.objects.filter(student=student).first()
    totals = compute_student_historical_totals(student)

    return {
        'student_id': str(student.id),
        'student_identifier': student.student_id,
        'full_name': student.full_name,
        'department_name': student.department.name if student.department_id else '',
        'embeddings_count': embeddings_count,
        'photos_count': photos_count,
        'has_consent_record': consent is not None,
        'consent_state': consent.state if consent else 'pending',
        'historical_totals_to_preserve': totals,
        'will_preserve_anonymized_totals': True,
        'requires_confirmation_step': True,
    }


def issue_deletion_receipt(*, student, trigger: str, requested_by=None,
                           deleted_embeddings: int = 0,
                           deleted_photos: int = 0,
                           deleted_other: dict | None = None,
                           anonymized_historical_totals: dict | None = None,
                           note: str = '', request=None,
                           institution_id=None,
                           student_identifier=None):
    """Create + audit a DataDeletionReceipt. Never raises.

    ``student`` may be None when the profile row has already been deleted
    (retention purge); pass ``institution_id`` and ``student_identifier`` in
    that case so the receipt still records who/what was erased.
    """
    from .models import DataDeletionReceipt
    try:
        institution = getattr(student, 'institution', None)
        if institution is None and institution_id:
            from apps.institutions.models import Institution
            institution = Institution.objects.filter(id=institution_id).first()
        identifier = (student_identifier if student_identifier is not None
                      else (getattr(student, 'student_id', '') or ''))
        other = dict(deleted_other or {})
        totals = dict(anonymized_historical_totals or {})
        if totals and 'anonymized_historical_totals' not in other:
            other['anonymized_historical_totals'] = totals
        receipt = DataDeletionReceipt.objects.create(
            receipt_number=_receipt_number(),
            student=student,
            institution=institution,
            student_identifier=identifier,
            trigger=trigger,
            requested_by=requested_by,
            deleted_embeddings=deleted_embeddings,
            deleted_photos=deleted_photos,
            deleted_other=other,
            anonymized_historical_totals=totals,
            note=note,
        )
        try:
            from apps.audit.services import AuditService
            AuditService.log(
                user=requested_by,
                action='biometric_data_deleted',
                resource_type='student',
                resource_id=getattr(student, 'id', '') or identifier,
                new_value={
                    'receipt_number': receipt.receipt_number,
                    'trigger': trigger,
                    'deleted_embeddings': deleted_embeddings,
                    'deleted_photos': deleted_photos,
                    'anonymized_historical_totals': totals,
                },
                request=request,
            )
        except Exception:
            logger.warning('audit log failed for deletion receipt', exc_info=True)
        return receipt
    except Exception:
        logger.exception('issue_deletion_receipt failed')
        return None


def erase_student_data(*, student, trigger: str, requested_by=None,
                       request=None, delete_profile: bool = False,
                       note: str = '',
                       anonymize_historical_records: bool = True):
    """
    Erase a student's biometric + personal data, preserve anonymized
    historical attendance totals, and issue an immutable deletion receipt.

    Returns a dict summary:
      {receipt, deleted_embeddings, deleted_photos, deleted_other,
       anonymized_historical_totals, profile_deleted}
    """
    from apps.attendance.models import AttendanceRecord
    from apps.students.models import StudentPhoto
    from .models import FaceEmbedding

    deleted_photos = 0
    deleted_other: dict = {}
    # Capture identity & historical totals BEFORE any mutation/deletion.
    institution_id = getattr(student, 'institution_id', None)
    student_identifier = getattr(student, 'student_id', '') or ''
    totals = compute_student_historical_totals(student)
    anon_label = anonymized_student_label(student)
    totals['anonymized_label'] = anon_label
    anonymized_count = 0

    with transaction.atomic():
        # 1. Anonymize historical attendance records in-place so historical
        #    institutional/course/department totals are preserved without PII
        #    and survive even if the student profile row is deleted.
        if anonymize_historical_records:
            anonymized_count = AttendanceRecord.objects.filter(student=student).update(
                student=None,
                is_anonymized=True,
                anonymized_label=anon_label,
                first_seen_at=None,
                last_seen_at=None,
                sync_reference_id='',
            )
        totals['records_anonymized'] = anonymized_count
        totals['records_preserved'] = anonymized_count
        deleted_other['anonymized_historical_totals'] = totals

        # 2. Templates (encrypted vectors)
        deleted_embeddings = FaceEmbedding.objects.filter(
            student=student).count()
        FaceEmbedding.objects.filter(student=student).delete()

        # 3. Retained enrollment photos (files + rows)
        photos = list(StudentPhoto.objects.filter(student=student))
        for photo in photos:
            try:
                if photo.photo:
                    photo.photo.delete(save=False)
            except Exception:
                logger.warning('could not delete photo file', exc_info=True)
        deleted_photos = len(photos)
        StudentPhoto.objects.filter(student=student).delete()

        # 4. Student flag (only if the profile is being kept)
        profile_deleted = False
        if delete_profile:
            # Remove the personal profile itself; anonymized AttendanceRecords
            # survive via SET_NULL, and the receipt keeps non-sensitive identifier.
            student.delete()
            profile_deleted = True
        else:
            student.embedding_trained = False
            student.save(update_fields=['embedding_trained'])

        # 5. Issue the immutable receipt
        receipt = issue_deletion_receipt(
            student=None if profile_deleted else student,
            institution_id=institution_id,
            student_identifier=student_identifier,
            trigger=trigger, requested_by=requested_by,
            deleted_embeddings=deleted_embeddings,
            deleted_photos=deleted_photos,
            deleted_other=deleted_other,
            anonymized_historical_totals=totals,
            note=note, request=request)

    return {
        'receipt': receipt,
        'deleted_embeddings': deleted_embeddings,
        'deleted_photos': deleted_photos,
        'deleted_other': deleted_other,
        'anonymized_historical_totals': totals,
        'profile_deleted': profile_deleted,
    }
