"""
System audit log model
"""
import uuid
from django.db import models
from apps.users.models import User


class SystemAuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='audit_logs')
    action = models.CharField(max_length=200)
    resource_type = models.CharField(max_length=100, blank=True)
    resource_id = models.CharField(max_length=200, blank=True)
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    extra_data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'system_audit_logs'
        indexes = [
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['action']),
            models.Index(fields=['resource_type', 'resource_id']),
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} by {self.user_id} at {self.created_at}'


class BackupLog(models.Model):
    """
    Immutable record of a verified platform backup run.

    Operators run the database dump + media snapshot (see
    ``docs/deployment.md`` §Backup Strategy), verify the artifacts, then
    record the run via ``manage.py record_backup``. The platform health
    endpoint surfaces the latest run so stale backups are visible
    instead of silent.
    """

    class Scope(models.TextChoices):
        FULL = 'full', 'Full (database + media)'
        DATABASE = 'database', 'Database only'
        MEDIA = 'media', 'Media only'

    class Status(models.TextChoices):
        VERIFIED = 'verified', 'Verified'
        FAILED = 'failed', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scope = models.CharField(max_length=16, choices=Scope.choices,
                             default=Scope.FULL)
    status = models.CharField(max_length=16, choices=Status.choices,
                              default=Status.VERIFIED)
    # Operator-supplied artifact locator (path/URI) — never a secret.
    location = models.CharField(max_length=500, blank=True, default='')
    size_bytes = models.BigIntegerField(null=True, blank=True)
    checksum_sha256 = models.CharField(max_length=64, blank=True, default='')
    note = models.CharField(max_length=500, blank=True, default='')
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL,
                                    null=True, blank=True,
                                    related_name='recorded_backups')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'backup_logs'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.scope} backup {self.status} at {self.created_at}'


class AttendanceOverride(models.Model):
    """
    Auditable record of every manual attendance correction (spec §12).
    The original recognition history and PresenceIntervals are NEVER deleted;
    this model records what changed, who changed it, and why.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                              related_name='attendance_overrides')
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='attendance_overrides')
    student = models.ForeignKey(
        'students.Student', on_delete=models.CASCADE,
        related_name='attendance_overrides')
    session = models.ForeignKey(
        'attendance_sessions.AttendanceSession', on_delete=models.CASCADE,
        related_name='attendance_overrides')
    previous_status = models.CharField(max_length=30)
    updated_status = models.CharField(max_length=30)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'attendance_overrides'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['session', 'student']),
            models.Index(fields=['institution', 'created_at']),
        ]

    def __str__(self):
        return (f'Override {self.student_id} in {self.session_id}: '
                f'{self.previous_status}→{self.updated_status}')


class SessionReceipt(models.Model):
    """
    Immutable, cryptographically hashed session attendance receipt.

    Issued on session finalization (version 1) and re-versioned whenever a
    manual attendance override modifies any record in that session, keeping
    a full ``supersedes_receipt`` chain and canonical JSON SHA-256 hash.
    """
    class ReceiptType(models.TextChoices):
        SESSION_FINALIZATION = 'session_finalization', 'Session Finalization'
        OVERRIDE_REVISION = 'override_revision', 'Override Revision'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='session_receipts', db_index=True)
    session = models.ForeignKey(
        'attendance_sessions.AttendanceSession', on_delete=models.CASCADE,
        related_name='receipts', db_index=True)
    receipt_number = models.CharField(max_length=64, unique=True)
    receipt_type = models.CharField(
        max_length=30, choices=ReceiptType.choices,
        default=ReceiptType.SESSION_FINALIZATION)
    version = models.PositiveIntegerField(default=1)
    supersedes_receipt = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='superseded_by')
    canonical_payload = models.JSONField(default=dict, blank=True)
    canonical_hash = models.CharField(max_length=64)
    signature = models.CharField(max_length=256, blank=True, default='')
    signature_algorithm = models.CharField(max_length=32, blank=True, default='HMAC-SHA256')
    signing_key_id = models.CharField(
        max_length=64, blank=True, default='',
        help_text='Non-secret fingerprint of the HMAC or Ed25519 signing key')
    public_key_pem = models.TextField(
        blank=True, default='',
        help_text='Ed25519 public key PEM for independent verification (no private key material)')
    is_current = models.BooleanField(default=True)
    issued_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='issued_session_receipts')
    reason = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'session_receipts'
        ordering = ['-version', '-created_at']
        indexes = [
            models.Index(fields=['session', 'version']),
            models.Index(fields=['institution', 'created_at']),
            models.Index(fields=['receipt_number']),
        ]

    def __str__(self):
        return f'Receipt {self.receipt_number} v{self.version} ({self.receipt_type})'
