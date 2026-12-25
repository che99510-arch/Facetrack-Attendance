"""
FaceTrack User Model with RBAC + multi-institution membership
"""
import uuid
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


class UserManager(BaseUserManager):
    def create_user(self, email, username, password=None, **extra_fields):
        if not email:
            raise ValueError('Email is required')
        email = self.normalize_email(email)
        user = self.model(email=email, username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, username, password=None, **extra_fields):
        extra_fields.setdefault('role', 'super_admin')
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(email, username, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    Roles (spec §14):
    - super_admin:          Platform Super Admin (cross-institution, platform level)
    - school_admin:         School Admin (institution configuration)
    - department_admin:     Department Admin (departmental scope)
    - lecturer:             Lecturer
    - attendance_officer:   Attendance Officer
    - technical_operator:   Technical Operator (cameras/integrations)
    - student:              API-consumer role linked to a Student profile
    """
    class Role(models.TextChoices):
        SUPER_ADMIN = 'super_admin', 'Platform Super Admin'
        SCHOOL_ADMIN = 'school_admin', 'School Admin'
        DEPARTMENT_ADMIN = 'department_admin', 'Department Admin'
        LECTURER = 'lecturer', 'Lecturer'
        ATTENDANCE_OFFICER = 'attendance_officer', 'Attendance Officer'
        TECHNICAL_OPERATOR = 'technical_operator', 'Technical Operator'
        STUDENT = 'student', 'Student'

    # Roles that operate inside a single institution
    INSTITUTION_ROLES = (
        Role.SCHOOL_ADMIN, Role.DEPARTMENT_ADMIN, Role.LECTURER,
        Role.ATTENDANCE_OFFICER, Role.TECHNICAL_OPERATOR, Role.STUDENT,
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    username = models.CharField(max_length=150, unique=True)
    first_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)
    role = models.CharField(max_length=30, choices=Role.choices, default=Role.STUDENT)
    # Default institution for institution-scoped roles. Null for platform
    # super admins (cross-institution access) and pre-tenancy accounts.
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='users', db_index=True,
    )
    is_active = models.BooleanField(default=True)
    is_verified = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    # ── Stage 3: TOTP multi-factor authentication ─────────────────────────
    mfa_enabled = models.BooleanField(default=False)
    # Monotonic counter incremented on password change/reset so all previously
    # issued JWT access and refresh tokens are invalidated immediately.
    token_version = models.PositiveIntegerField(default=1)
    # Fernet-encrypted base32 TOTP secret (never stored in plaintext)
    mfa_secret = models.TextField(blank=True, default='')
    # SHA-256 hashes of one-time recovery codes (JSON list)
    mfa_recovery_codes = models.JSONField(default=list, blank=True)
    last_mfa_at = models.DateTimeField(null=True, blank=True)
    # ── Stage 4: granular permission flags ────────────────────────────────
    # None → derive from role (see effective_can_* properties).
    can_start_sessions = models.BooleanField(null=True, blank=True, default=None)
    can_verify_attendance = models.BooleanField(null=True, blank=True, default=None)
    can_override_attendance = models.BooleanField(null=True, blank=True, default=None)
    can_view_reports = models.BooleanField(null=True, blank=True, default=None)
    can_manage_devices = models.BooleanField(null=True, blank=True, default=None)
    can_manage_integrations = models.BooleanField(null=True, blank=True, default=None)
    can_manage_compliance = models.BooleanField(null=True, blank=True, default=None)
    can_manage_staff = models.BooleanField(null=True, blank=True, default=None)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']

    class Meta:
        db_table = 'users'
        indexes = [
            models.Index(fields=['role']),
            models.Index(fields=['email']),
            models.Index(fields=['institution', 'role']),
        ]

    def __str__(self):
        return f'{self.email} ({self.role})'

    @property
    def full_name(self):
        return f'{self.first_name} {self.last_name}'.strip()

    @property
    def is_super_admin(self):
        return self.role == self.Role.SUPER_ADMIN

    @property
    def is_lecturer(self):
        return self.role == self.Role.LECTURER

    @property
    def is_student_user(self):
        return self.role == self.Role.STUDENT

    @property
    def is_institution_user(self):
        """Institution-scoped roles must have a default institution."""
        return self.role in self.INSTITUTION_ROLES

    def role_in(self, institution):
        """Resolve this user's effective role inside an institution from
        memberships (server-side authority), falling back to the default
        institution's role."""
        from apps.institutions.models import InstitutionMembership
        try:
            membership = InstitutionMembership.objects.get(
                user=self, institution=institution)
            return membership.role
        except InstitutionMembership.DoesNotExist:
            if self.institution_id == institution.id:
                return self.role
            return None

    # ── Stage 4: granular permission flags ─────────────────────────────────
    # Stored per user; default None means "derive from role". The resolver
    # below supplies sensible defaults so existing users keep working without
    # a data migration.
    #
    # Role → flag defaults:
    #   super_admin        all flags
    #   school_admin       all flags
    #   department_admin   sessions/verify/override/reports (department-scoped)
    #   lecturer           start sessions, verify attendance, view reports
    #   attendance_officer start sessions, verify attendance, override,
    #                      view reports
    #   technical_operator devices, integrations, compliance
    #   student            none
    def _default_can_start_sessions(self):
        return self.role in ('lecturer', 'attendance_officer',
                             'school_admin', 'department_admin', 'super_admin')

    def _default_can_verify_attendance(self):
        return self.role in ('lecturer', 'attendance_officer',
                             'school_admin', 'department_admin', 'super_admin')

    def _default_can_override_attendance(self):
        return self.role in ('school_admin', 'department_admin',
                             'attendance_officer', 'super_admin')

    def _default_can_view_reports(self):
        return self.role in ('lecturer', 'attendance_officer',
                             'school_admin', 'department_admin', 'super_admin')

    def _default_can_manage_devices(self):
        return self.role in ('school_admin', 'super_admin', 'technical_operator')

    def _default_can_manage_integrations(self):
        return self.role in ('school_admin', 'super_admin', 'technical_operator')

    def _default_can_manage_compliance(self):
        return self.role in ('school_admin', 'department_admin', 'super_admin',
                             'technical_operator')

    def _default_can_manage_staff(self):
        return self.role in ('school_admin', 'department_admin', 'super_admin')

    @property
    def effective_can_start_sessions(self):
        return (self.can_start_sessions if self.can_start_sessions is not None
                else self._default_can_start_sessions())

    @property
    def effective_can_verify_attendance(self):
        return (self.can_verify_attendance if self.can_verify_attendance is not None
                else self._default_can_verify_attendance())

    @property
    def effective_can_override_attendance(self):
        return (self.can_override_attendance if self.can_override_attendance is not None
                else self._default_can_override_attendance())

    @property
    def effective_can_view_reports(self):
        return (self.can_view_reports if self.can_view_reports is not None
                else self._default_can_view_reports())

    @property
    def effective_can_manage_devices(self):
        return (self.can_manage_devices if self.can_manage_devices is not None
                else self._default_can_manage_devices())

    @property
    def effective_can_manage_integrations(self):
        return (self.can_manage_integrations if self.can_manage_integrations is not None
                else self._default_can_manage_integrations())

    @property
    def effective_can_manage_compliance(self):
        return (self.can_manage_compliance if self.can_manage_compliance is not None
                else self._default_can_manage_compliance())

    @property
    def effective_can_manage_staff(self):
        return (self.can_manage_staff if self.can_manage_staff is not None
                else self._default_can_manage_staff())

    def permission_map(self):
        """The full flag map for this user (used by the API / frontend)."""
        return {
            'can_start_sessions': self.effective_can_start_sessions,
            'can_verify_attendance': self.effective_can_verify_attendance,
            'can_override_attendance': self.effective_can_override_attendance,
            'can_view_reports': self.effective_can_view_reports,
            'can_manage_devices': self.effective_can_manage_devices,
            'can_manage_integrations': self.effective_can_manage_integrations,
            'can_manage_compliance': self.effective_can_manage_compliance,
            'can_manage_staff': self.effective_can_manage_staff,
        }

    def has_flag(self, flag):
        """True when this user's effective value for ``flag`` is set.

        ``flag`` is one of the ``can_*`` names, e.g. ``'can_override_attendance'``.
        """
        return bool(self.permission_map().get(flag, False))
