"""
Student serializers — institution-scoped.
"""
from rest_framework import serializers
from .models import Student, StudentPhoto
from apps.institutions.models import Department, AcademicLevel


class StudentPhotoSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentPhoto
        fields = ['id', 'photo', 'photo_source', 'is_primary', 'quality_score', 'created_at']
        read_only_fields = ['id', 'created_at']


class StudentSerializer(serializers.ModelSerializer):
    photos = StudentPhotoSerializer(many=True, read_only=True)
    full_name = serializers.ReadOnlyField()
    department_name = serializers.CharField(source='department.name', read_only=True,
                                             default=None)
    level_name = serializers.CharField(source='level.name', read_only=True, default=None)

    class Meta:
        model = Student
        fields = [
            'id', 'institution', 'student_id', 'first_name', 'last_name', 'full_name',
            'email', 'phone', 'department', 'department_name', 'level', 'level_name',
            'external_id', 'embedding_trained', 'embedding_updated_at',
            'is_active', 'photos', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'embedding_trained', 'embedding_updated_at',
                            'created_at', 'updated_at', 'institution']

    def validate(self, attrs):
        # Department/level must belong to the same institution as the student.
        institution = (attrs.get('institution')
                       or getattr(self.instance, 'institution', None)
                       or self.context.get('institution'))
        if not institution:
            raise serializers.ValidationError('An institution context is required.')
        attrs['institution'] = institution
        for field, model in (('department', Department), ('level', AcademicLevel)):
            value = attrs.get(field)
            if value is None and self.instance:
                value = getattr(self.instance, field, None)
            if value and value.institution_id != institution.id:
                raise serializers.ValidationError(
                    f'{field} must belong to the student\'s institution.')
        return attrs


class StudentListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views."""
    full_name = serializers.ReadOnlyField()
    department_name = serializers.CharField(source='department.name',
                                             read_only=True, default=None)
    level_name = serializers.CharField(source='level.name', read_only=True,
                                        default=None)

    class Meta:
        model = Student
        fields = ['id', 'student_id', 'full_name', 'email', 'department',
                  'department_name', 'level', 'level_name',
                  'embedding_trained', 'is_active']


class StudentPhotoUploadSerializer(serializers.Serializer):
    photos = serializers.ListField(
        child=serializers.ImageField(),
        max_length=10,
        help_text='Upload up to 10 photos'
    )
    photo_source = serializers.ChoiceField(
        choices=StudentPhoto.PhotoSource.choices,
        default=StudentPhoto.PhotoSource.MANUAL_UPLOAD
    )
