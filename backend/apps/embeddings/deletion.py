"""
Data deletion workflow + receipts — Phase C7-B.

Erasing a student's biometric / personal data happens through one audited
entry point, ``erase_student_data``, which:

  1. deletes every FaceEmbedding for the student (the templates),
  2. deletes any retained enrollment photos (StudentPhoto + files),
  3. resets the student's ``embedding_trained`` flag,
  4. issues an immutable ``DataDeletionReceipt`` (receipt number, what was
     deleted, who asked, when) and writes an audit-log entry,
  5. optionally removes the student's personal profile entirely.

The receipt keeps only non-sensitive identifiers (student_id, institution
name) so it does not reintroduce the data it attests was erased.
"""
from __future__ import annotations

import logging
import uuid

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger('facetrack')


def _receipt_number() -> str:
    """Human-readable, unique receipt number: DEL-<date>-<short uuid>."""
    return f"DEL-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"


def issue_deletion_receipt(*, student, trigger: str, requested_by=None,
                           deleted_embeddings: int = 0,
                           deleted_photos: int = 0,
                           deleted_other: dict | None = None,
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
        receipt = DataDeletionReceipt.objects.create(
            receipt_number=_receipt_number(),
            student=student,
            institution=institution,
            student_identifier=identifier,
            trigger=trigger,
            requested_by=requested_by,
            deleted_embeddings=deleted_embeddings,
            deleted_photos=deleted_photos,
            deleted_other=deleted_other or {},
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
                       note: str = ''):
    """
    Erase a student's biometric + personal data and issue a receipt.

    Returns a dict summary:
      {receipt, deleted_embeddings, deleted_photos, deleted_other,
       profile_deleted}
    """
    from apps.students.models import StudentPhoto
    from .models import FaceEmbedding

    deleted_photos = 0
    deleted_other: dict = {}
    # Capture identity BEFORE any profile deletion so the receipt can be
    # issued even after the student row is gone.
    institution_id = getattr(student, 'institution_id', None)
    student_identifier = getattr(student, 'student_id', '') or ''

    with transaction.atomic():
        # 1. Templates (encrypted vectors)
        deleted_embeddings = FaceEmbedding.objects.filter(
            student=student).count()
        FaceEmbedding.objects.filter(student=student).delete()

        # 2. Retained enrollment photos (files + rows)
        photos = list(StudentPhoto.objects.filter(student=student))
        for photo in photos:
            try:
                if photo.photo:
                    photo.photo.delete(save=False)
            except Exception:
                logger.warning('could not delete photo file', exc_info=True)
        deleted_photos = len(photos)
        StudentPhoto.objects.filter(student=student).delete()

        # 3. Student flag (only if the profile is being kept)
        profile_deleted = False
        if delete_profile:
            # Remove the personal profile itself; the receipt below keeps
            # only the non-sensitive identifier captured above.
            student.delete()
            profile_deleted = True
        else:
            student.embedding_trained = False
            student.save(update_fields=['embedding_trained'])

        # 4. Issue the immutable receipt (student FK is null once deleted;
        #    identifier + institution are preserved on the receipt).
        receipt = issue_deletion_receipt(
            student=None if profile_deleted else student,
            institution_id=institution_id,
            student_identifier=student_identifier,
            trigger=trigger, requested_by=requested_by,
            deleted_embeddings=deleted_embeddings,
            deleted_photos=deleted_photos,
            deleted_other=deleted_other, note=note, request=request)

    return {
        'receipt': receipt,
        'deleted_embeddings': deleted_embeddings,
        'deleted_photos': deleted_photos,
        'deleted_other': deleted_other,
        'profile_deleted': profile_deleted,
    }
