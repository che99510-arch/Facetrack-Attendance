"""
Biometrics tests (Milestone 4 gate, spec §13):
- Encrypted-at-rest: DB blob differs from plaintext
- Decrypt round-trip: get_vector() returns the original array
- Consent-blocked enrollment: training task returns blocked
- Consent grant/withdraw lifecycle
- Withdrawal deletes all templates
- Retention: deletion function exists and runs without error
"""
import pytest
import numpy as np
from unittest.mock import patch, MagicMock
from apps.embeddings.models import (
    FaceEmbedding, BiometricConsent,
    serialize_embedding, deserialize_embedding,
    encrypt_embedding, decrypt_embedding,
)


# ---------------------------------------------------------------------------
# Pure serialization (no DB, no Fernet key needed)
# ---------------------------------------------------------------------------

class TestEmbeddingSerialization:

    def test_round_trip_float32(self):
        arr = np.array([0.1, 0.2, 0.3, -0.5, 1.0], dtype=np.float32)
        raw = serialize_embedding(arr)
        recovered = deserialize_embedding(raw)
        np.testing.assert_array_almost_equal(arr, recovered)

    def test_512d_vector(self):
        arr = np.random.rand(512).astype(np.float32)
        raw = serialize_embedding(arr)
        recovered = deserialize_embedding(raw)
        assert recovered.shape == (512,)
        np.testing.assert_array_almost_equal(arr, recovered)

    def test_no_pickle_in_output(self):
        arr = np.random.rand(512).astype(np.float32)
        raw = serialize_embedding(arr)
        # pickle protocol 4+ magic bytes: b'\x80\x04' or b'\x80\x05'
        # Our format is 4-byte length header + raw float32 — not pickle
        assert not raw.startswith(b'\x80\x04')
        assert not raw.startswith(b'\x80\x05')
        # The 4-byte header encodes the array length (128 = 0x80 in little-endian)
        # so 0x80000000 = 128 — confirming it's our custom header, not pickle
        import struct
        length = struct.unpack('<I', raw[:4])[0]
        assert length == 512


class TestEncryptedAtRest:

    def test_ciphertext_differs_from_plaintext(self):
        arr = np.random.rand(512).astype(np.float32)
        raw = serialize_embedding(arr)
        encrypted = encrypt_embedding(arr)
        # Fernet output is base64-encoded — plaintext should not be present
        assert raw not in encrypted
        assert encrypted != raw

    def test_decrypt_round_trip(self):
        arr = np.random.rand(512).astype(np.float32)
        encrypted = encrypt_embedding(arr)
        recovered = decrypt_embedding(encrypted)
        np.testing.assert_array_almost_equal(arr, recovered, decimal=5)

    def test_different_calls_produce_different_ciphertext(self):
        """Fernet includes a random IV — same plaintext ≠ same ciphertext."""
        arr = np.random.rand(512).astype(np.float32)
        c1 = encrypt_embedding(arr)
        c2 = encrypt_embedding(arr)
        assert c1 != c2

    def test_tampered_ciphertext_raises(self):
        from cryptography.fernet import InvalidToken
        arr = np.random.rand(512).astype(np.float32)
        encrypted = bytearray(encrypt_embedding(arr))
        # Flip a byte in the middle of the ciphertext
        encrypted[30] ^= 0xFF
        with pytest.raises(Exception):  # InvalidToken or similar
            decrypt_embedding(bytes(encrypted))


# ---------------------------------------------------------------------------
# DB-level model tests
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestFaceEmbeddingModel:

    def test_set_and_get_vector(self, student_fixture):
        arr = np.random.rand(512).astype(np.float32)
        emb = FaceEmbedding(student=student_fixture, photo_count=3, is_active=True)
        emb.set_vector(arr)
        emb.save()

        saved = FaceEmbedding.objects.get(id=emb.id)
        recovered = saved.get_vector()
        np.testing.assert_array_almost_equal(arr, recovered, decimal=5)

    def test_stored_bytes_are_not_plaintext_numpy(self, student_fixture):
        """The binary field should not equal the raw serialized bytes."""
        arr = np.random.rand(512).astype(np.float32)
        emb = FaceEmbedding(student=student_fixture, photo_count=1, is_active=True)
        emb.set_vector(arr)
        emb.save()

        raw = serialize_embedding(arr)
        saved = FaceEmbedding.objects.get(id=emb.id)
        assert bytes(saved.embedding_encrypted) != raw


@pytest.mark.django_db
class TestBiometricConsent:

    def test_grant_consent(self, student_fixture, admin_user):
        consent = BiometricConsent.objects.create(student=student_fixture)
        assert not consent.is_granted
        consent.grant(recorded_by=admin_user)
        consent.refresh_from_db()
        assert consent.is_granted
        assert consent.granted_at is not None

    def test_withdraw_consent_deletes_embeddings(self, student_fixture, admin_user):
        consent = BiometricConsent.objects.create(student=student_fixture)
        consent.grant(recorded_by=admin_user)

        # Create a dummy embedding
        arr = np.random.rand(512).astype(np.float32)
        emb = FaceEmbedding(student=student_fixture, photo_count=1, is_active=True)
        emb.set_vector(arr)
        emb.save()
        assert FaceEmbedding.objects.filter(student=student_fixture).count() == 1

        # Withdraw
        consent.withdraw(recorded_by=admin_user)
        assert FaceEmbedding.objects.filter(student=student_fixture).count() == 0
        assert consent.state == BiometricConsent.ConsentState.WITHDRAWN

    def test_training_blocked_without_consent(self, student_fixture):
        """train_student_embeddings returns blocked when no consent exists."""
        from apps.embeddings.tasks import train_student_embeddings
        # No BiometricConsent row → blocked
        result = train_student_embeddings(str(student_fixture.id))
        assert result['status'] == 'blocked'
        assert 'consent' in result['reason']

    def test_training_blocked_with_pending_consent(self, student_fixture):
        BiometricConsent.objects.create(student=student_fixture,
                                         state='pending')
        from apps.embeddings.tasks import train_student_embeddings
        result = train_student_embeddings(str(student_fixture.id))
        assert result['status'] == 'blocked'


# ---------------------------------------------------------------------------
# Training dispatch: never block the HTTP response (eager deployments have no
# worker, so the first training run downloads ~275MB inline and the server
# kills the request). Broker deployments keep .delay() semantics.
# ---------------------------------------------------------------------------

class TestDispatchStudentTraining:
    def test_eager_mode_runs_task_in_background_thread(self, settings):
        from apps.embeddings.tasks import dispatch_student_training
        settings.CELERY_TASK_ALWAYS_EAGER = True
        with patch(
            'apps.embeddings.tasks.train_student_embeddings.apply'
        ) as apply_mock:
            thread = dispatch_student_training('student-123')
            thread.join(timeout=10)
            assert not thread.is_alive()
        apply_mock.assert_called_once_with(args=['student-123'])

    def test_broker_mode_uses_delay(self, settings):
        from apps.embeddings.tasks import dispatch_student_training
        settings.CELERY_TASK_ALWAYS_EAGER = False
        with patch(
            'apps.embeddings.tasks.train_student_embeddings.delay'
        ) as delay_mock:
            dispatch_student_training('student-123')
        delay_mock.assert_called_once_with('student-123')


@pytest.mark.django_db
class TestTrainingDispatchEndpoints:
    """Regression: the dispatch refactor must keep both POST endpoints working.

    An import/call mismatch (NameError) in either view only fires at request
    time, so these tests execute the real endpoints with dispatch mocked.
    """

    @staticmethod
    def _jpeg_bytes():
        from PIL import Image
        import io
        buf = io.BytesIO()
        Image.new('RGB', (16, 16), color='red').save(buf, format='JPEG')
        return buf.getvalue()

    def test_photo_upload_dispatches_training(self, settings, tmp_path,
                                              admin_user, student_fixture):
        from rest_framework.test import APIClient
        from django.core.files.uploadedfile import SimpleUploadedFile
        settings.MEDIA_ROOT = tmp_path
        client = APIClient()
        client.force_authenticate(user=admin_user)
        photo = SimpleUploadedFile('face.jpg', self._jpeg_bytes(),
                                   content_type='image/jpeg')
        with patch('apps.students.views.dispatch_student_training') as dispatch_mock:
            r = client.post(
                f'/api/v1/students/{student_fixture.id}/photos/',
                {'photos': [photo], 'photo_source': 'manual_upload'},
                format='multipart')
        assert r.status_code == 201, r.content[:500]
        dispatch_mock.assert_called_once_with(str(student_fixture.id))

    def test_manual_train_endpoint_dispatches_training(self, admin_user,
                                                       student_fixture):
        from rest_framework.test import APIClient
        from apps.embeddings.models import BiometricConsent
        consent = BiometricConsent.objects.create(student=student_fixture)
        consent.grant(recorded_by=admin_user)
        client = APIClient()
        client.force_authenticate(user=admin_user)
        with patch('apps.embeddings.views.dispatch_student_training') as dispatch_mock:
            r = client.post(f'/api/v1/embeddings/train/{student_fixture.id}/')
        assert r.status_code == 202, r.content[:500]
        dispatch_mock.assert_called_once_with(str(student_fixture.id))
