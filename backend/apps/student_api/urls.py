from django.urls import path
from .views import (
    StudentAttendanceHistoryView, StudentAttendanceByCourseView,
    StudentNotificationsView, StudentMarkNotificationReadView,
    StudentTimetableView, StudentActiveSessionsView, StudentAttendanceStatusView
)
from .enrollment import (
    StudentEnrollmentStatusView, StudentEnrollmentConsentView,
    StudentEnrollmentPhotoView, StudentDataExportView,
)
from apps.embeddings.c7_views import StudentRequestDeletionView

urlpatterns = [
    path('attendance/', StudentAttendanceHistoryView.as_view(), name='student-attendance'),
    path('attendance/<uuid:course_id>/', StudentAttendanceByCourseView.as_view(), name='student-attendance-course'),
    path('notifications/', StudentNotificationsView.as_view(), name='student-notifications'),
    path('notifications/<uuid:pk>/read/', StudentMarkNotificationReadView.as_view(), name='student-notification-read'),
    path('timetable/', StudentTimetableView.as_view(), name='student-timetable'),
    path('active-sessions/', StudentActiveSessionsView.as_view(), name='student-active-sessions'),
    path('attendance-status/<uuid:session_id>/', StudentAttendanceStatusView.as_view(), name='student-attendance-status'),
    # Self-enrollment portal (Phase C5.4)
    path('enrollment/', StudentEnrollmentStatusView.as_view(), name='student-enrollment-status'),
    path('enrollment/consent/', StudentEnrollmentConsentView.as_view(), name='student-enrollment-consent'),
    path('enrollment/photo/', StudentEnrollmentPhotoView.as_view(), name='student-enrollment-photo'),
    # Data-subject rights (Phase C7)
    path('data/export/', StudentDataExportView.as_view(), name='student-data-export'),
    path('data/delete/', StudentRequestDeletionView.as_view(), name='student-data-delete'),
]
