from rest_framework import serializers
from .models import (Institution, InstitutionSettings, Faculty,
                     Department, AcademicLevel, InstitutionMembership)


class InstitutionRegistrationSerializer(serializers.Serializer):
    """Public registration intake (two-track onboarding) — no auth required."""
    institution_name = serializers.CharField(max_length=200)
    institution_code = serializers.CharField(max_length=32)
    email = serializers.EmailField()
    password = serializers.CharField(min_length=8, write_only=True)
    first_name = serializers.CharField(max_length=100, required=False,
                                       allow_blank=True, default='')
    last_name = serializers.CharField(max_length=100, required=False,
                                      allow_blank=True, default='')
    username = serializers.CharField(max_length=150, required=False,
                                     allow_blank=True, default='')
    institution_type = serializers.CharField(max_length=50, required=False,
                                             allow_blank=True, default='')
    country = serializers.CharField(max_length=100, required=False,
                                    allow_blank=True, default='')
    notes = serializers.CharField(max_length=2000, required=False,
                                  allow_blank=True, default='')
    invite_code = serializers.CharField(max_length=128, required=False,
                                        allow_blank=True, default='')

    def validate_institution_code(self, value):
        code = value.strip().upper()
        if Institution.objects.filter(code=code).exists():
            raise serializers.ValidationError(
                'An institution with this code already exists.')
        return code

    def validate_email(self, value):
        from apps.users.models import User
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                'An account with this email already exists.')
        return value.lower()


class InvitationCreateSerializer(serializers.Serializer):
    """Create a staff invitation (Track B). Role is validated in the view."""
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=[
        'school_admin', 'department_admin', 'lecturer',
        'attendance_officer', 'technical_operator',
    ])
    department = serializers.UUIDField(required=False, allow_null=True)
    expires_hours = serializers.IntegerField(required=False, min_value=1, max_value=720,
                                             default=72)

    def validate_department(self, value):
        if value is None:
            return None
        from .models import Department
        request = self.context.get('request')
        institution_id = getattr(getattr(request, 'user', None), 'institution_id', None)
        qs = Department.objects.filter(pk=value)
        if institution_id:
            qs = qs.filter(institution_id=institution_id)
        dept = qs.first()
        if dept is None:
            raise serializers.ValidationError('Department not found in this institution.')
        return dept

    def validate_email(self, value):
        return value.strip().lower()


class InstitutionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Institution
        fields = ['id', 'name', 'code', 'external_id', 'status',
                  'contact_email', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class InstitutionSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = InstitutionSettings
        fields = ['frame_sampling_interval_seconds', 'browser_demo_camera_enabled',
                  'media_retention_days',
                  'reenrollment_period_days']


class _TenantScopedReferenceSerializer(serializers.ModelSerializer):
    """Reference-data serializers: the institution is always derived from the
    request, never trusted from the payload. ``institution`` stays required
    for platform super admins acting without an institution context (they
    must pass it explicitly), but is filled from the view's resolved
    institution for every institution user."""

    def to_internal_value(self, data):
        institution = self.context.get('institution')
        if institution is not None and 'institution' not in data:
            data = {**data, 'institution': str(institution.pk)}
        return super().to_internal_value(data)


class FacultySerializer(_TenantScopedReferenceSerializer):
    class Meta:
        model = Faculty
        fields = ['id', 'institution', 'name', 'code', 'external_id']
        read_only_fields = ['id']


class DepartmentSerializer(_TenantScopedReferenceSerializer):
    faculty_name = serializers.CharField(source='faculty.name', read_only=True)

    class Meta:
        model = Department
        fields = ['id', 'institution', 'faculty', 'faculty_name', 'name',
                  'code', 'external_id']
        read_only_fields = ['id']


class AcademicLevelSerializer(_TenantScopedReferenceSerializer):
    class Meta:
        model = AcademicLevel
        fields = ['id', 'institution', 'name', 'order', 'external_id']
        read_only_fields = ['id']


class InstitutionMembershipSerializer(serializers.ModelSerializer):
    institution_name = serializers.CharField(source='institution.name', read_only=True)
    user_email = serializers.CharField(source='user.email', read_only=True)

    class Meta:
        model = InstitutionMembership
        fields = ['id', 'user', 'user_email', 'institution', 'institution_name',
                  'role', 'department', 'is_default', 'created_at']
        read_only_fields = ['id', 'created_at']
