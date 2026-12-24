"""
Re-enrollment notification tests — Phase C5.5.

Covers:
  * Stale templates (older than the institution's configured period) are
    flagged, notified in-app, and emailed to the student.
  * Dedupe — a second run does not re-notify or re-email an already-flagged
    template.
  * Configurable period — an institution with a shorter period flags sooner;
    period 0 disables reminders entirely.
  * Re-enrolling clears the flag so the student can be reminded next cycle.
  * Beat schedule is wired into settings and includes the task.
  * Admin summary notification is created per institution.
"""
from datetime import timedelta

import numpy as np
import pytest
from django.core import mail
from django.utils import timezone

from apps.embeddings.bulk_tasks import (
    flag_stale_embeddings, _reenrollment_period_days,
)
from apps.embeddings.models import FaceEmbedding
from apps.institutions.models import InstitutionSettings
from apps.notifications.models import Notification
from apps.students.models import Student


def _vec():
    v = np.zeros(512, dtype=np.float32)
    v[0] = 1.0
    return v


def _make_template(student, trained_at):
    emb = FaceEmbedding(
        student=student, photo_count=1, is_active=True,
        trained_at=trained_at, embedding_model='buffalo_l')
    emb.set_vector(_vec())
    emb.save()
    return emb


@pytest.fixture(autouse=True)
def locmem_email(settings):
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'


@pytest.fixture
def settings_active(institution):
    """Ensure the institution has a settings row with default period."""
    obj, _ = InstitutionSettings.objects.get_or_create(institution=institution)
    return obj


# ---------------------------------------------------------------------------
# Stale detection + notification
# ---------------------------------------------------------------------------

class TestFlagStaleEmbeddings:

    def test_old_template_is_flagged_notified_and_emailed(
            self, institution, settings_active, student_fixture):
        settings_active.reenrollment_period_days = 365
        settings_active.save()
        old = timezone.now() - timedelta(days=400)
        emb = _make_template(student_fixture, old)

        result = flag_stale_embeddings()

        emb.refresh_from_db()
        assert emb.reenrollment_flagged_at is not None
        assert result['stale_templates'] == 1
        assert result['newly_flagged'] == 1
        assert result['emails_sent'] == 1
        assert result['students_notified'] == 1

        # In-app notification to the student
        assert Notification.objects.filter(
            recipient=student_fixture.user,
            notification_type='reenrollment_required').count() == 1
        # Email sent to the student
        assert len(mail.outbox) == 1
        assert student_fixture.email in mail.outbox[0].to

    def test_fresh_template_is_not_flagged(
            self, institution, settings_active, student_fixture):
        settings_active.reenrollment_period_days = 365
        settings_active.save()
        emb = _make_template(student_fixture, timezone.now() - timedelta(days=10))

        result = flag_stale_embeddings()

        emb.refresh_from_db()
        assert emb.reenrollment_flagged_at is None
        assert result['stale_templates'] == 0
        assert Notification.objects.filter(
            notification_type='reenrollment_required').count() == 0

    def test_second_run_dedupes(self, institution, settings_active,
                                student_fixture):
        settings_active.reenrollment_period_days = 365
        settings_active.save()
        emb = _make_template(student_fixture,
                             timezone.now() - timedelta(days=400))

        first = flag_stale_embeddings()
        second = flag_stale_embeddings()

        assert first['newly_flagged'] == 1
        assert second['newly_flagged'] == 0
        assert second['already_flagged'] == 1
        assert Notification.objects.filter(
            notification_type='reenrollment_required').count() == 1
        assert len(mail.outbox) == 1

    def test_configured_period_controls_staleness(
            self, institution, settings_active, student_fixture):
        # 30-day period → a 60-day-old template is stale.
        settings_active.reenrollment_period_days = 30
        settings_active.save()
        emb = _make_template(student_fixture,
                             timezone.now() - timedelta(days=60))

        result = flag_stale_embeddings()

        emb.refresh_from_db()
        assert result['stale_templates'] == 1
        assert emb.reenrollment_flagged_at is not None

    def test_period_zero_disables_reminders(
            self, institution, settings_active, student_fixture):
        settings_active.reenrollment_period_days = 0
        settings_active.save()
        emb = _make_template(student_fixture,
                             timezone.now() - timedelta(days=999))

        result = flag_stale_embeddings()

        emb.refresh_from_db()
        assert result['stale_templates'] == 0
        assert emb.reenrollment_flagged_at is None
        assert len(mail.outbox) == 0

    def test_admin_summary_notification_created(
            self, institution, settings_active, student_fixture, admin_user):
        from apps.institutions.models import InstitutionMembership
        InstitutionMembership.objects.create(
            user=admin_user, institution=institution, role='school_admin')
        settings_active.reenrollment_period_days = 365
        settings_active.save()
        _make_template(student_fixture, timezone.now() - timedelta(days=400))

        flag_stale_embeddings()

        assert Notification.objects.filter(
            recipient=admin_user,
            notification_type='recognition_anomaly').count() == 1

    def test_institution_scope_argument(self, institution, settings_active,
                                        student_fixture):
        settings_active.reenrollment_period_days = 365
        settings_active.save()
        _make_template(student_fixture, timezone.now() - timedelta(days=400))

        # Scoped to a different institution → nothing flagged.
        from apps.institutions.models import Institution
        other = Institution.objects.create(name='Other', code='OTH', status='active')
        result = flag_stale_embeddings(institution_id=str(other.id))
        assert result['stale_templates'] == 0

        # Scoped to the right institution → flagged.
        result = flag_stale_embeddings(institution_id=str(institution.id))
        assert result['stale_templates'] == 1


# ---------------------------------------------------------------------------
# Flag cleared on re-enrollment
# ---------------------------------------------------------------------------

class TestReenrollmentClearsFlag:

    def test_self_enrollment_clears_flag(self, student_fixture, student_user,
                                         institution, settings_active):
        from unittest.mock import patch
        from rest_framework.test import APIClient
        from apps.embeddings.models import BiometricConsent
        from django.core.files.uploadedfile import SimpleUploadedFile
        import cv2

        student_client = APIClient()
        student_client.force_authenticate(user=student_user)

        settings_active.reenrollment_period_days = 365
        settings_active.save()
        old_emb = _make_template(student_fixture,
                                 timezone.now() - timedelta(days=400))
        flag_stale_embeddings()
        old_emb.refresh_from_db()
        assert old_emb.reenrollment_flagged_at is not None

        consent, _ = BiometricConsent.objects.get_or_create(student=student_fixture)
        consent.grant(recorded_by=student_fixture.user)

        rng = np.random.default_rng(3)
        noise = rng.integers(0, 255, (96, 96, 3)).astype('uint8')
        ok, buf = cv2.imencode('.jpg', noise)
        photo = SimpleUploadedFile('selfie.jpg', buf.tobytes(),
                                   content_type='image/jpeg')
        with patch('apps.embeddings.bulk._insight_detect',
                   return_value=lambda image: [{'bbox': [0, 0, 1, 1]}]), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_vec()):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': photo}, format='multipart')

        assert r.status_code == 201
        new_emb = FaceEmbedding.objects.get(id=r.data['embedding_id'])
        assert new_emb.reenrollment_flagged_at is None
        assert new_emb.is_active


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------

class TestReenrollmentWiring:

    def test_beat_schedule_contains_flag_task(self, settings):
        entry = settings.CELERY_BEAT_SCHEDULE.get('flag-stale-embeddings')
        assert entry is not None
        assert entry['task'] == 'apps.embeddings.bulk_tasks.flag_stale_embeddings'

    def test_reenrollment_period_helper_defaults(self, institution):
        obj = InstitutionSettings.objects.create(institution=institution)
        assert _reenrollment_period_days(institution) == obj.reenrollment_period_days
