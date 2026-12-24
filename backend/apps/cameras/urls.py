from django.urls import path
from .views import (
    CameraListCreateView, CameraDetailView, CameraTestView, CameraApiKeyView,
    CameraHealthSummaryView, CameraHeartbeatView, CameraSubmitFrameView,
)

urlpatterns = [
    # Edge-agent ingestion (API-key authenticated, no JWT)
    path('submit-frame/', CameraSubmitFrameView.as_view(), name='camera-submit-frame'),
    path('<uuid:pk>/heartbeat/', CameraHeartbeatView.as_view(), name='camera-heartbeat'),

    # Management endpoints (JWT authenticated)
    path('', CameraListCreateView.as_view(), name='camera-list-create'),
    path('health/', CameraHealthSummaryView.as_view(), name='camera-health-summary'),
    path('<uuid:pk>/', CameraDetailView.as_view(), name='camera-detail'),
    path('<uuid:pk>/api-key/', CameraApiKeyView.as_view(), name='camera-api-key'),
    path('<uuid:pk>/test/', CameraTestView.as_view(), name='camera-test'),
]
