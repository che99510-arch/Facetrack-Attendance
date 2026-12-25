from django.urls import path
from .views import (
    AttendancePolicyListView, AttendancePolicyDetailView, AttendancePolicyPreviewView,
    PendingVerificationView, VerifyObservationView,
    AttendanceRecordListView, OverrideAttendanceView,
    FinalizeSessionView,
    # Legacy
    PendingApprovalsView, ApproveAttendanceView, RejectAttendanceView,
    BulkApproveSessionView, BulkRejectSessionView,
)

urlpatterns = [
    # Policy management
    path('policies/', AttendancePolicyListView.as_view(), name='attendance-policy-list'),
    path('policies/preview/', AttendancePolicyPreviewView.as_view(), name='attendance-policy-preview'),
    path('policies/<uuid:pk>/', AttendancePolicyDetailView.as_view(), name='attendance-policy-detail'),

    # Verification queue
    path('pending-verification/', PendingVerificationView.as_view(), name='attendance-pending-verification'),
    path('observations/<uuid:pk>/verify/', VerifyObservationView.as_view(), name='observation-verify'),

    # Records & overrides
    path('records/', AttendanceRecordListView.as_view(), name='attendance-records'),
    path('records/<uuid:pk>/override/', OverrideAttendanceView.as_view(), name='attendance-override'),

    # Finalization
    path('sessions/<uuid:session_pk>/finalize/', FinalizeSessionView.as_view(), name='session-finalize'),

    # Legacy compatibility (frontend still uses these until M7)
    path('pending/', PendingApprovalsView.as_view(), name='attendance-pending'),
    path('<uuid:pk>/approve/', ApproveAttendanceView.as_view(), name='attendance-approve'),
    path('<uuid:pk>/reject/', RejectAttendanceView.as_view(), name='attendance-reject'),
    path('sessions/<uuid:session_pk>/approve-all/', BulkApproveSessionView.as_view(), name='session-approve-all'),
    path('sessions/<uuid:session_pk>/reject-all/', BulkRejectSessionView.as_view(), name='session-reject-all'),
]
