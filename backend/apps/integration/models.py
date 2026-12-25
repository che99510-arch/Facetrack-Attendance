"""
Integration models — per-institution SMS connections, sync runs, and logs.
"""
import uuid
from django.db import models
from django.utils import timezone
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
    # Production REST connector options (real school systems):
    # - auth_scheme: how the stored API key is presented to the school API
    # - api_key_header_name: header used when auth_scheme == 'api_key'
    # - auth_username: username used when auth_scheme == 'basic'
    # - endpoint_overrides: {endpoint_key: path} for non-standard school APIs
    # - verify_tls: disable ONLY for on-prem school servers with self-signed certs
    class AuthScheme(models.TextChoices):
        BEARER = 'bearer', 'Bearer Token'
        API_KEY = 'api_key', 'API Key Header'
        BASIC = 'basic', 'HTTP Basic'

    auth_scheme = models.CharField(max_length=20, choices=AuthScheme.choices,
                                   default=AuthScheme.BEARER)
    api_key_header_name = models.CharField(max_length=60, default='X-API-Key')
    auth_username = models.CharField(max_length=150, blank=True, default='')
    endpoint_overrides = models.JSONField(default=dict, blank=True)
    verify_tls = models.BooleanField(default=True)
    # Stage 6: per-connector field mapping {source_field: target_field} used
    # to normalise records pulled from an external SMS into FaceTrack fields.
    field_mapping = models.JSONField(default=dict, blank=True)
    max_enrollment_drop_pct = models.FloatField(
        default=25.0,
        help_text='Hold full sync when incoming enrollment drops by more than this percentage (0-100).')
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
        HELD = 'held', 'Held (Safety Guard)'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(SMSConnection, on_delete=models.CASCADE,
                                    related_name='sync_runs')
    run_type = models.CharField(max_length=20, choices=RunType.choices)
    status = models.CharField(max_length=20, choices=RunStatus.choices,
                               default=RunStatus.RUNNING)
    dry_run = models.BooleanField(default=False)
    records_fetched = models.PositiveIntegerField(default=0)
    records_created = models.PositiveIntegerField(default=0)
    records_updated = models.PositiveIntegerField(default=0)
    records_failed = models.PositiveIntegerField(default=0)
    error_detail = models.TextField(blank=True)
    diff_summary = models.JSONField(default=dict, blank=True)
    hold_reason = models.TextField(blank=True, default='')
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


class DeadLetterWebhook(models.Model):
    """
    Dead-letter monitor entry for failed outbound webhooks, attendance pushes,
    or SMS synchronization deliveries (Phase 6 Platform Super Admin & Compliance).

    Never stores raw API keys, webhook secrets, or unredacted credentials.
    """
    class SourceType(models.TextChoices):
        WEBHOOK = 'webhook', 'Outbound Webhook'
        ATTENDANCE_PUSH = 'attendance_push', 'Attendance Push'
        SMS_SYNC = 'sms_sync', 'SMS Sync'

    class Status(models.TextChoices):
        DEAD_LETTER = 'dead_letter', 'Dead Letter'
        RETRYING = 'retrying', 'Retrying'
        RESOLVED = 'resolved', 'Resolved'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='dead_letter_webhooks')
    connection = models.ForeignKey(
        SMSConnection, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='dead_letter_webhooks')
    sync_log = models.ForeignKey(
        SynchronizationLog, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='dead_letter_webhooks')
    source_type = models.CharField(
        max_length=30, choices=SourceType.choices, default=SourceType.WEBHOOK)
    endpoint = models.CharField(max_length=500, blank=True, default='')
    event_type = models.CharField(max_length=120, blank=True, default='')
    payload = models.JSONField(default=dict, blank=True)
    headers_meta = models.JSONField(
        default=dict, blank=True,
        help_text='Non-secret diagnostic headers (credentials always redacted)')
    error_message = models.TextField(blank=True, default='')
    response_code = models.IntegerField(null=True, blank=True)
    attempt_count = models.PositiveIntegerField(default=1)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DEAD_LETTER)
    last_failed_at = models.DateTimeField(default=timezone.now)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='resolved_dead_letters')
    resolution_note = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'dead_letter_webhooks'
        ordering = ['-last_failed_at', '-created_at']
        indexes = [
            models.Index(fields=['status', 'last_failed_at']),
            models.Index(fields=['institution', 'status']),
        ]

    def __str__(self):
        return f'DeadLetter {self.id} ({self.institution_id} / {self.status})'


def connector_csv_upload_path(instance, filename):
    return f'sms_csv/{instance.connection_id}/{instance.entity}/{filename}'


class ConnectorCSVFile(models.Model):
    """
    Uploaded roster CSV backing a ``csv``-type SMSConnection.

    Schools without a REST API export flat files from their SIS
    (students, courses, registrations, …) and upload them here; the
    CSVFileAdapter reads the latest file per entity during sync.
    """

    class Entity(models.TextChoices):
        STUDENTS = 'students', 'Students'
        COURSES = 'courses', 'Courses'
        TIMETABLES = 'timetables', 'Timetables'
        REGISTRATIONS = 'registrations', 'Registrations'
        CLASSROOMS = 'classrooms', 'Classrooms'
        SECTION_SLOTS = 'section_slots', 'Section Slots'
        ORG_NODES = 'org_nodes', 'Org Nodes'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(
        SMSConnection, on_delete=models.CASCADE, related_name='csv_files')
    entity = models.CharField(max_length=20, choices=Entity.choices)
    file = models.FileField(upload_to=connector_csv_upload_path, max_length=500)
    original_filename = models.CharField(max_length=255, blank=True, default='')
    headers = models.JSONField(default=list, blank=True)
    row_count = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='uploaded_connector_csvs')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'connector_csv_files'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.entity} CSV for {self.connection_id} ({self.row_count} rows)'
