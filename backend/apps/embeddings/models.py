"""
Biometric models — institution-scoped, encrypted at rest (spec §13).

Security posture (spec §9, §13):
- Embeddings are encrypted with Fernet symmetric encryption before storage.
  The encryption key lives in settings / environment variables, never in code.
- Raw face images are NOT retained after embedding generation (deleted by
  the retention cleanup task per institution retention policy).
- Unknown-face snapshots follow the same retention policy.
- pickle is NOT used — embeddings are serialized as raw numpy float32 bytes
  with a 4-byte shape header, so deserialization never executes arbitrary code.
- Biometric consent must be granted before enrollment and recognition.

Model licensing:
  dlib / face_recognition (MIT) — https://github.com/ageitgey/face_recognition
  face_recognition_models (CC0 for shape predictor, MIT for DLIB face recognition model)
  OpenCV (Apache 2.0)
"""
import uuid
import struct
import numpy as np
from django.db import models
from django.conf import settings


# ---------------------------------------------------------------------------
# Encryption helpers — Fernet (AES-128-CBC + HMAC-SHA256), key from settings
# ---------------------------------------------------------------------------

def _fernet():
    from cryptography.fernet import Fernet
    key = getattr(settings, 'BIOMETRIC_ENCRYPTION_KEY', '')
    if not key:
        raise RuntimeError(
            'BIOMETRIC_ENCRYPTION_KEY must be set in settings / environment. '
            'Generate one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        )
    return Fernet(key.encode() if isinstance(key, str) else key)


def serialize_embedding(arr: np.ndarray) -> bytes:
    """
    Serialize a 1-D float32 numpy array to raw bytes.
    Format: 4-byte uint32 length header + raw float32 data.
    No pickle — safe to deserialize without executing code.
    """
    arr = arr.astype(np.float32)
    length = struct.pack('<I', arr.shape[0])
    return length + arr.tobytes()


def deserialize_embedding(data: bytes) -> np.ndarray:
    length = struct.unpack('<I', data[:4])[0]
    return np.frombuffer(data[4:4 + length * 4], dtype=np.float32).copy()


def encrypt_embedding(arr: np.ndarray) -> bytes:
    return _fernet().encrypt(serialize_embedding(arr))


def decrypt_embedding(ciphertext: bytes) -> np.ndarray:
    return deserialize_embedding(_fernet().decrypt(ciphertext))


# ---------------------------------------------------------------------------
# Biometric Consent
# ---------------------------------------------------------------------------

class BiometricConsent(models.Model):
    """
    Explicit biometric consent record (spec §13).
    Enrollment and recognition are blocked until consent is granted.
    Withdrawal triggers a deletion workflow.
    """
    class ConsentState(models.TextChoices):
        GRANTED = 'granted', 'Granted'
        WITHDRAWN = 'withdrawn', 'Withdrawn'
        PENDING = 'pending', 'Pending'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.OneToOneField(
        'students.Student', on_delete=models.CASCADE,
        related_name='biometric_consent')
    state = models.CharField(max_length=20, choices=ConsentState.choices,
                              default=ConsentState.PENDING)
    granted_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    scope = models.CharField(max_length=200, default='attendance_recognition',
                              help_text='Comma-separated consent scopes')
    # Who recorded the consent (school admin or the student themselves)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    # Versioned consent evidence (Phase C7-A): the policy version agreed to
    # and a verbatim snapshot of the text shown at the time.
    policy_version = models.CharField(
        max_length=20, blank=True, default='',
        help_text='Consent policy version agreed to (e.g. 2.0)')
    policy_text_snapshot = models.TextField(
        blank=True, default='',
        help_text='Exact policy wording presented when consent was recorded')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'biometric_consent'

    def __str__(self):
        return f'Consent({self.student_id}): {self.state}'

    @property
    def is_granted(self):
        return self.state == self.ConsentState.GRANTED

    def grant(self, recorded_by=None, policy_version=None, policy_text=None):
        """Record consent against the given (or current) policy version."""
        from django.utils import timezone
        from .consent_policy import current_policy, get_policy
        if policy_version is None:
            policy = current_policy()
            policy_version = policy['version']
            policy_text = policy_text or policy['text']
        elif policy_text is None:
            policy = get_policy(policy_version)
            if policy:
                policy_text = policy['text']
        self.state = self.ConsentState.GRANTED
        self.granted_at = timezone.now()
        self.withdrawn_at = None
        if recorded_by:
            self.recorded_by = recorded_by
        if policy_version:
            self.policy_version = policy_version
        if policy_text:
            self.policy_text_snapshot = policy_text
        self.save()

    def withdraw(self, recorded_by=None, request=None):
        """Withdraw consent and trigger biometric deletion + receipt (C7-B)."""
        from django.utils import timezone
        self.state = self.ConsentState.WITHDRAWN
        self.withdrawn_at = timezone.now()
        if recorded_by:
            self.recorded_by = recorded_by
        self.save()
        # Delete all templates for this student
        deleted = FaceEmbedding.objects.filter(student=self.student).count()
        FaceEmbedding.objects.filter(student=self.student).delete()
        # Reset the student's enrollment flag so they can re-enroll later
        try:
            self.student.embedding_trained = False
            self.student.save(update_fields=['embedding_trained'])
        except Exception:
            pass
        # Issue an immutable deletion receipt (Phase C7-B)
        try:
            from .deletion import issue_deletion_receipt
            issue_deletion_receipt(
                student=self.student,
                trigger='consent_withdrawn',
                requested_by=recorded_by,
                deleted_embeddings=deleted,
                request=request,
            )
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Face Embedding (encrypted, multiple templates per student)
# ---------------------------------------------------------------------------

class FaceEmbedding(models.Model):
    """
    One encrypted face embedding template for a student.
    A student may have multiple templates (one per session or photo batch)
    for improved robustness — the cache loads all active templates and
    averages them for matching.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        'students.Student', on_delete=models.CASCADE,
        related_name='face_embeddings')
    # Encrypted binary — Fernet(serialize_embedding(np.float32 array))
    # NOT pickle. NOT plaintext. Decrypted only in-process by the recognition
    # engine — never serialized into API responses.
    embedding_encrypted = models.BinaryField(
        null=True, blank=True,
        help_text='Fernet-encrypted float32 face embedding vector')
    embedding_model = models.CharField(max_length=100, default='face_recognition_v1')
    photo_count = models.PositiveIntegerField(default=0,
        help_text='Number of photos used to derive this template')
    is_active = models.BooleanField(default=True)
    trained_at = models.DateTimeField(null=True, blank=True)
    # Set when the template is flagged as stale and the student has been
    # asked to re-enroll; cleared when a fresh template replaces it.
    reenrollment_flagged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'face_embeddings'
        indexes = [
            models.Index(fields=['student', 'is_active']),
        ]

    def __str__(self):
        return f'Embedding({self.student_id}) [{self.embedding_model}]'

    def get_vector(self) -> np.ndarray:
        """Decrypt and return the embedding as a numpy array."""
        if not self.embedding_encrypted:
            raise ValueError('No embedding data stored.')
        return decrypt_embedding(bytes(self.embedding_encrypted))

    def set_vector(self, arr: np.ndarray):
        """Encrypt and store the embedding."""
        self.embedding_encrypted = encrypt_embedding(arr)


# ---------------------------------------------------------------------------
# Embedding Training Job (unchanged — tracks async training progress)
# ---------------------------------------------------------------------------

class EmbeddingTrainingJob(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        RUNNING = 'running', 'Running'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job_type = models.CharField(max_length=20,
        choices=[('full', 'Full'), ('incremental', 'Incremental')])
    status = models.CharField(max_length=20, choices=Status.choices,
                               default=Status.PENDING)
    total_students = models.PositiveIntegerField(default=0)
    processed_students = models.PositiveIntegerField(default=0)
    failed_students = models.PositiveIntegerField(default=0)
    error_log = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'embedding_training_jobs'

    def __str__(self):
        return f'TrainingJob {self.id} ({self.status})'


class BulkEnrollmentJob(models.Model):
    """
    Phase C5 — one CSV + photo-ZIP batch enrollment run for an institution.

    The CSV carries student roster rows; the ZIP carries enrollment photos
    keyed by filename (e.g. DUT/CS/2024/0001.jpg or 0001_2.jpg for extra
    photos of the same student). Photos are quality-validated, embeddings are
    generated with InsightFace, stored encrypted, and the raw photos are then
    deleted per the retention policy.
    """
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        RUNNING = 'running', 'Running'
        COMPLETED = 'completed', 'Completed'
        PARTIAL = 'partial', 'Completed With Failures'
        FAILED = 'failed', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='bulk_enrollment_jobs')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='bulk_enrollment_jobs')
    status = models.CharField(max_length=20, choices=Status.choices,
                              default=Status.PENDING)
    csv_filename = models.CharField(max_length=255, blank=True)
    zip_filename = models.CharField(max_length=255, blank=True)

    students_total = models.PositiveIntegerField(default=0)
    students_created = models.PositiveIntegerField(default=0)
    photos_matched = models.PositiveIntegerField(default=0)
    photos_valid = models.PositiveIntegerField(default=0)
    embeddings_trained = models.PositiveIntegerField(default=0)
    failures_count = models.PositiveIntegerField(default=0)
    failure_detail = models.JSONField(default=list, blank=True,
        help_text='[{student_id, reason}] — capped at the first 200 entries')

    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'bulk_enrollment_jobs'
        ordering = ['-created_at']

    def __str__(self):
        return f'BulkEnrollment {self.id} ({self.status})'


# ---------------------------------------------------------------------------
# Data deletion receipts — Phase C7-B
# ---------------------------------------------------------------------------

class DataDeletionReceipt(models.Model):
    """
    Immutable evidence that a student's biometric / personal data was erased.

    Issued whenever:
      * the student withdraws biometric consent,
      * an admin deletes a student's face template, or
      * a student requests deletion of their data.

    Receipts deliberately keep only non-sensitive identifiers (student_id,
    institution name) — never the deleted template itself — so the record
    itself does not reintroduce the data it attests was deleted.
    """
    class Trigger(models.TextChoices):
        CONSENT_WITHDRAWN = 'consent_withdrawn', 'Consent Withdrawn'
        ADMIN_DELETE = 'admin_delete', 'Admin Deletion'
        STUDENT_REQUEST = 'student_request', 'Student Request'
        RETENTION_PURGE = 'retention_purge', 'Retention Purge'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    receipt_number = models.CharField(max_length=40, unique=True)
    student = models.ForeignKey(
        'students.Student', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='deletion_receipts')
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.SET_NULL, null=True,
        blank=True, related_name='deletion_receipts')
    student_identifier = models.CharField(
        max_length=80, blank=True,
        help_text='Institution student ID at time of deletion (kept if FK nulled)')
    trigger = models.CharField(max_length=30, choices=Trigger.choices)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
        blank=True, related_name='deletion_receipts')
    deleted_embeddings = models.PositiveIntegerField(default=0)
    deleted_photos = models.PositiveIntegerField(default=0)
    deleted_other = models.JSONField(
        default=dict, blank=True,
        help_text='Counts of other erased records and anonymized totals summary')
    anonymized_historical_totals = models.JSONField(
        default=dict, blank=True,
        help_text='Preserved anonymized historical attendance totals (no PII)')
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'data_deletion_receipts'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['student']),
            models.Index(fields=['institution', 'created_at']),
            models.Index(fields=['receipt_number']),
        ]

    def __str__(self):
        return f'Receipt {self.receipt_number} ({self.trigger})'
