"""
Reporting endpoints — institution-scoped read-only analytics (spec §5-F).

Stage 4: every reporting endpoint requires the ``can_view_reports`` flag.
Department admins only see their own department's courses/students, and
lecturers only see their assigned courses.
"""
from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from facetrack.permissions import HasPermission
from facetrack.tenancy import (
    resolve_institution, get_institution_queryset,
    scope_to_department, get_user_department, lecturer_course_ids,
)
from .services import (
    student_attendance_summary, course_attendance_summary,
    department_attendance_report, institution_analytics,
    exam_eligibility_report, export_attendance_csv,
    compliance_eligibility_overview, export_eligibility_summary_csv,
    department_league_table,
)

_CAN_VIEW_REPORTS = HasPermission.require('can_view_reports')


def _scoped_course(request, course_id):
    """Resolve a course the user is allowed to report on, or None."""
    from apps.courses.models import Course
    qs = get_institution_queryset(request.user, Course)
    qs = scope_to_department(qs, request.user)
    if request.user.role == 'lecturer':
        qs = qs.filter(lecturer_course_ids(request.user))
    return qs.filter(pk=course_id).first()


def _caller_scope(request):
    """Department scope for the caller (department_admin) or None."""
    department_id = get_user_department(request.user)
    if department_id is None:
        return None, {'department_id': None, 'department_name': None}
    from apps.institutions.models import Department
    dept = Department.objects.filter(pk=department_id).first()
    return department_id, {
        'department_id': str(department_id),
        'department_name': dept.name if dept else None,
    }


class InstitutionAnalyticsView(APIView):
    """Platform-level aggregate stats (department-scoped for department_admin)."""
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request):
        institution = resolve_institution(request)
        if not institution:
            return Response({'detail': 'Institution required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        department_id, scope = _caller_scope(request)
        payload = institution_analytics(institution, department_id=department_id)
        payload['scope'] = scope
        return Response(payload)


class WeeklyTrendView(APIView):
    """GET /api/v1/reporting/trends/weekly/?weeks=8 — trailing weekly attendance."""
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request):
        from .services import weekly_attendance_trend
        institution = getattr(request.user, 'institution', None)
        if institution is None:
            return Response({'detail': 'No institution context.'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            weeks = int(request.query_params.get('weeks', 8))
        except (TypeError, ValueError):
            weeks = 8
        department_id, scope = _caller_scope(request)
        trend = weekly_attendance_trend(institution, weeks=weeks,
                                        department_id=department_id)
        return Response({'weeks': len(trend), 'trend': trend, 'scope': scope})


class DepartmentTrendView(APIView):
    """GET /api/v1/reporting/trends/departments/?weeks=8&min_sessions=3 —

    per-department weekly series (chart overlay) + ranked league table.
    """
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request):
        institution = resolve_institution(request)
        if not institution:
            return Response({'detail': 'Institution required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            weeks = int(request.query_params.get('weeks', 8))
        except (TypeError, ValueError):
            weeks = 8
        try:
            min_sessions = int(request.query_params.get('min_sessions', 3))
        except (TypeError, ValueError):
            min_sessions = 3
        department_id, scope = _caller_scope(request)
        payload = department_league_table(
            institution, weeks=weeks, min_sessions=min_sessions,
            department_id=department_id)
        payload['scope'] = scope
        return Response(payload)


class StudentSummaryView(APIView):
    """Attendance summary for a single student across all courses."""
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request, student_id):
        from apps.students.models import Student
        institution = resolve_institution(request)
        qs = get_institution_queryset(request.user, Student)
        qs = scope_to_department(qs, request.user)
        try:
            student = qs.get(pk=student_id)
        except Student.DoesNotExist:
            return Response({'detail': 'Student not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        semester = request.query_params.get('semester')
        academic_year = request.query_params.get('academic_year')
        return Response(
            student_attendance_summary(student, institution, semester, academic_year))


class CourseSummaryView(APIView):
    """Per-student attendance summary for a course."""
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request, course_id):
        institution = resolve_institution(request)
        course = _scoped_course(request, course_id)
        if not course:
            return Response({'detail': 'Course not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        return Response(course_attendance_summary(course, institution))


class DepartmentReportView(APIView):
    """Aggregate attendance by course for a department."""
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request, dept_id):
        from apps.institutions.models import Department
        institution = resolve_institution(request)
        dept_qs = Department.objects.filter(institution=institution)
        # Department admins may only report on their own department.
        user_dept = get_user_department(request.user)
        if user_dept is not None:
            dept_qs = dept_qs.filter(id=user_dept)
        try:
            dept = dept_qs.get(pk=dept_id)
        except Department.DoesNotExist:
            return Response({'detail': 'Department not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        academic_year = request.query_params.get('academic_year')
        return Response(
            department_attendance_report(dept, institution, academic_year))


class ExamEligibilityView(APIView):
    """Exam eligibility report for a course."""
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request, course_id):
        institution = resolve_institution(request)
        course = _scoped_course(request, course_id)
        if not course:
            return Response({'detail': 'Course not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        return Response(exam_eligibility_report(course, institution))


class ExportAttendanceCSVView(APIView):
    """Export course attendance as CSV."""
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request, course_id):
        institution = resolve_institution(request)
        course = _scoped_course(request, course_id)
        if not course:
            return Response({'detail': 'Course not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        csv_bytes = export_attendance_csv(course, institution)
        response = HttpResponse(csv_bytes, content_type='text/csv')
        response['Content-Disposition'] = (
            f'attachment; filename="{course.course_code}_attendance.csv"')
        return response


class ComplianceOverviewView(APIView):
    """GET /api/v1/reporting/overview/ — Recharts + drill-down eligibility overview."""
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request):
        institution = resolve_institution(request)
        if not institution:
            return Response({'detail': 'Institution required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(compliance_eligibility_overview(institution, request.user))


class ExportEligibilitySummaryCSVView(APIView):
    """GET /api/v1/reporting/export/summary/ — authenticated institution eligibility CSV export."""
    permission_classes = [_CAN_VIEW_REPORTS]

    def get(self, request):
        institution = resolve_institution(request)
        if not institution:
            return Response({'detail': 'Institution required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        csv_bytes = export_eligibility_summary_csv(institution, request.user)
        response = HttpResponse(csv_bytes, content_type='text/csv; charset=utf-8')
        safe_code = (institution.code or 'institution').replace('/', '_')
        response['Content-Disposition'] = f'attachment; filename="{safe_code}_eligibility_summary.csv"'
        return response
