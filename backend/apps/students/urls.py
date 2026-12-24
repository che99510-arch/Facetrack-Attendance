from django.urls import path
from .views import (
    StudentListCreateView, StudentDetailView, StudentPhotoUploadView,
    StudentAttendanceHistoryView, StudentAccountCreateView,
)

urlpatterns = [
    path('', StudentListCreateView.as_view(), name='student-list-create'),
    path('<uuid:pk>/', StudentDetailView.as_view(), name='student-detail'),
    path('<uuid:pk>/photos/', StudentPhotoUploadView.as_view(), name='student-photo-upload'),
    path('<uuid:pk>/attendance/', StudentAttendanceHistoryView.as_view(), name='student-attendance-history'),
    path('<uuid:pk>/create-account/', StudentAccountCreateView.as_view(), name='student-create-account'),
]
