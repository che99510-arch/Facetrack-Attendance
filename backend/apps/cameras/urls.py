from django.urls import path
from .views import (
    CameraListCreateView, CameraDetailView, CameraTestView, CameraApiKeyView,
    CameraRevokeGraceKeyView, CameraToggleActiveView,
    CameraHealthSummaryView, CameraClassroomMappingView,
    CameraFleetDiagnosticsView, CameraDetailDiagnosticsView,
    CameraHeartbeatView, CameraSubmitFrameView,
)

urlpatterns = [
    # Edge-agent ingestion (API-key authenticated, no JWT)
    path('submit-frame/', CameraSubmitFrameView.as_view(), name='camera-submit-frame'),
    path('<uuid:pk>/heartbeat/', CameraHeartbeatView.as_view(), name='camera-heartbeat'),

    # Fleet health, classroom mapping & scoped diagnostics (JWT authenticated)
    path('health/', CameraHealthSummaryView.as_view(), name='camera-health-summary'),
    path('classroom-mapping/', CameraClassroomMappingView.as_view(), name='camera-classroom-mapping'),
    path('diagnostics/', CameraFleetDiagnosticsView.as_view(), name='camera-fleet-diagnostics'),

    # Management endpoints (JWT authenticated)
    path('', CameraListCreateView.as_view(), name='camera-list-create'),
    path('<uuid:pk>/', CameraDetailView.as_view(), name='camera-detail'),
    path('<uuid:pk>/toggle-active/', CameraToggleActiveView.as_view(), name='camera-toggle-active'),
    path('<uuid:pk>/api-key/', CameraApiKeyView.as_view(), name='camera-api-key'),
    path('<uuid:pk>/revoke-grace-key/', CameraRevokeGraceKeyView.as_view(), name='camera-revoke-grace-key'),
    path('<uuid:pk>/test/', CameraTestView.as_view(), name='camera-test'),
    path('<uuid:pk>/diagnostics/', CameraDetailDiagnosticsView.as_view(), name='camera-detail-diagnostics'),
]
