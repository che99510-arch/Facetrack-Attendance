from django.db.models import Count
from rest_framework import generics
from rest_framework.views import APIView
from rest_framework.response import Response
from django.utils import timezone
from facetrack.permissions import IsSuperAdmin, IsAdminOrLecturer
from facetrack.tenancy import (
    get_institution_queryset, scope_to_department, scope_to_lecturer,
)
from .models import Timetable, SectionSlot
from .serializers import TimetableSerializer, SectionSlotSerializer


class TimetableListCreateView(generics.ListCreateAPIView):
    serializer_class = TimetableSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsSuperAdmin()]
        return [IsAdminOrLecturer()]

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, Timetable).select_related(
                'course', 'lecturer', 'classroom').filter(is_active=True)
        qs = scope_to_lecturer(qs, self.request.user)
        qs = scope_to_department(qs, self.request.user, 'course__department')
        return qs

    def perform_create(self, serializer):
        from facetrack.tenancy import require_institution
        serializer.save(institution=require_institution(self.request))


class TimetableDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = TimetableSerializer

    def get_permissions(self):
        if self.request.method == 'GET':
            return [IsAdminOrLecturer()]
        return [IsSuperAdmin()]

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, Timetable).select_related(
                'course', 'lecturer', 'classroom')
        qs = scope_to_lecturer(qs, self.request.user)
        qs = scope_to_department(qs, self.request.user, 'course__department')
        return qs


class ActiveTimetablesView(APIView):
    """Return timetable slots that are currently active (right now)."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        now = timezone.localtime()
        current_day = now.strftime('%A').lower()
        current_time = now.time()

        active = get_institution_queryset(
            request.user, Timetable).filter(
                is_active=True,
                day_of_week=current_day,
                start_time__lte=current_time,
                end_time__gte=current_time,
            ).select_related('course', 'lecturer', 'classroom')

        active = scope_to_lecturer(active, request.user)
        active = scope_to_department(active, request.user, 'course__department')

        serializer = TimetableSerializer(active, many=True)
        return Response(serializer.data)


class SectionSlotListCreateView(generics.ListCreateAPIView):
    """
    GET/POST /api/v1/timetables/sections/

    Flat SectionSlot CRUD supporting cross-listed and shared classes without
    requiring rigid single-course or single-lecturer joins.
    """
    serializer_class = SectionSlotSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsSuperAdmin()]
        return [IsAdminOrLecturer()]

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, SectionSlot
        ).select_related('course', 'department', 'level', 'instructor', 'classroom').annotate(
            enrollment_count_annotated=Count('course_registrations')
        )
        qs = scope_to_department(qs, self.request.user)
        params = self.request.query_params
        if params.get('day_of_week'):
            qs = qs.filter(day_of_week=params['day_of_week'].lower())
        if params.get('department'):
            qs = qs.filter(department_id=params['department'])
        if params.get('semester'):
            qs = qs.filter(semester__iexact=params['semester'])
        if params.get('academic_year'):
            qs = qs.filter(academic_year__iexact=params['academic_year'])
        if params.get('is_active') in ('true', 'false'):
            qs = qs.filter(is_active=params['is_active'] == 'true')
        if params.get('cross_listed') in ('true', '1'):
            qs = qs.filter(is_cross_listed=True)
        if params.get('course_code'):
            code = params['course_code'].strip().upper()
            qs = qs.filter(course_codes__icontains=code)
        return qs.order_by('day_of_week', 'start_time', 'slot_code')

    def perform_create(self, serializer):
        from facetrack.tenancy import require_institution
        institution = require_institution(self.request)
        serializer.save(institution=institution)


class SectionSlotDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SectionSlotSerializer

    def get_permissions(self):
        if self.request.method == 'GET':
            return [IsAdminOrLecturer()]
        return [IsSuperAdmin()]

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, SectionSlot
        ).select_related('course', 'department', 'level', 'instructor', 'classroom')
        qs = scope_to_department(qs, self.request.user)
        return qs.order_by('day_of_week', 'start_time', 'slot_code')
