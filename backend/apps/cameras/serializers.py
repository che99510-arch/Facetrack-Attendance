from rest_framework import serializers
from .models import CameraSource


class CameraSourceSerializer(serializers.ModelSerializer):
    api_key = serializers.SerializerMethodField(
        help_text='Plaintext token, present only immediately after issue/reissue')
    classroom_name = serializers.SerializerMethodField()
    has_api_key = serializers.SerializerMethodField()

    class Meta:
        model = CameraSource
        fields = ['id', 'institution', 'name', 'source_type', 'connection_string',
                  'classroom', 'classroom_name', 'description', 'is_active',
                  'health_status', 'last_heartbeat_at', 'api_key', 'api_key_hint',
                  'has_api_key', 'created_at', 'updated_at']
        read_only_fields = ['id', 'institution', 'health_status', 'last_heartbeat_at',
                            'api_key', 'api_key_hint', 'has_api_key',
                            'created_at', 'updated_at']

    def get_api_key(self, obj):
        # Plaintext keys are surfaced once, via the issue/reissue endpoint
        # response, never in list/detail reads.
        request = self.context.get('request')
        return request and None

    def get_classroom_name(self, obj):
        return obj.classroom.name or obj.classroom.code if obj.classroom_id else ''

    def get_has_api_key(self, obj):
        return bool(obj.api_key_hash)

    def validate_name(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('Name is required.')
        return value

    def validate(self, attrs):
        # Name is unique per institution (model constraint) — field-level 400
        # instead of a 500 IntegrityError.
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
