from django.urls import path
from .views import (
    AuditLogListView, AdminDashboardView, SystemHealthView,
    QueueStatusView, RecognitionAnalyticsView
)

urlpatterns = [
    path('dashboard/', AdminDashboardView.as_view(), name='admin-dashboard'),
    path('system-health/', SystemHealthView.as_view(), name='admin-system-health'),
    path('audit-logs/', AuditLogListView.as_view(), name='admin-audit-logs'),
    path('queue-status/', QueueStatusView.as_view(), name='admin-queue-status'),
    path('recognition-analytics/', RecognitionAnalyticsView.as_view(), name='admin-recognition-analytics'),
]
