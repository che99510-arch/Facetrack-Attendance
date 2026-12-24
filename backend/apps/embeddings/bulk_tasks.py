"""
Celery tasks for bulk enrollment and embedding freshness — Phase C5.
"""
import logging
from celery import shared_task
from django.utils import timezone

logger = logging.getLogger('facetrack')

# Default template lifetime if an institution has no explicit setting.
DEFAULT_REENROLLMENT_PERIOD_DAYS = 365


def _reenrollment_period_days(institution) -> int:
    """Per-institution template lifetime (0 disables automatic reminders)."""
    settings_obj = getattr(institution, 'settings', None)
    if settings_obj is None:
        return DEFAULT_REENROLLMENT_PERIOD_DAYS
    return settings_obj.reenrollment_period_days


def _stale_embeddings(institution=None):
    """
    Active templates whose age exceeds the owning institution's configured
    re-enrollment period. Institutions with the period set to 0 are skipped.
    """
    from datetime import timedelta
    from .models import FaceEmbedding

    qs = FaceEmbedding.objects.filter(is_active=True).select_related(
        'student', 'student__institution', 'student__user',
        'student__institution__settings')
    if institution is not None:
        qs = qs.filter(student__institution=institution)

    now = timezone.now()
    stale = []
    for emb in qs:
        inst = emb.student.institution
        period = _reenrollment_period_days(inst)
        if period <= 0:
            continue
        cutoff = now - timedelta(days=period)
        trained = emb.trained_at
        if trained is None or trained < cutoff:
            stale.append(emb)
    return stale


@shared_task(queue='recognition')
def run_bulk_enrollment_task(job_id: str):
    """Execute a staged BulkEnrollmentJob (CSV + photo ZIP)."""
    from .bulk import run_bulk_enrollment
    return run_bulk_enrollment(job_id)


@shared_task(queue='notifications')
def flag_stale_embeddings(institution_id=None):
    """
    Monthly: flag face templates older than the institution's configured
    re-enrollment period.

    For each stale template:
      * the template is marked ``reenrollment_flagged_at`` (the dedupe marker —
        a student is reminded once per stale period, not on every run),
      * the student gets a ``reenrollment_required`` in-app notification,
      * the student is emailed a re-enrollment reminder (when they have an
        email address),
      * school admins receive a per-institution summary notification.

    Re-enrolling (self-service or bulk) creates a fresh template and clears
    the flag, so the student can be reminded again next cycle.

    Pass ``institution_id`` to scope a manual run to one institution.
    """
    from django.db.models import Q
    from django.utils import timezone as _tz
    from apps.users.models import User
    from apps.notifications.services import NotificationService
    from apps.notifications.email_service import send_reenrollment_required

    institution = None
    if institution_id:
        from apps.institutions.models import Institution
        institution = Institution.objects.filter(id=institution_id).first()

    stale = _stale_embeddings(institution)

    per_institution: dict = {}
    for emb in stale:
        inst = emb.student.institution
        per_institution.setdefault(inst, []).append(emb)

    now = _tz.now()
    flagged = 0
    notified_students = 0
    emailed_students = 0
    skipped_already_flagged = 0

    for inst, embeddings in per_institution.items():
        period = _reenrollment_period_days(inst)
        for emb in embeddings:
            student = emb.student
            # Dedupe: already reminded for this stale period.
            if emb.reenrollment_flagged_at is not None:
                skipped_already_flagged += 1
                continue

            emb.reenrollment_flagged_at = now
            emb.save(update_fields=['reenrollment_flagged_at'])
            flagged += 1

            if getattr(student, 'user_id', None):
                NotificationService.create(
                    recipient=student.user,
                    notification_type='reenrollment_required',
                    title='Please re-enroll your face template',
                    message=(f'Your face template is older than {period} days. '
                             f'Re-enroll from the Face Enrollment page to keep '
                             f'attendance recognition accurate.'),
                    data={'student_id': student.student_id,
                          'reenrollment_period_days': period},
                )
                notified_students += 1

            if student.email:
                if send_reenrollment_required(student, inst.name, period):
                    emailed_students += 1

        # Institution admin summary — users whose User.institution is this
        # institution OR who hold an InstitutionMembership admin role there.
        from apps.institutions.models import InstitutionMembership
        member_ids = InstitutionMembership.objects.filter(
            institution=inst,
            role__in=('super_admin', 'school_admin'),
        ).values_list('user_id', flat=True)
        admins = User.objects.filter(
            Q(institution=inst) | Q(id__in=member_ids),
            role__in=('super_admin', 'school_admin'),
            is_active=True).distinct()
        sample = ', '.join(e.student.student_id for e in embeddings[:10])
        more = f' (+{len(embeddings) - 10} more)' if len(embeddings) > 10 else ''
        for admin in admins:
            NotificationService.create(
                recipient=admin,
                notification_type='recognition_anomaly',
                title='Stale face templates need re-enrollment',
                message=(f'{len(embeddings)} student template(s) at '
                         f'{inst.name} are older than {period} days: '
                         f'{sample}{more}.'),
                data={'student_ids': [str(e.student.id) for e in embeddings[:200]]},
            )

    total = sum(len(v) for v in per_institution.values())
    if total:
        logger.info(
            f'flag_stale_embeddings: {total} stale templates, {flagged} newly '
            f'flagged, {skipped_already_flagged} already flagged, '
            f'{emailed_students} emails sent')
    return {
        'institutions': len(per_institution),
        'stale_templates': total,
        'newly_flagged': flagged,
        'already_flagged': skipped_already_flagged,
        'students_notified': notified_students,
        'emails_sent': emailed_students,
    }
