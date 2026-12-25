"""
FaceTrack RBAC Permission Classes (spec §14)

Roles:
- super_admin:        platform-level, cross-institution
- school_admin:       institution configuration
- department_admin:   departmental scope
- lecturer:           sessions, verification, corrections
- attendance_officer: monitoring and verification support
- technical_operator: cameras and integration monitoring
- student:            API consumer via school portal

Institution scoping itself is enforced via facetrack.tenancy and queryset
filtering; these classes gate the role required to reach the endpoint.
"""
from rest_framework.permissions import BasePermission

# Roles that administer an institution (any of these may reach admin areas)
ADMIN_ROLES = ('super_admin', 'school_admin', 'department_admin')
# Roles that may monitor/verify attendance
MONITOR_ROLES = ADMIN_ROLES + ('lecturer', 'attendance_officer')
# Roles that operate technical infrastructure
TECH_ROLES = ('super_admin', 'school_admin', 'technical_operator')


class IsAuthenticatedUser(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)


class IsPlatformAdmin(BasePermission):
    """Platform Super Admin only (cross-institution)."""
    message = 'Platform Super Admin access required.'

    def has_permission(self, request, view):
        return (
            request.user and request.user.is_authenticated
            and request.user.role == 'super_admin'
        )


class HasInstitutionRole(BasePermission):
    """
    Allows access if the user holds any of the given roles inside their
    institution. Usage: HasInstitutionRole.with_roles('lecturer', ...)
    Platform super admins always pass.
    """
    message = 'Insufficient role for this action.'

    def __init__(self, *roles):
        # DRF instantiates permission classes without arguments. In that case,
        # preserve the subclass' class-level roles (for example IsLecturer).
        # Explicit arguments are used by HasInstitutionRole.with_roles().
        if roles:
            self.roles = roles

    @classmethod
    def with_roles(cls, *roles):
        return type(f'HasInstitutionRole[{"|".join(roles)}]', (cls,), {'roles': roles})()

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.role == 'super_admin':
            return True
        return request.user.role in self.roles


class IsSchoolAdmin(HasInstitutionRole):
    roles = ADMIN_ROLES


class IsLecturer(HasInstitutionRole):
    roles = ('lecturer', 'super_admin', 'school_admin', 'attendance_officer')


class IsMonitor(HasInstitutionRole):
    roles = MONITOR_ROLES


class IsTechnicalOperator(HasInstitutionRole):
    roles = TECH_ROLES


class IsStudent(BasePermission):
    message = 'Student access required.'

    def has_permission(self, request, view):
        return (
            request.user and request.user.is_authenticated
            and request.user.role == 'student'
        )


class IsAdminOrReadOnly(BasePermission):
    """Institution admin for write, any authenticated for read."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return True
        return request.user.role in ADMIN_ROLES


class IsAdminOrLecturer(HasInstitutionRole):
    roles = ADMIN_ROLES + ('lecturer', 'attendance_officer')


# ── Compatibility aliases (used by views pending their milestone migration) ──
# IsSuperAdmin now means "platform or institution admin" so school admins can
# manage institutional resources. Views are re-scoped per-app in later
# milestones; these aliases keep the interim behavior coherent.


class IsSuperAdmin(HasInstitutionRole):
    """Platform Super Admin or School Admin (institution-level administration)."""
    roles = ('super_admin', 'school_admin')


# ── Stage 4: permission-flag based gates ────────────────────────────────────
#
# The role classes above answer "which role is this?"; these answer "is this
# user allowed to do this specific thing?", honouring the per-user flag
# overrides on User (None → derived from role, see User.effective_can_*).
#
# A platform super_admin always passes (cross-institution operator).
#
# Usage:
#     class MyView(APIView):
#         permission_classes = [HasPermission.require('can_override_attendance')]


class HasPermission(BasePermission):
    """Allow only users whose effective permission flag is set.

    ``flag`` is the name of one of the ``User.effective_can_*`` properties,
    e.g. ``'can_manage_devices'``.
    """
    flag = None

    def __init__(self, flag=None):
        if flag:
            self.flag = flag

    def __call__(self):
        """Make bound instances usable in ``permission_classes`` lists.

        DRF instantiates every entry with ``permission()``. A bound instance
        (from ``HasPermission.require(flag)``) returns itself so the same
        configured permission object is reused across requests.
        """
        return self

    @classmethod
    def require(cls, flag):
        """Return a permission *instance* bound to ``flag``."""
        return cls(flag)

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return False
        if user.role == 'super_admin':
            return True
        if not self.flag:
            return False
        try:
            return bool(getattr(user, f'effective_{self.flag}'))
        except AttributeError:
            return False

    # DRF reads ``permission.message`` as a plain attribute for the 403 detail —
    # it must be a string, NOT a method (a method leaks its repr into the API).
    message = 'You do not have permission for this action.'


class CanGradeAttendance(HasPermission):
    """
    Phase 4 strict grading gate: enforces the required attendance capability
    flag AND unconditionally excludes ``technical_operator`` from grading,
    verification, unknown-face review, and manual overrides even if a flag
    is manually toggled in the database.
    """
    message = ('Technical operators are not permitted to grade, verify, '
               'or override attendance.')

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return False
        if user.role == 'technical_operator':
            self.message = type(self).message
            return False
        ok = super().has_permission(request, view)
        if not ok:
            # Non-operators denied on the capability flag get the generic
            # message, not the operator-specific one. (DRF reads .message
            # synchronously right after this returns, so per-request
            # assignment on the shared instance is safe.)
            self.message = HasPermission.message
        return ok


# Convenience pre-built instances (one per flag).
CanStartSessions = HasPermission.require('can_start_sessions')
CanVerifyAttendance = HasPermission.require('can_verify_attendance')
CanOverrideAttendance = HasPermission.require('can_override_attendance')
CanViewReports = HasPermission.require('can_view_reports')
CanManageDevices = HasPermission.require('can_manage_devices')
CanManageIntegrations = HasPermission.require('can_manage_integrations')
CanManageCompliance = HasPermission.require('can_manage_compliance')
CanManageStaff = HasPermission.require('can_manage_staff')


class IsDepartmentScoped(BasePermission):
    """Marker/documentation permission: the user is a department_admin.

    Department scoping itself is applied to querysets through
    ``facetrack.tenancy.scope_to_department``; this class exists so views can
    be explicit about the fact that they honour it.
    """
    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        return bool(user and user.is_authenticated and user.role == 'department_admin')


class AnyOf(BasePermission):
    """Pass when ANY of the wrapped permissions passes (OR, not AND).

    DRF combines ``permission_classes`` with AND, so a view that should admit
    "an admin OR a technical operator" needs this combinator::

        permission_classes = [AnyOf(IsAdminOrLecturer(), CanManageDevices)]

    Accepts classes or bound instances.
    """

    def __init__(self, *permissions):
        self.permissions = permissions

    def has_permission(self, request, view):
        for permission in self.permissions:
            perm = permission() if isinstance(permission, type) else permission
            if perm.has_permission(request, view):
                return True
        return False

    def __call__(self):
        # DRF instantiates every permission_classes entry; a bound AnyOf
        # returns itself (same contract as HasPermission).
        return self
