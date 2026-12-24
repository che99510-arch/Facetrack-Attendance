"""
Tenant resolution and institution scoping (spec §6).

Security model:
- The user's institution access is derived from authenticated credentials and
  InstitutionMembership records. A client-supplied institution ID is NEVER
  sufficient to grant access; it may only *narrow* an already-authorized
  request (e.g. a platform admin selecting an institution to inspect).
- All institution-owned querysets must be filtered through these helpers.
"""
from rest_framework.exceptions import PermissionDenied, NotFound


def resolve_institution(request, institution_id=None):
    """
    Return the Institution the request is authorized to operate on.

    - Platform super admins may pass any institution_id (or omit it to act at
      platform level, in which case None is returned).
    - Institution users are pinned to their membership institution; passing a
      different institution_id raises PermissionDenied.
    """
    from apps.institutions.models import Institution, InstitutionMembership

    user = request.user
    if not user or not user.is_authenticated:
        raise PermissionDenied('Authentication required.')

    if user.role == 'super_admin':
        if not institution_id:
            return None
        try:
            return Institution.objects.get(id=institution_id)
        except (Institution.DoesNotExist, ValueError, TypeError):
            raise NotFound('Institution not found.')

    memberships = InstitutionMembership.objects.filter(user=user).select_related('institution')

    if user.institution_id and not memberships.exists():
        # Membership rows not yet created; fall back to the default FK.
        target_id = user.institution_id
    elif not memberships.exists():
        raise PermissionDenied('User has no institution membership.')
    else:
        target = memberships.filter(is_default=True).first() or memberships.first()
        target_id = target.institution_id

    if institution_id and str(institution_id) != str(target_id):
        raise PermissionDenied('Access to another institution is not allowed.')

    try:
        return Institution.objects.get(id=target_id)
    except Institution.DoesNotExist:
        raise PermissionDenied('Institution not found.')


def get_institution_queryset(user, model):
    """
    Base queryset for an institution-owned model, scoped to the user's
    access. Platform super admins see all institutions.
    """
    qs = model.objects.all()
    if user.is_authenticated and user.role == 'super_admin':
        return qs
    if not user.is_authenticated:
        return qs.none()
    if user.institution_id:
        if model.__name__ == 'Institution':
            return qs.filter(id=user.institution_id)
        if any(field.name == 'institution' for field in model._meta.concrete_fields):
            return qs.filter(institution_id=user.institution_id)
    from apps.institutions.models import InstitutionMembership
    institution_ids = list(
        InstitutionMembership.objects.filter(user=user)
        .values_list('institution_id', flat=True))
    if not institution_ids:
        return qs.none()
    if model.__name__ == 'Institution':
        return qs.filter(id__in=institution_ids)
    if any(field.name == 'institution' for field in model._meta.concrete_fields):
        return qs.filter(institution_id__in=institution_ids)
    return qs.none()


def require_institution(request, institution_id=None):
    """Like resolve_institution but never returns None (for endpoints that
    operate strictly inside one institution).

    Operational statuses (spec C3): TRIAL and ACTIVE institutions may create
    resources — a 30-day trial must behave like a paying tenant or the
    onboarding wizard cannot complete. PENDING_VERIFICATION, SUSPENDED and
    ARCHIVED institutions are read-blocked for everyone except platform
    super admins, who may still operate on them explicitly.
    """
    institution = resolve_institution(request, institution_id)
    if institution is None:
        # Platform admin without an explicit institution: ambiguous request
        raise PermissionDenied('An institution must be specified for this action.')
    if request.user.role != 'super_admin' and not institution.is_operational:
        raise PermissionDenied(
            'Institution is not operational (awaiting approval, suspended, '
            'rejected, or expired).')
    return institution


# ── Stage 4: department scoping ──────────────────────────────────────────────

def get_user_department(user):
    """Department a department-scoped user is pinned to (or None).

    Only ``department_admin`` is department-scoped; every other role sees
    their whole institution. The department comes from the user's membership
    row for their institution.
    """
    if not user or not user.is_authenticated:
        return None
    if getattr(user, 'role', None) != 'department_admin':
        return None
    if not getattr(user, 'institution_id', None):
        return None
    from apps.institutions.models import InstitutionMembership
    membership = InstitutionMembership.objects.filter(
        user=user, institution_id=user.institution_id).first()
    return membership.department_id if membership else None


def scope_to_department(qs, user, field='department'):
    """Narrow ``qs`` to the user's department when the user is dept-scoped.

    ``field`` is the lookup path to the department FK on the queryset's
    model (e.g. ``'department'`` on Course/Student, ``'course__department'``
    on AttendanceSession). A department-scoped user with no department
    assigned sees nothing — fail closed.
    """
    if not user or not user.is_authenticated:
        return qs.none()
    if getattr(user, 'role', None) != 'department_admin':
        return qs
    department_id = get_user_department(user)
    if department_id is None:
        # A department-scoped admin with no department sees nothing.
        return qs.none()
    return qs.filter(**{f'{field}_id': department_id})


def scope_to_lecturer(qs, user, field='lecturer'):
    """Narrow ``qs`` to sessions/timetables the lecturer is assigned to.

    Only the ``lecturer`` role is narrowed; admins and officers see the whole
    institution. ``field`` is the lookup path to the lecturer FK.
    """
    if not user or not user.is_authenticated:
        return qs.none()
    if getattr(user, 'role', None) != 'lecturer':
        return qs
    return qs.filter(**{field: user})


def lecturer_course_ids(user):
    """Course ids a lecturer is assigned to (via sessions or timetables)."""
    from django.db.models import Q
    from apps.sessions.models import AttendanceSession
    from apps.timetables.models import Timetable

    session_courses = AttendanceSession.objects.filter(
        lecturer=user).values_list('course_id', flat=True)
    timetable_courses = Timetable.objects.filter(
        lecturer=user).values_list('course_id', flat=True)
    return Q(id__in=session_courses) | Q(id__in=timetable_courses)
