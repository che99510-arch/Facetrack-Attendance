from rest_framework import serializers
from django.utils import timezone
from .models import CameraSource
from .services import CameraHealthService


class CameraSourceSerializer(serializers.ModelSerializer):
    api_key = serializers.SerializerMethodField(
        help_text='Plaintext token, present only immediately after issue/reissue')
    classroom_name = serializers.SerializerMethodField()
    classroom_code = serializers.SerializerMethodField()
    classroom_camera_count = serializers.SerializerMethodField()
    has_api_key = serializers.SerializerMethodField()
    derived_health_state = serializers.SerializerMethodField()
    health_label = serializers.SerializerMethodField()
    health_reason = serializers.SerializerMethodField()
    heartbeat_age_seconds = serializers.SerializerMethodField()
    frame_age_seconds = serializers.SerializerMethodField()
    ttl_config = serializers.SerializerMethodField()
    grace_key_active = serializers.SerializerMethodField()
    active_session_id = serializers.SerializerMethodField()
    active_session_course = serializers.SerializerMethodField()

    class Meta:
        model = CameraSource
        fields = [
            'id', 'institution', 'name', 'source_type', 'connection_string',
            'classroom', 'classroom_name', 'classroom_code', 'classroom_camera_count',
            'dedup_priority', 'dedup_notes', 'description', 'is_active',
            'health_status', 'derived_health_state', 'health_label', 'health_reason',
            'last_heartbeat_at', 'last_frame_at', 'heartbeat_age_seconds',
            'frame_age_seconds', 'ttl_config',
            'api_key', 'api_key_hint', 'has_api_key', 'api_key_issued_at',
            'key_rotated_at', 'key_generation', 'grace_key_active',
            'previous_api_key_hint', 'previous_api_key_expires_at', 'grace_period_seconds',
            'active_session_id', 'active_session_course',
            'frames_submitted_count', 'frames_error_count', 'consecutive_errors',
            'last_error_message', 'last_error_at',
            'frames_per_minute', 'agent_version',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'institution', 'health_status', 'derived_health_state',
            'health_label', 'health_reason', 'last_heartbeat_at', 'last_frame_at',
            'heartbeat_age_seconds', 'frame_age_seconds', 'ttl_config',
            'api_key', 'api_key_hint', 'has_api_key', 'api_key_issued_at',
            'key_rotated_at', 'key_generation', 'grace_key_active',
            'previous_api_key_hint', 'previous_api_key_expires_at', 'grace_period_seconds',
            'active_session_id', 'active_session_course', 'classroom_camera_count',
            'frames_submitted_count', 'frames_error_count', 'consecutive_errors',
            'last_error_message', 'last_error_at', 'created_at', 'updated_at',
            'frames_per_minute', 'agent_version',
        ]

    def _health(self, obj):
        cache = getattr(obj, '_cached_health', None)
        if cache is None:
            cache = obj.derive_health_state()
            obj._cached_health = cache
        return cache

    def get_api_key(self, obj):
        # Plaintext keys are surfaced once, via the issue/reissue endpoint
        # response, never in list/detail reads.
        request = self.context.get('request')
        return request and None

    def get_classroom_name(self, obj):
        return (obj.classroom.name or obj.classroom.code) if obj.classroom_id and obj.classroom else ''

    def get_classroom_code(self, obj):
        return obj.classroom.code if obj.classroom_id and obj.classroom else ''

    def get_classroom_camera_count(self, obj):
        if not obj.classroom_id:
            return 0
        return CameraSource.objects.filter(
            institution_id=obj.institution_id,
            classroom_id=obj.classroom_id,
        ).count()

    def get_has_api_key(self, obj):
        return bool(obj.api_key_hash)

    def get_derived_health_state(self, obj):
        return self._health(obj)['state']

    def get_health_label(self, obj):
        return self._health(obj)['label']

    def get_health_reason(self, obj):
        return self._health(obj)['reason']

    def get_heartbeat_age_seconds(self, obj):
        return self._health(obj)['heartbeat_age_seconds']

    def get_frame_age_seconds(self, obj):
        return self._health(obj)['frame_age_seconds']

    def get_ttl_config(self, obj):
        return self._health(obj)['ttl_config']

    def get_grace_key_active(self, obj):
        return obj.has_active_grace_key()

    def get_active_session_id(self, obj):
        sess = CameraHealthService.active_session_for_camera(obj)
        return str(sess.id) if sess else None

    def get_active_session_course(self, obj):
        sess = CameraHealthService.active_session_for_camera(obj)
        return sess.course.course_code if sess and sess.course_id else ''

    def validate_name(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('Name is required.')
        return value

    def validate_dedup_priority(self, value):
        if value is None:
            return 1
        if int(value) < 1 or int(value) > 100:
            raise serializers.ValidationError('Dedup priority must be between 1 and 100.')
        return int(value)

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        name = attrs.get('name', getattr(self.instance, 'name', None))
        institution_id = None
        if self.instance is not None:
            institution_id = self.instance.institution_id
        elif user is not None and getattr(user, 'institution_id', None):
            institution_id = user.institution_id
        if name and institution_id:
            qs = CameraSource.objects.filter(
                institution_id=institution_id, name=name)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {'name': 'A camera with this name already exists.'})

        # A classroom, if supplied, must belong to the same institution.
        classroom = attrs.get('classroom')
        if classroom is not None and institution_id is not None \
                and str(classroom.institution_id) != str(institution_id):
            raise serializers.ValidationError(
                {'classroom': 'Classroom must belong to the same institution.'})
        return attrs
