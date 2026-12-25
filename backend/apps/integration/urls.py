from django.urls import path
from .views import (
    SMSConnectionListCreateView, SMSConnectionDetailView,
    SMSConnectionHealthView, SMSConnectionDiagnosticsView,
    SMSConnectionRotateKeyView, RunFullSyncView, DryRunSyncView,
    ValidateMappingView, IntegrationCanonicalSchemaView,
    SyncRunListView, SyncStatusView, SyncLogListView, PushAttendanceView,
    # Legacy
    SyncStudentsView, SyncCoursesView, IntegrationHealthView,
)

urlpatterns = [
    # Canonical schema
    path('canonical-schema/', IntegrationCanonicalSchemaView.as_view(), name='integration-canonical-schema'),
    # SMS connections
    path('connections/', SMSConnectionListCreateView.as_view(), name='integration-connections'),
    path('connections/<uuid:pk>/', SMSConnectionDetailView.as_view(), name='integration-connection-detail'),
    path('connections/<uuid:pk>/health/', SMSConnectionHealthView.as_view(), name='integration-connection-health'),
    path('connections/<uuid:pk>/diagnostics/', SMSConnectionDiagnosticsView.as_view(),
         name='integration-connection-diagnostics'),
    path('connections/<uuid:pk>/rotate-key/', SMSConnectionRotateKeyView.as_view(), name='integration-connection-rotate-key'),
    path('connections/<uuid:pk>/dry-run/', DryRunSyncView.as_view(), name='integration-dry-run-sync'),
    path('connections/<uuid:pk>/validate-mapping/', ValidateMappingView.as_view(), name='integration-validate-mapping'),
    path('connections/<uuid:pk>/sync/', RunFullSyncView.as_view(), name='integration-full-sync'),
    # Sync history
    path('sync-runs/', SyncRunListView.as_view(), name='integration-sync-runs'),
    path('sync-logs/', SyncLogListView.as_view(), name='integration-sync-logs'),
    path('sync-status/', SyncStatusView.as_view(), name='integration-sync-status'),
    path('push-attendance/', PushAttendanceView.as_view(), name='integration-push-attendance'),
    # Legacy
    path('sync-students/', SyncStudentsView.as_view(), name='integration-sync-students'),
    path('sync-courses/', SyncCoursesView.as_view(), name='integration-sync-courses'),
    path('health/', IntegrationHealthView.as_view(), name='integration-health'),
]
