"""
Academic & Canonical Sync Hub API views — /api/v1/academics/*

Provides:
  - Read-only OrgNode hierarchy/filter tree (Faculty -> Dept -> Level)
  - 5 Canonical DTO schemas & DRF endpoints (OrgNode, Person, Course, SectionSlot, Enrollment)
  - Flat SectionSlot management (cross-listed/shared classes)
  - 5 DB-verified Setup Wizard status & verification
"""
from django.db.models import Count
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from facetrack.permissions import IsAdminOrLecturer, IsSuperAdmin
from facetrack.tenancy import (
    get_institution_queryset,
    require_institution,
    resolve_institution,
    scope_to_department,
)

from apps.courses.models import Course, CourseRegistration
from apps.students.models import Student
from apps.timetables.models import SectionSlot
from .canonical import (
    CANONICAL_ENTITIES,
    CANONICAL_ENTITY_SCHEMAS,
    DEFAULT_CANONICAL_MAPPING,
    build_readonly_org_nodes,
)
from .canonical_serializers import (
    CourseCanonicalSerializer,
    EnrollmentCanonicalSerializer,
    OrgNodeSerializer,
    PersonCanonicalSerializer,
    SectionSlotSerializer,
)
from .setup_status import build_db_verified_setup_status


class AcademicOrgNodesReadOnlyView(APIView):
    """GET /api/v1/academics/org-nodes/ — strictly read-only OrgNode hierarchy/filter tree."""
    http_method_names = ['get', 'head', 'options']
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        institution = resolve_institution(request)
        if institution is None:
            return Response({'read_only': True, 'count': 0, 'results': [], 'tree': []})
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
        flat = build_readonly_org_nodes(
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
            'count': len(flat),
            'results': OrgNodeSerializer(nodes, many=True).data if as_tree else flat,
            'tree': nodes if as_tree else build_readonly_org_nodes(institution=institution, as_tree=True),
        })


class CanonicalSchemaView(APIView):
    """
    GET /api/v1/academics/canonical-schema/ & GET /api/v1/integration/canonical-schema/
    Returns the schema and default JSON mapping config for all 5 canonical DTOs.
    """
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        return Response({
            'entities': list(CANONICAL_ENTITIES),
            'schemas': CANONICAL_ENTITY_SCHEMAS,
            'default_mapping_config': {
                'version': '1.0',
                **DEFAULT_CANONICAL_MAPPING,
                'max_enrollment_drop_pct': 25.0,
            },
            'notes': {
                'OrgNode': 'Strictly read-only hierarchy/filter tree (Faculty -> Dept -> Level).',
                'SectionSlot': 'Flat schedule slot supporting cross-listed/shared classes without rigid single-course hierarchy.',
                'hold_guard': 'Full syncs are held when incoming enrollment drops by more than max_enrollment_drop_pct.',
            },
        })


class CanonicalPersonsListView(APIView):
    """GET /api/v1/academics/canonical/persons/ — canonical Person DTO list."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        qs = get_institution_queryset(
            request.user, Student
        ).select_related('department', 'level').filter(is_active=True)
        qs = scope_to_department(qs, request.user)
        qp = request.query_params
        if qp.get('department'):
            qs = qs.filter(department_id=qp['department'])
        if qp.get('level'):
            qs = qs.filter(level_id=qp['level'])
        if qp.get('search'):
            term = qp['search'].strip()
            qs = (
                qs.filter(student_id__icontains=term)
                | qs.filter(first_name__icontains=term)
                | qs.filter(last_name__icontains=term)
                | qs.filter(email__icontains=term)
                | qs.filter(external_id__icontains=term)
            )
        data = PersonCanonicalSerializer(qs.order_by('student_id')[:200], many=True).data
        return Response({'entity': 'Person', 'count': len(data), 'results': data})


class CanonicalCoursesListView(APIView):
    """GET /api/v1/academics/canonical/courses/ — canonical Course DTO list."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        qs = get_institution_queryset(
            request.user, Course
        ).select_related('department', 'level').filter(is_active=True)
        qs = scope_to_department(qs, request.user)
        qp = request.query_params
        if qp.get('department'):
            qs = qs.filter(department_id=qp['department'])
        if qp.get('level'):
            qs = qs.filter(level_id=qp['level'])
        if qp.get('search'):
            term = qp['search'].strip()
            qs = qs.filter(course_code__icontains=term) | qs.filter(course_title__icontains=term)
        data = CourseCanonicalSerializer(qs.order_by('course_code')[:200], many=True).data
        return Response({'entity': 'Course', 'count': len(data), 'results': data})


class CanonicalSectionSlotsView(APIView):
    """GET/POST /api/v1/academics/canonical/section-slots/ — flat SectionSlot DTOs."""
    permission_classes = [IsAdminOrLecturer]

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsSuperAdmin()]
        return [IsAdminOrLecturer()]

    def get(self, request):
        qs = get_institution_queryset(
            request.user, SectionSlot
        ).select_related('course', 'department', 'level', 'instructor', 'classroom').annotate(
            enrollment_count_annotated=Count('course_registrations')
        )
        qs = scope_to_department(qs, request.user)
        qp = request.query_params
        if qp.get('day_of_week'):
            qs = qs.filter(day_of_week=qp['day_of_week'].lower())
        if qp.get('department'):
            qs = qs.filter(department_id=qp['department'])
        if qp.get('semester'):
            qs = qs.filter(semester__iexact=qp['semester'])
        if qp.get('course_code'):
            qs = qs.filter(course_codes__icontains=qp['course_code'].strip())
        if str(qp.get('cross_listed', '')).lower() in ('1', 'true'):
            qs = qs.filter(is_cross_listed=True)
        data = SectionSlotSerializer(qs.order_by('day_of_week', 'start_time', 'slot_code')[:200], many=True).data
        return Response({'entity': 'SectionSlot', 'flat': True, 'count': len(data), 'results': data})

    def post(self, request):
        institution = require_institution(request)
        ser = SectionSlotSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        slot = ser.save(institution=institution)
        return Response(SectionSlotSerializer(slot).data, status=status.HTTP_201_CREATED)


class CanonicalEnrollmentsListView(APIView):
    """GET /api/v1/academics/canonical/enrollments/ — canonical Enrollment DTO list."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        qs = get_institution_queryset(
            request.user, CourseRegistration
        ).select_related('student', 'course', 'section_slot').filter(status='enrolled')
        qs = scope_to_department(qs, request.user, 'course__department')
        qp = request.query_params
        if qp.get('course'):
            qs = qs.filter(course_id=qp['course'])
        if qp.get('section_slot'):
            qs = qs.filter(section_slot_id=qp['section_slot'])
        if qp.get('semester'):
            qs = qs.filter(semester__iexact=qp['semester'])
        if qp.get('academic_year'):
            qs = qs.filter(academic_year__iexact=qp['academic_year'])
        data = EnrollmentCanonicalSerializer(qs.order_by('academic_year', 'semester', 'student__student_id')[:200], many=True).data
        return Response({'entity': 'Enrollment', 'count': len(data), 'results': data})


class AcademicSetupStatusView(APIView):
    """
    GET /api/v1/academics/setup-status/ — 5 DB-verified Setup Wizard status.
    POST /api/v1/academics/setup-status/verify/ — re-check all 5 steps in DB and
      persist onboarding_step only up to what is genuinely DB-verified.
    """
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        institution = resolve_institution(request)
        if institution is None:
            return Response({'detail': 'No institution context.'}, status=status.HTTP_400_BAD_REQUEST)
        db_status = build_db_verified_setup_status(institution)
        current_idx = (
            ['connection', 'sync', 'enrollment', 'policy', 'ready'].index(institution.onboarding_step)
            if institution.onboarding_step in ['connection', 'sync', 'enrollment', 'policy', 'ready']
            else 0
        )
        return Response({
            'institution_id': str(institution.id),
            'institution_name': institution.name,
            'status': institution.status,
            'current_step': institution.onboarding_step,
            'current_step_index': current_idx,
            'is_complete': institution.onboarding_step == 'ready' or db_status['verified_complete'],
            'is_trial': institution.is_trial_active,
            'trial_ends_at': institution.trial_ends_at.isoformat() if institution.trial_ends_at else None,
            **db_status,
        })

    def post(self, request):
        institution = require_institution(request)
        db_status = build_db_verified_setup_status(institution)
        # Advance onboarding_step strictly according to DB-verified completion (never ahead of DB truth).
        legacy_order = ['connection', 'sync', 'enrollment', 'policy', 'ready']
        verified_steps = db_status['verified_steps']
        if db_status['verified_complete']:
            target_step = 'ready'
        else:
            # Map first unverified step onto legacy step names safely (never downgrade an already-ready institution)
            first_bad = next(s for s in verified_steps if not s['verified'])
            target_step = first_bad['step_id']
        cur_idx = legacy_order.index(institution.onboarding_step) if institution.onboarding_step in legacy_order else 0
        new_idx = legacy_order.index(target_step) if target_step in legacy_order else 0
        if new_idx > cur_idx:
            institution.onboarding_step = target_step
            update_fields = ['onboarding_step']
            if target_step == 'ready' and institution.status in ('trial', 'trial_active'):
                institution.status = 'active'
                update_fields.append('status')
            institution.save(update_fields=update_fields)

        return Response({
            'institution_id': str(institution.id),
            'institution_name': institution.name,
            'current_step': institution.onboarding_step,
            'is_complete': institution.onboarding_step == 'ready' or db_status['verified_complete'],
            'is_trial': institution.is_trial_active,
            'trial_ends_at': institution.trial_ends_at.isoformat() if institution.trial_ends_at else None,
            **db_status,
        })
