from rest_framework import serializers
from .models import SystemAuditLog, AttendanceOverride, SessionReceipt


class AuditLogSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source='user.email', read_only=True, default=None)
    user_role = serializers.CharField(source='user.role', read_only=True, default=None)

    class Meta:
        model = SystemAuditLog
        fields = [
            'id', 'user', 'user_email', 'user_role', 'action', 'resource_type',
            'resource_id', 'ip_address', 'extra_data', 'created_at',
        ]


class AttendanceOverrideSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source='user.email', read_only=True, default='')
    student_name = serializers.CharField(source='student.full_name', read_only=True, default='')
    student_code = serializers.CharField(source='student.student_id', read_only=True, default='')

    class Meta:
        model = AttendanceOverride
        fields = [
            'id', 'user', 'user_email', 'student', 'student_name', 'student_code',
            'session', 'previous_status', 'updated_status', 'reason', 'created_at',
        ]
        read_only_fields = fields


class SessionReceiptSerializer(serializers.ModelSerializer):
    supersedes_receipt_id = serializers.SerializerMethodField()
    supersedes_receipt_number = serializers.CharField(
        source='supersedes_receipt.receipt_number', read_only=True, default=None)
    superseded_by_ids = serializers.SerializerMethodField()
    issued_by_email = serializers.CharField(source='issued_by.email', read_only=True, default=None)
    session_code = serializers.SerializerMethodField()
    course_code = serializers.SerializerMethodField()
    course_title = serializers.SerializerMethodField()
    session_date = serializers.DateField(source='session.session_date', read_only=True)
    status_counts = serializers.SerializerMethodField()
    record_count = serializers.SerializerMethodField()

    class Meta:
        model = SessionReceipt
        fields = [
            'id', 'institution', 'session', 'session_code', 'session_date',
            'course_code', 'course_title',
            'receipt_number', 'receipt_type', 'version',
            'supersedes_receipt', 'supersedes_receipt_id', 'supersedes_receipt_number',
            'superseded_by_ids',
            'canonical_hash', 'signature', 'signature_algorithm',
            'signing_key_id', 'public_key_pem',
            'is_current', 'issued_by', 'issued_by_email', 'reason', 'created_at',
            'status_counts', 'record_count',
        ]
        read_only_fields = fields

    def get_supersedes_receipt_id(self, obj):
        return str(obj.supersedes_receipt_id) if obj.supersedes_receipt_id else None

    def get_superseded_by_ids(self, obj):
        rel = getattr(obj, 'superseded_by', None)
        if rel is None:
            return []
        return [str(r.id) for r in rel.all()]

    def get_session_code(self, obj):
        if obj.session_id and getattr(obj.session, 'session_code', None):
            return obj.session.session_code
        return str(obj.session_id)[:8] if obj.session_id else ''

    def get_course_code(self, obj):
        if obj.session_id and getattr(obj.session, 'course_id', None) and obj.session.course:
            return obj.session.course.course_code
        return ''

    def get_course_title(self, obj):
        if obj.session_id and getattr(obj.session, 'course_id', None) and obj.session.course:
            return obj.session.course.course_title
        return ''

    def get_status_counts(self, obj):
        payload = obj.canonical_payload or {}
        return payload.get('status_counts') or {}

    def get_record_count(self, obj):
        payload = obj.canonical_payload or {}
        records = payload.get('records')
        return len(records) if isinstance(records, list) else 0
