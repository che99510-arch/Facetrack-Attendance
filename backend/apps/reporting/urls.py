from django.urls import path
from .views import (
    InstitutionAnalyticsView, WeeklyTrendView, DepartmentTrendView,
    StudentSummaryView, CourseSummaryView,
    DepartmentReportView, ExamEligibilityView, ExportAttendanceCSVView,
    ComplianceOverviewView, ExportEligibilitySummaryCSVView,
)

urlpatterns = [
    path('analytics/', InstitutionAnalyticsView.as_view(), name='reporting-analytics'),
    path('trends/weekly/', WeeklyTrendView.as_view(), name='reporting-weekly-trend'),
    path('trends/departments/', DepartmentTrendView.as_view(),
         name='reporting-department-trends'),
    path('overview/', ComplianceOverviewView.as_view(), name='reporting-overview'),
    path('export/summary/', ExportEligibilitySummaryCSVView.as_view(), name='reporting-export-summary'),
    path('students/<uuid:student_id>/', StudentSummaryView.as_view(), name='reporting-student'),
    path('courses/<uuid:course_id>/', CourseSummaryView.as_view(), name='reporting-course'),
    path('courses/<uuid:course_id>/eligibility/', ExamEligibilityView.as_view(), name='reporting-eligibility'),
    path('courses/<uuid:course_id>/export/', ExportAttendanceCSVView.as_view(), name='reporting-export'),
    path('departments/<uuid:dept_id>/', DepartmentReportView.as_view(), name='reporting-department'),
]
