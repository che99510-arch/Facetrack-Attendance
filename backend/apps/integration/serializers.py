"""
Integration serializers (Stage 6).

Covers SMS connector CRUD, adapter selection, field-mapping configuration,
health/diagnostics, sync runs and per-record synchronization logs.
"""
from rest_framework import serializers
from .adapter import REST_AUTH_SCHEMES, REST_ENDPOINT_KEYS
from .models import SMSConnection, SynchronizationLog, SyncRun


# Adapter types that talk to something over the network — a base URL is
# required for these (simulated falls back to SIMULATED_SMS_URL).
_URL_ADAPTERS = ('rest', 'simulated')


def _validate_mapping(mapping):
    """Field mapping must be a flat dict of source→target field names.

    Example: {"student_id": "matric_no", "first_name": "given_name"}.
    Keys/values are trimmed, empty pairs dropped, values must be strings.
    """
    if mapping in (None, ''):
        return {}
    if not isinstance(mapping, dict):
        raise serializers.ValidationError(
            'field_mapping must be an object of source → target field names.')
    cleaned = {}
    for src, dst in mapping.items():
        if not isinstance(src, str) or not isinstance(dst, str):
            raise serializers.ValidationError(
                'field_mapping keys and values must be strings.')
        src, dst = src.strip(), dst.strip()
        if not src:
            raise serializers.ValidationError(
                'field_mapping contains an empty source field name.')
        if len(src) > 60 or len(dst) > 60:
            raise serializers.ValidationError(
                'field_mapping names must be 60 characters or fewer.')
        if dst:
            cleaned[src] = dst
    return cleaned


class SMSConnectionSerializer(serializers.ModelSerializer):
    api_key_hint = serializers.SerializerMethodField()
    has_api_key = serializers.SerializerMethodField()
    has_webhook_secret = serializers.SerializerMethodField()
    api_key_rotated_at = serializers.DateTimeField(read_only=True)
    webhook_secret_rotated_at = serializers.DateTimeField(read_only=True)
    field_mapping = serializers.JSONField(required=False, default=dict)

    class Meta:
        model = SMSConnection
        fields = ['id', 'institution', 'name', 'adapter_type', 'base_url',
                  'timeout_seconds', 'connection_status', 'last_checked_at',
                  'is_active', 'api_key_hint', 'has_api_key',
                  'has_webhook_secret', 'api_key_rotated_at',
                  'webhook_secret_rotated_at', 'field_mapping',
                  'max_enrollment_drop_pct', 'auth_scheme',
                  'api_key_header_name', 'auth_username',
                  'endpoint_overrides', 'verify_tls',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'institution', 'connection_status',
                            'last_checked_at', 'api_key_hint', 'has_api_key',
                            'has_webhook_secret', 'api_key_rotated_at',
                            'webhook_secret_rotated_at', 'created_at',
                            'updated_at']

    def get_api_key_hint(self, obj):
        key = obj.get_api_key()
        return f'…{key[-4:]}' if key else ''

    def get_has_api_key(self, obj):
        return bool(obj._api_key_encrypted)

    def get_has_webhook_secret(self, obj):
        return bool(obj._webhook_secret_encrypted)

    def validate_name(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('Name is required.')
        return value

    def validate_timeout_seconds(self, value):
        if value is None:
            return 30
        if value < 5 or value > 300:
            raise serializers.ValidationError(
                'Timeout must be between 5 and 300 seconds.')
        return value

    def validate_field_mapping(self, value):
        from .canonical import validate_mapping_config
        try:
            return validate_mapping_config(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_max_enrollment_drop_pct(self, value):
        if value is None:
            return 25.0
        if value < 0.0 or value > 100.0:
            raise serializers.ValidationError(
                'max_enrollment_drop_pct must be between 0 and 100.')
        return float(value)

    def validate_auth_scheme(self, value):
        scheme = (value or 'bearer').strip().lower()
        if scheme not in REST_AUTH_SCHEMES:
            raise serializers.ValidationError(
                f'auth_scheme must be one of {list(REST_AUTH_SCHEMES)}.')
        return scheme

    def validate_api_key_header_name(self, value):
        name = (value or 'X-API-Key').strip() or 'X-API-Key'
        if len(name) > 60:
            raise serializers.ValidationError(
                'api_key_header_name must be 60 characters or fewer.')
        if not all(ch.isalnum() or ch in ('-', '_') for ch in name):
            raise serializers.ValidationError(
                'api_key_header_name may only contain letters, digits, '
                '"-" and "_".')
        return name

    def validate_auth_username(self, value):
        return (value or '').strip()

    def validate_endpoint_overrides(self, value):
        if value in (None, ''):
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                'endpoint_overrides must be an object of '
                '{endpoint_key: path}.')
        cleaned = {}
        for key, path in value.items():
            if key not in REST_ENDPOINT_KEYS:
                raise serializers.ValidationError(
                    f'Unknown endpoint key "{key}". Valid keys: '
                    f'{list(REST_ENDPOINT_KEYS)}.')
            if not isinstance(path, str) or not path.strip().startswith('/'):
                raise serializers.ValidationError(
                    f'Endpoint "{key}" must be a path starting with "/".')
            cleaned[key] = path.strip()
        return cleaned

    def validate(self, attrs):
        adapter_type = attrs.get(
            'adapter_type', getattr(self.instance, 'adapter_type', None))
        base_url = attrs.get(
            'base_url', getattr(self.instance, 'base_url', '') or '')
        if adapter_type in _URL_ADAPTERS and not (base_url or '').strip():
            raise serializers.ValidationError(
                {'base_url': 'A base URL is required for this adapter type.'})
        if base_url and not base_url.startswith(('http://', 'https://')):
            raise serializers.ValidationError(
                {'base_url': 'Base URL must start with http:// or https://.'})

        # HTTP Basic auth needs a username alongside the stored API key.
        auth_scheme = attrs.get(
            'auth_scheme', getattr(self.instance, 'auth_scheme', 'bearer'))
        auth_username = attrs.get(
            'auth_username', getattr(self.instance, 'auth_username', ''))
        if (adapter_type == 'rest' and (auth_scheme or '') == 'basic'
                and not (auth_username or '').strip()):
            raise serializers.ValidationError(
                {'auth_username': 'A username is required when auth_scheme '
                                  'is "basic".'})

        # Name is unique per institution (model constraint) — check here so
        # the client gets a field-level 400 instead of a 500 IntegrityError.
        from facetrack.tenancy import resolve_institution
        institution = None
        if self.instance is not None:
            institution = self.instance.institution
        else:
            request = self.context.get('request')
            if request is not None:
                institution = resolve_institution(request)
        if institution is not None and attrs.get('name') is not None:
            qs = SMSConnection.objects.filter(
                institution=institution, name=attrs['name'])
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {'name': 'A connection with this name already exists.'})
        return attrs


class SyncRunSerializer(serializers.ModelSerializer):
    connection_name = serializers.CharField(
        source='connection.name', read_only=True, default='')

    class Meta:
        model = SyncRun
        fields = ['id', 'connection', 'connection_name', 'run_type', 'status',
                  'dry_run', 'records_fetched', 'records_created', 'records_updated',
                  'records_failed', 'error_detail', 'hold_reason', 'diff_summary',
                  'started_at', 'completed_at']
        read_only_fields = ['id', 'started_at', 'completed_at']


class SyncLogSerializer(serializers.ModelSerializer):
    student_id = serializers.CharField(
        source='attendance_record.student.student_id', read_only=True)
    course_code = serializers.CharField(
        source='attendance_record.course.course_code', read_only=True)

    class Meta:
        model = SynchronizationLog
        fields = ['id', 'student_id', 'course_code', 'sync_status',
                  'attempt_count', 'last_attempt_at', 'response_code',
                  'error_message', 'idempotency_key', 'created_at', 'updated_at']


class ConnectorCSVFileSerializer(serializers.Serializer):
    """Read-only representation of an uploaded connector CSV file."""

    id = serializers.UUIDField(read_only=True)
    entity = serializers.CharField(read_only=True)
    original_filename = serializers.CharField(read_only=True)
    headers = serializers.ListField(child=serializers.CharField(),
                                    read_only=True)
    row_count = serializers.IntegerField(read_only=True)
    uploaded_by_email = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)

    def get_uploaded_by_email(self, obj):
        user = getattr(obj, 'uploaded_by', None)
        return getattr(user, 'email', '') or ''
