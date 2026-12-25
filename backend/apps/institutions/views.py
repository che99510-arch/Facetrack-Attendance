"""
Institution management endpoints.

Platform admins manage institutions; school admins read/update their own.
"""
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from facetrack.permissions import (
    IsPlatformAdmin, IsAuthenticatedUser, HasPermission,
)
from facetrack.tenancy import resolve_institution, get_institution_queryset
from .models import (Institution, InstitutionSettings, Faculty,
                     Department, AcademicLevel, InstitutionMembership)
from .serializers import (InstitutionSerializer, InstitutionSettingsSerializer,
                          FacultySerializer, DepartmentSerializer,
                          AcademicLevelSerializer,
                          InstitutionMembershipSerializer)

_CAN_MANAGE_STAFF = HasPermission.require('can_manage_staff')
_CAN_MANAGE_COMPLIANCE = HasPermission.require('can_manage_compliance')


def _is_institution_admin(user):
    """Institution-level administrators (school admin / dept admin)."""
    return bool(user and user.is_authenticated and user.role in (
        'super_admin', 'school_admin', 'department_admin'))


class _ReferenceReadAdminWrite:
    """Mixin: any authenticated user may read reference data; only
    institution admins may create it. Platform super admin always passes.
    """

    def get_permissions(self):
        if self.request.method in ('GET', 'HEAD', 'OPTIONS'):
            return [IsAuthenticatedUser()]
        return [_CAN_MANAGE_STAFF]

    def get_serializer_context(self):
        """Expose the resolved institution so serializers can default the
        required FK instead of rejecting the payload with
        ``This field is required`` (the view sets it again in
        ``perform_create`` — this only makes the serializer's own
        validation aware of the tenant)."""
        context = super().get_serializer_context()
        context['institution'] = resolve_institution(self.request)
        return context


class InstitutionListCreateView(generics.ListCreateAPIView):
    """Platform admins create institutions; any authenticated user may list
    (results are scoped: institution users only see their own)."""
    serializer_class = InstitutionSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsPlatformAdmin()]
        return [IsAuthenticatedUser()]

    def get_queryset(self):
        user = self.request.user
        if user.role == 'super_admin':
            return Institution.objects.all()
        return get_institution_queryset(user, Institution)


class InstitutionDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = InstitutionSerializer

    def get_permissions(self):
        # Reads: any authenticated user (scoped to own institution).
        # Writes: platform admin, or an institution admin for their own
        # institution (enforced in get_object).
        if self.request.method in ('GET', 'HEAD', 'OPTIONS'):
            return [IsAuthenticatedUser()]
        return [_CAN_MANAGE_STAFF]

    def get_queryset(self):
        return self.get_institution_qs()

    def get_institution_qs(self):
        user = self.request.user
        if user.role == 'super_admin':
            return Institution.objects.all()
        return get_institution_queryset(user, Institution)

    def get_object(self):
        obj = super().get_object()
        if (self.request.user.role != 'super_admin'
                and obj.id != self.request.user.institution_id):
            self.permission_denied(self.request)
        return obj


class InstitutionSettingsView(generics.RetrieveUpdateAPIView):
    serializer_class = InstitutionSettingsSerializer

    def get_permissions(self):
        if self.request.method in ('GET', 'HEAD', 'OPTIONS'):
            return [IsAuthenticatedUser()]
        return [_CAN_MANAGE_COMPLIANCE]

    def get_object(self):
        institution = resolve_institution(self.request)
        settings, _ = InstitutionSettings.objects.get_or_create(institution=institution)
        return settings


class FacultyListView(_ReferenceReadAdminWrite, generics.ListCreateAPIView):
    serializer_class = FacultySerializer

    def get_queryset(self):
        institution = resolve_institution(self.request)
        qs = Faculty.objects.select_related('institution')
        if institution:
            return qs.filter(institution=institution)
        return qs

    def perform_create(self, serializer):
        institution = resolve_institution(self.request)
        serializer.save(institution=institution)


class DepartmentListView(_ReferenceReadAdminWrite, generics.ListCreateAPIView):
    serializer_class = DepartmentSerializer

    def get_queryset(self):
        institution = resolve_institution(self.request)
        qs = Department.objects.select_related('faculty', 'institution')
        if institution:
            return qs.filter(institution=institution)
        return qs

    def perform_create(self, serializer):
        institution = resolve_institution(self.request)
        serializer.save(institution=institution)


class AcademicLevelListView(_ReferenceReadAdminWrite, generics.ListCreateAPIView):
    serializer_class = AcademicLevelSerializer

    def get_queryset(self):
        institution = resolve_institution(self.request)
        qs = AcademicLevel.objects.all()
        if institution:
            return qs.filter(institution=institution)
        return qs

    def perform_create(self, serializer):
        institution = resolve_institution(self.request)
        serializer.save(institution=institution)


class OrgNodeReadOnlyListView(APIView):
    """
    GET /api/v1/institutions/org-nodes/ — strictly READ-ONLY OrgNode hierarchy/filter tree
    (Faculty -> Department -> AcademicLevel).

    Supports filters: ?tree=1, ?node_type=faculty|department|level,
    ?parent_id=..., ?faculty_id=..., ?department_id=..., ?search=...
    """
    http_method_names = ['get', 'head', 'options']

    def get_permissions(self):
        return [IsAuthenticatedUser()]

    def get(self, request):
        from apps.integration.canonical import build_readonly_org_nodes
        from apps.integration.canonical_serializers import OrgNodeSerializer

        institution = resolve_institution(request)
        if institution is None:
            return Response({'count': 0, 'read_only': True, 'results': [], 'tree': []})

        qp = request.query_params
        as_tree = str(qp.get('tree', '')).lower() in ('1', 'true', 'yes')
        nodes = build_readonly_org_nodes(
            institution=institution,
            node_type=qp.get('node_type'),
            parent_id=qp.get('parent_id'),
            faculty_id=qp.get('faculty_id'),
            department_id=qp.get('department_id'),
            search=qp.get('search'),
            as_tree=as_tree,
        )
        flat_nodes = build_readonly_org_nodes(
            institution=institution,
            node_type=qp.get('node_type'),
            parent_id=qp.get('parent_id'),
            faculty_id=qp.get('faculty_id'),
            department_id=qp.get('department_id'),
            search=qp.get('search'),
            as_tree=False,
        )
        return Response({
            'read_only': True,
            'hierarchy': ['faculty', 'department', 'level'],
            'count': len(flat_nodes),
            'results': OrgNodeSerializer(nodes, many=True).data if as_tree else flat_nodes,
            'tree': nodes if as_tree else build_readonly_org_nodes(institution=institution, as_tree=True),
        })


class InstitutionMembershipListView(generics.ListCreateAPIView):
    """
    List institution memberships. Membership creation is **invitation-only**
    (Stage 3 Track B): staff join an institution by accepting an invitation
    from a school admin (see ``/api/v1/register/invitations/``), never by
    posting an arbitrary role/institution here. The legacy POST is therefore
    closed.
    """
    serializer_class = InstitutionMembershipSerializer
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        institution = resolve_institution(self.request)
        qs = InstitutionMembership.objects.select_related('user', 'institution')
        if institution:
            return qs.filter(institution=institution)
        return qs
