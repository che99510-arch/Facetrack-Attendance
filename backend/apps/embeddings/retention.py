"""
Configurable data retention automation — Phase C7-C.

Two retention clocks live on InstitutionSettings (both default 0 = keep):

  * ``media_retention_days``      — temporary media (enrollment photos,
                                    unknown-face snapshots). Default 7.
  * ``attendance_retention_days`` — attendance records older than this many
                                    days after the session date are purged.
  * ``student_data_retention_days`` — personal data of inactive students
                                    older than this many days is erased.

Tasks:
  * ``cleanup_unknown_face_snapshots`` (existing, apps.embeddings.tasks)
  * ``purge_expired_attendance`` (this module)
  * ``purge_inactive_student_data`` (this module)

Each task is per-institution (reads its own settings row) and idempotent.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger('facetrack')


def _settings_for(institution):
    from apps.institutions.models import InstitutionSettings
    obj, _ = InstitutionSettings.objects.get_or_create(institution=institution)
    return obj


@shared_task(queue='retention')
def purge_expired_attendance(institution_id=None):
    """
    Delete attendance records whose session date is older than the owning
    institution's ``attendance_retention_days`` (0 = keep forever).

    Returns per-institution counts.
    """
    from apps.institutions.models import Institution
    from apps.attendance.models import AttendanceRecord

    institutions = Institution.objects.all()
    if institution_id:
        institutions = institutions.filter(id=institution_id)

    total_deleted = 0
    per_institution = {}
    for inst in institutions:
        settings_obj = _settings_for(inst)
        days = settings_obj.attendance_retention_days
        if not days or days <= 0:
            continue
        cutoff_date = timezone.localdate() - timedelta(days=days)
        qs = AttendanceRecord.objects.filter(
            session__institution=inst, session__session_date__lt=cutoff_date)
        count = qs.count()
        if count:
            qs.delete()
            total_deleted += count
            per_institution[str(inst.id)] = count

    if total_deleted:
        logger.info(f'purge_expired_attendance: deleted {total_deleted} records')
    return {'deleted': total_deleted, 'per_institution': per_institution}


@shared_task(queue='retention')
def purge_inactive_student_data(institution_id=None):
    """
    Erase personal data of students marked inactive whose retention window
    has elapsed (``student_data_retention_days``; 0 = keep).

    For each eligible student: templates + photos erased, a
    ``retention_purge`` deletion receipt issued, and the student profile is
    removed (``Student.delete`` cascades to related records where configured).
    """
    from apps.institutions.models import Institution
    from apps.students.models import Student
    from .deletion import erase_student_data

    institutions = Institution.objects.all()
    if institution_id:
        institutions = institutions.filter(id=institution_id)

    erased = 0
    receipts = []
    for inst in institutions:
        settings_obj = _settings_for(inst)
        days = settings_obj.student_data_retention_days
        if not days or days <= 0:
            continue
        cutoff = timezone.now() - timedelta(days=days)
        eligible = Student.objects.filter(
            institution=inst, is_active=False, updated_at__lt=cutoff)
        for student in eligible:
            result = erase_student_data(
                student=student, trigger='retention_purge',
                delete_profile=True,
                note=f'Retention purge after {days} days inactive')
            erased += 1
            if result.get('receipt'):
                receipts.append(result['receipt'].receipt_number)

    if erased:
        logger.info(f'purge_inactive_student_data: erased {erased} students')
    return {'erased': erased, 'receipts': receipts}
