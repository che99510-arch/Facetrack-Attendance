"""
User serializers
"""
from rest_framework import serializers
from .models import User


#: Roles a school admin may assign when creating a staff account. Platform
#: super_admin can never be assigned through this API (only via Django admin /
#: provisioning), and a school admin cannot mint another super_admin.
STAFF_CREATABLE_ROLES = (
    'school_admin', 'department_admin', 'lecturer',
    'attendance_officer', 'technical_operator',
)
ALL_ROLES = ('super_admin',) + STAFF_CREATABLE_ROLES + ('student',)


MFA_REQUIRED_ROLES = ('super_admin', 'school_admin')


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.ReadOnlyField()
    permissions = serializers.SerializerMethodField()
    institution_status = serializers.SerializerMethodField()
    institution_name = serializers.SerializerMethodField()
    department_id = serializers.SerializerMethodField()
    department_name = serializers.SerializerMethodField()
    mfa_required = serializers.SerializerMethodField()
    mfa_setup_required = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'email', 'username', 'first_name', 'last_name',
                  'full_name', 'role', 'institution', 'institution_status',
                  'institution_name', 'department_id', 'department_name',
                  'is_active', 'is_verified',
                  'mfa_enabled', 'mfa_required', 'mfa_setup_required',
                  'permissions', 'created_at']
        read_only_fields = [
            'id', 'created_at', 'institution_status', 'institution_name',
            'department_id', 'department_name',
            'mfa_required', 'mfa_setup_required',
        ]

    def get_permissions(self, obj):
        return obj.permission_map()

    def _membership_department(self, obj):
        if getattr(obj, 'role', None) != 'department_admin':
            return None
        if not getattr(obj, 'institution_id', None):
            return None
        from apps.institutions.models import InstitutionMembership
        membership = InstitutionMembership.objects.filter(
            user=obj, institution_id=obj.institution_id).select_related(
            'department').first()
        return membership.department if membership else None

    def get_department_id(self, obj):
        dept = self._membership_department(obj)
        return str(dept.id) if dept else None

    def get_department_name(self, obj):
        dept = self._membership_department(obj)
        return dept.name if dept else None

    def get_institution_status(self, obj):
        return obj.institution.status if obj.institution_id else None

    def get_institution_name(self, obj):
        return obj.institution.name if obj.institution_id else None

    def get_mfa_required(self, obj):
        return obj.role in MFA_REQUIRED_ROLES

    def get_mfa_setup_required(self, obj):
        return obj.role in MFA_REQUIRED_ROLES and not obj.mfa_enabled


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    confirm_password = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ['email', 'username', 'first_name', 'last_name',
                  'role', 'password', 'confirm_password']

    def validate(self, attrs):
        if attrs['password'] != attrs.pop('confirm_password'):
            raise serializers.ValidationError({'confirm_password': 'Passwords do not match.'})
        return attrs

    def validate_role(self, value):
        """
        Prevent privilege escalation (Stage 3): a school admin may only create
        staff roles inside their own institution — never a platform
        ``super_admin`` and never a role they do not control.
        """
        request = self.context.get('request')
        actor = getattr(request, 'user', None)
        if actor is None or actor.role != 'super_admin':
            if value == 'super_admin':
                raise serializers.ValidationError(
                    'Platform Super Admin accounts cannot be created here.')
            if value not in STAFF_CREATABLE_ROLES:
                raise serializers.ValidationError(
                    'That role cannot be assigned through this endpoint.')
        return value

    def create(self, validated_data):
        request = self.context.get('request')
        actor = getattr(request, 'user', None)
        # Always bind new accounts to the actor's institution (never trust a
        # client-supplied institution).
        institution_id = getattr(actor, 'institution_id', None)
        if institution_id:
            validated_data['institution_id'] = institution_id
        return User.objects.create_user(**validated_data)


class UserUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'is_active', 'can_start_sessions',
                  'can_verify_attendance', 'can_override_attendance',
                  'can_view_reports', 'can_manage_devices',
                  'can_manage_integrations', 'can_manage_compliance',
                  'can_manage_staff']


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True, min_length=8)
    confirm_password = serializers.CharField(required=True)

    def validate(self, attrs):
        if attrs['new_password'] != attrs['confirm_password']:
            raise serializers.ValidationError({'confirm_password': 'Passwords do not match.'})
        if attrs['new_password'] == attrs['old_password']:
            raise serializers.ValidationError({'new_password': 'The new password must differ from the current one.'})
        return attrs
