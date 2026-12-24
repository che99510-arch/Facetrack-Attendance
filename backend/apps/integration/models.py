"""
Integration models — per-institution SMS connections, sync runs, and logs.
"""
import uuid
from django.db import models
from apps.institutions.defaults import bootstrap_default_institution


class SMSConnection(models.Model):
    """
    Per-institution connection configuration to an external School Management System.
    Credentials are stored encrypted (Fernet, same key as biometrics).
    """
    class AdapterType(models.TextChoices):
        REST = 'rest', 'REST API'
        SIMULATED = 'simulated', 'Simulated SMS (Demo)'
        CSV = 'csv', 'CSV / File Import'
        MOCK = 'mock', 'Mock (Testing)'

    class ConnectionStatus(models.TextChoices):
        ACTIVE = 'active', 'Active'
        INACTIVE = 'inactive', 'Inactive'
        ERROR = 'error', 'Connection Error'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='sms_connections')
    name = models.CharField(max_length=100, default='Primary SMS')
    adapter_type = models.CharField(max_length=20, choices=AdapterType.choices,
                                     default=AdapterType.SIMULATED)
    base_url = models.CharField(max_length=500, blank=True)
    # Credentials stored encrypted; use get_api_key() / set_api_key()
    _api_key_encrypted = models.BinaryField(blank=True, null=True,
                                             db_column='api_key_encrypted')
    # Stage 3: webhook signing secret (encrypted) + rotation audit trail
    _webhook_secret_encrypted = models.BinaryField(blank=True, null=True,
                                                   db_column='webhook_secret_encrypted')
    api_key_rotated_at = models.DateTimeField(null=True, blank=True)
    webhook_secret_rotated_at = models.DateTimeField(null=True, blank=True)
    # Stage 6: per-connector field mapping {source_field: target_field} used
    # to normalise records pulled from an external SMS into FaceTrack fields.
    field_mapping = models.JSONField(default=dict, blank=True)
    timeout_seconds = models.PositiveIntegerField(default=30)
    connection_status = models.CharField(max_length=20,
        choices=ConnectionStatus.choices, default=ConnectionStatus.INACTIVE)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'sms_connections'
        constraints = [
            models.UniqueConstraint(fields=['institution', 'name'],
                                    name='uniq_sms_connection_per_institution'),
        ]

    def __str__(self):
        return f'{self.name} ({self.adapter_type}) @ {self.institution_id}'

    def set_api_key(self, plaintext: str):
        from apps.embeddings.models import encrypt_embedding
        import numpy as np
        # Encode as bytes, pad to float32-compatible array
        key_bytes = plaintext.encode('utf-8')
        # Store encrypted using the same Fernet key
        from django.conf import settings
        from cryptography.fernet import Fernet
        f = Fernet(settings.BIOMETRIC_ENCRYPTION_KEY.encode()
                   if isinstance(settings.BIOMETRIC_ENCRYPTION_KEY, str)
                   else settings.BIOMETRIC_ENCRYPTION_KEY)
        self._api_key_encrypted = f.encrypt(key_bytes)

    def get_api_key(self) -> str:
        if not self._api_key_encrypted:
            return ''
        from django.conf import settings
        from cryptography.fernet import Fernet
        f = Fernet(settings.BIOMETRIC_ENCRYPTION_KEY.encode()
                   if isinstance(settings.BIOMETRIC_ENCRYPTION_KEY, str)
                   else settings.BIOMETRIC_ENCRYPTION_KEY)
        return f.decrypt(bytes(self._api_key_encrypted)).decode('utf-8')

    def set_webhook_secret(self, plaintext: str):
        from django.conf import settings
        from cryptography.fernet import Fernet
        f = Fernet(settings.BIOMETRIC_ENCRYPTION_KEY.encode()
                   if isinstance(settings.BIOMETRIC_ENCRYPTION_KEY, str)
                   else settings.BIOMETRIC_ENCRYPTION_KEY)
        self._webhook_secret_encrypted = f.encrypt(plaintext.encode('utf-8'))

    def get_webhook_secret(self) -> str:
        if not self._webhook_secret_encrypted:
            return ''
        from django.conf import settings
        from cryptography.fernet import Fernet
        f = Fernet(settings.BIOMETRIC_ENCRYPTION_KEY.encode()
                   if isinstance(settings.BIOMETRIC_ENCRYPTION_KEY, str)
                   else settings.BIOMETRIC_ENCRYPTION_KEY)
        return f.decrypt(bytes(self._webhook_secret_encrypted)).decode('utf-8')


class SyncRun(models.Model):
    """Tracks one complete synchronization run for an institution."""
    class RunType(models.TextChoices):
        FULL = 'full', 'Full Sync'
        INCREMENTAL = 'incremental', 'Incremental Sync'
        ATTENDANCE_PUSH = 'attendance_push', 'Attendance Push'

    class RunStatus(models.TextChoices):
        RUNNING = 'running', 'Running'
        SUCCESS = 'success', 'Success'
        PARTIAL = 'partial', 'Partial (some errors)'
        FAILED = 'failed', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(SMSConnection, on_delete=models.CASCADE,
                                    related_name='sync_runs')
    run_type = models.CharField(max_length=20, choices=RunType.choices)
    status = models.CharField(max_length=20, choices=RunStatus.choices,
                               default=RunStatus.RUNNING)
    records_fetched = models.PositiveIntegerField(default=0)
    records_created = models.PositiveIntegerField(default=0)
    records_updated = models.PositiveIntegerField(default=0)
    records_failed = models.PositiveIntegerField(default=0)
    error_detail = models.TextField(blank=True)
    # ISO8601 cursor for incremental sync — the last updated_at seen
    sync_cursor = models.CharField(max_length=50, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'sync_runs'
        ordering = ['-started_at']

    def __str__(self):
        return f'SyncRun {self.id} ({self.run_type}/{self.status})'


class SynchronizationLog(models.Model):
    """Logs one attendance record push to the external SMS."""
    class SyncStatus(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SUCCESS = 'success', 'Success'
        FAILED = 'failed', 'Failed'
        RETRYING = 'retrying', 'Retrying'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    attendance_record = models.ForeignKey(
        'attendance.AttendanceRecord', on_delete=models.CASCADE,
        related_name='sync_logs')
    sync_status = models.CharField(max_length=20, choices=SyncStatus.choices,
                                    default=SyncStatus.PENDING)
    attempt_count = models.PositiveIntegerField(default=0)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    response_code = models.IntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    # Idempotency key sent with each push — prevents duplicate records in SMS
    idempotency_key = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'synchronization_logs'
        indexes = [
            models.Index(fields=['sync_status']),
            models.Index(fields=['attendance_record']),
        ]

    def __str__(self):
        return f'SyncLog {self.id} ({self.sync_status})'
