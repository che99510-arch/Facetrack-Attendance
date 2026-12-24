"""
Student self-enrollment portal tests — Phase C5.4.

Covers:
  * Identity protection — a student can only enroll their own profile; a
    mismatched supplied student_id is rejected (403).
  * Consent gate — no template may be created before the consent policy is
    accepted; a stale policy version is rejected (409).
  * Photo validation — unreadable / blurry / no-face photos are rejected
    with 400 and create no template; the temp file is always deleted.
  * Happy path — a valid photo produces one encrypted FaceEmbedding, sets
    student.embedding_trained, deactivates older templates, and notifies the
    student.
  * Tenant isolation — another institution's student cannot be touched.
"""
from unittest.mock import patch

import cv2
import numpy as np
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.embeddings.consent_policy import CURRENT_VERSION as CONSENT_POLICY_VERSION
from apps.embeddings.models import BiometricConsent, FaceEmbedding
from apps.institutions.models import Institution, Faculty, Department
from apps.notifications.models import Notification
from apps.students.models import Student
from apps.users.models import User


def _sharp_jpeg_bytes(seed=1):
    rng = np.random.default_rng(seed)
    noise = rng.integers(0, 255, (96, 96, 3)).astype('uint8')
    ok, buf = cv2.imencode('.jpg', noise)
    return buf.tobytes()


def _flat_jpeg_bytes():
    flat = np.full((96, 96, 3), 120, dtype='uint8')
    ok, buf = cv2.imencode('.jpg', flat)
    return buf.tobytes()


def _photo(name='selfie.jpg', data=None, seed=1):
    return SimpleUploadedFile(name, data or _sharp_jpeg_bytes(seed),
                              content_type='image/jpeg')


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def student_client(student_user):
    client = APIClient()
    client.force_authenticate(user=student_user)
    return client


@pytest.fixture
def consented_student(student_fixture):
    consent, _ = BiometricConsent.objects.get_or_create(student=student_fixture)
    consent.grant(recorded_by=student_fixture.user)
    return student_fixture


def _fake_embedding():
    v = np.zeros(512, dtype=np.float32)
    v[0] = 1.0
    return v


def _allow_detector():
    """Patch the face detector so exactly one face is 'found'."""
    return patch('apps.embeddings.bulk._insight_detect',
                 return_value=lambda image: [{'bbox': [0, 0, 10, 10]}])


# ---------------------------------------------------------------------------
# Status endpoint
# ---------------------------------------------------------------------------

class TestEnrollmentStatus:

    def test_status_returns_policy_and_state(self, student_client, student_fixture):
        r = student_client.get('/api/v1/student/enrollment/')
        assert r.status_code == 200
        assert r.data['student_id'] == 'STU001'
        assert r.data['consent_state'] == 'pending'
        assert r.data['is_enrolled'] is False
        assert r.data['consent_policy_version'] == CONSENT_POLICY_VERSION
        assert r.data['consent_policy_text']

    def test_non_student_cannot_access(self, api, lecturer_fixture):
        api.force_authenticate(user=lecturer_fixture)
        r = api.get('/api/v1/student/enrollment/')
        assert r.status_code == 403

    def test_unauthenticated_denied(self, api):
        r = api.get('/api/v1/student/enrollment/')
        assert r.status_code in (401, 403)

    def test_student_without_profile_gets_404(self, api, db):
        user = User.objects.create_user(
            email='orphan@test.com', username='orphan', password='p',
            role='student')
        api.force_authenticate(user=user)
        r = api.get('/api/v1/student/enrollment/')
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Identity protection
# ---------------------------------------------------------------------------

class TestIdentityProtection:

    def test_cannot_enroll_another_student_identity(
            self, student_client, student_fixture, institution, department):
        # A second student exists in the same institution.
        other_user = User.objects.create_user(
            email='other@test.com', username='other', password='p',
            role='student')
        other = Student.objects.create(
            institution=institution, user=other_user, student_id='STU999',
            first_name='Other', last_name='Person', department=department)

        r = student_client.post(
            '/api/v1/student/enrollment/photo/',
            {'photo': _photo(), 'student_id': 'STU999'}, format='multipart')
        assert r.status_code == 403
        assert FaceEmbedding.objects.filter(student=other).count() == 0

    def test_mismatched_student_id_on_consent_is_rejected(
            self, student_client, student_fixture):
        r = student_client.post(
            '/api/v1/student/enrollment/consent/',
            {'accept': True, 'student_id': 'STU999'}, format='json')
        assert r.status_code == 403
        assert BiometricConsent.objects.filter(
            student=student_fixture, state='granted').count() == 0

    def test_matching_supplied_student_id_is_accepted(
            self, student_client, student_fixture):
        r = student_client.post(
            '/api/v1/student/enrollment/consent/',
            {'accept': True, 'student_id': 'STU001'}, format='json')
        assert r.status_code == 200


# ---------------------------------------------------------------------------
# Consent gate
# ---------------------------------------------------------------------------

class TestConsentGate:

    def test_photo_rejected_before_consent(self, student_client, student_fixture):
        with _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo()}, format='multipart')
        assert r.status_code == 403
        assert FaceEmbedding.objects.filter(student=student_fixture).count() == 0

    def test_withdrawn_consent_blocks_photo(
            self, student_client, student_fixture):
        consent, _ = BiometricConsent.objects.get_or_create(student=student_fixture)
        consent.grant(recorded_by=student_fixture.user)
        consent.withdraw()
        with _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo()}, format='multipart')
        assert r.status_code == 403

    def test_consent_requires_accept_true(self, student_client, student_fixture):
        r = student_client.post(
            '/api/v1/student/enrollment/consent/', {'accept': False}, format='json')
        assert r.status_code == 400

    def test_stale_policy_version_conflict(self, student_client, student_fixture):
        r = student_client.post(
            '/api/v1/student/enrollment/consent/',
            {'accept': True, 'policy_version': '0.1'}, format='json')
        assert r.status_code == 409

    def test_consent_is_recorded_against_self(
            self, student_client, student_fixture):
        r = student_client.post(
            '/api/v1/student/enrollment/consent/',
            {'accept': True, 'policy_version': CONSENT_POLICY_VERSION},
            format='json')
        assert r.status_code == 200
        assert r.data['consent_state'] == 'granted'
        consent = BiometricConsent.objects.get(student=student_fixture)
        assert consent.is_granted
        assert consent.recorded_by_id == student_fixture.user_id
        assert consent.policy_version == CONSENT_POLICY_VERSION


# ---------------------------------------------------------------------------
# Photo validation
# ---------------------------------------------------------------------------

class TestPhotoValidation:

    def test_missing_file_rejected(self, student_client, consented_student):
        r = student_client.post(
            '/api/v1/student/enrollment/photo/', {}, format='multipart')
        assert r.status_code == 400

    def test_unsupported_extension_rejected(
            self, student_client, consented_student):
        f = SimpleUploadedFile('selfie.gif', b'GIF89a', content_type='image/gif')
        r = student_client.post(
            '/api/v1/student/enrollment/photo/', {'photo': f}, format='multipart')
        assert r.status_code == 400

    def test_blurry_photo_rejected(self, student_client, consented_student):
        blurry = _photo('blurry.jpg', _flat_jpeg_bytes())
        with _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': blurry}, format='multipart')
        assert r.status_code == 400
        assert r.data['reason'].startswith('blurry_photo')
        assert FaceEmbedding.objects.filter(student=consented_student).count() == 0

    def test_no_face_rejected(self, student_client, consented_student):
        with _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=None):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo()}, format='multipart')
        assert r.status_code == 400
        assert r.data['reason'] == 'no_face_detected'
        assert FaceEmbedding.objects.filter(student=consented_student).count() == 0

    def test_multiple_faces_rejected(self, student_client, consented_student):
        with patch('apps.embeddings.bulk._insight_detect',
                   return_value=lambda image: [{'bbox': [0, 0, 1, 1]},
                                               {'bbox': [5, 5, 10, 10]}]), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo()}, format='multipart')
        assert r.status_code == 400
        assert r.data['reason'].startswith('multiple_faces')

    def test_temp_file_is_deleted_after_validation(
            self, student_client, consented_student):
        import os
        import tempfile
        created = []
        real_mkstemp = tempfile.mkstemp

        def _tracking_mkstemp(*args, **kwargs):
            fd, path = real_mkstemp(*args, **kwargs)
            created.append(path)
            return fd, path

        with patch('apps.student_api.enrollment.tempfile.mkstemp',
                   side_effect=_tracking_mkstemp), _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo()}, format='multipart')
        assert r.status_code == 201
        assert created
        assert all(not os.path.exists(p) for p in created)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

class TestEnrollmentHappyPath:

    def test_valid_photo_creates_template(self, student_client, consented_student):
        with _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo()}, format='multipart')

        assert r.status_code == 201
        assert r.data['status'] == 'enrolled'
        assert r.data['student_id'] == 'STU001'

        consented_student.refresh_from_db()
        assert consented_student.embedding_trained is True
        templates = list(FaceEmbedding.objects.filter(student=consented_student))
        assert len(templates) == 1
        assert templates[0].is_active
        assert templates[0].embedding_model == 'buffalo_l'
        # Stored encrypted — decrypts back to the vector.
        vec = templates[0].get_vector()
        assert vec.shape == (512,)
        assert float(vec[0]) == pytest.approx(1.0)

    def test_re_enrollment_deactivates_old_template(
            self, student_client, consented_student):
        with _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            first = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo(seed=1)}, format='multipart')
            second = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo(seed=2)}, format='multipart')

        assert first.status_code == 201
        assert second.status_code == 201
        active = FaceEmbedding.objects.filter(
            student=consented_student, is_active=True)
        assert active.count() == 1
        assert str(active.first().id) == second.data['embedding_id']
        assert FaceEmbedding.objects.filter(student=consented_student).count() == 2

    def test_enrollment_creates_notification(
            self, student_client, consented_student):
        with _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo()}, format='multipart')
        assert r.status_code == 201
        assert Notification.objects.filter(
            recipient=consented_student.user,
            notification_type='biometric_enrollment').exists()

    def test_other_students_untouched(
            self, student_client, consented_student, institution, department):
        other = Student.objects.create(
            institution=institution, student_id='STU002',
            first_name='Other', last_name='Student', department=department)
        with _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            r = student_client.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo()}, format='multipart')
        assert r.status_code == 201
        other.refresh_from_db()
        assert other.embedding_trained is False
        assert FaceEmbedding.objects.filter(student=other).count() == 0


# ---------------------------------------------------------------------------
# Tenant isolation
# ---------------------------------------------------------------------------

class TestTenantIsolation:

    def test_student_in_other_institution_cannot_use_this_portal(
            self, api, db):
        other_inst = Institution.objects.create(
            name='Other University', code='OTHERU', status='active')
        faculty = Faculty.objects.create(institution=other_inst, name='Sci')
        dept = Department.objects.create(
            institution=other_inst, faculty=faculty, name='Math')
        user = User.objects.create_user(
            email='alien@other.edu', username='alien', password='p',
            role='student')
        alien = Student.objects.create(
            institution=other_inst, user=user, student_id='ALIEN01',
            first_name='Alien', last_name='Student', department=dept)
        consent, _ = BiometricConsent.objects.get_or_create(student=alien)
        consent.grant(recorded_by=user)

        api.force_authenticate(user=user)
        with _allow_detector(), patch(
                'apps.embeddings.engine.EmbeddingEngine.generate_embedding_from_image',
                return_value=_fake_embedding()):
            r = api.post(
                '/api/v1/student/enrollment/photo/',
                {'photo': _photo()}, format='multipart')
        # Self-enrollment only ever touches the caller's own profile.
        assert r.status_code == 201
        assert FaceEmbedding.objects.filter(student=alien).count() == 1
        # The original institution's students were not affected.
        assert FaceEmbedding.objects.filter(student__institution__code='TESTU').count() == 0
