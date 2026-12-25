from django.urls import path
from .views import (
    ActiveClassroomsView,
    AuditLogExportCSVView,
    AuditLogListView,
    AdminDashboardView,
    ComplianceSessionReceiptDetailView,
    ComplianceSessionReceiptExportView,
    ComplianceSessionReceiptListView,
    ComplianceSessionReceiptVerifyView,
    InstitutionDeadLetterListView,
    QueueStatusView,
    RecognitionAnalyticsView,
    SystemHealthView,
)

urlpatterns = [
    path('dashboard/', AdminDashboardView.as_view(), name='admin-dashboard'),
    path('system-health/', SystemHealthView.as_view(), name='admin-system-health'),
    path('audit-logs/', AuditLogListView.as_view(), name='admin-audit-logs'),
    path('audit-logs/export/', AuditLogExportCSVView.as_view(), name='admin-audit-logs-export'),
    path('session-receipts/', ComplianceSessionReceiptListView.as_view(), name='compliance-session-receipts'),
    path('session-receipts/<uuid:pk>/', ComplianceSessionReceiptDetailView.as_view(), name='compliance-session-receipt-detail'),
    path('session-receipts/<uuid:pk>/verify/', ComplianceSessionReceiptVerifyView.as_view(), name='compliance-session-receipt-verify'),
    path('session-receipts/<uuid:pk>/export/', ComplianceSessionReceiptExportView.as_view(), name='compliance-session-receipt-export'),
    path('dead-letter/', InstitutionDeadLetterListView.as_view(), name='admin-monitor-dead-letter'),
    path('queue-status/', QueueStatusView.as_view(), name='admin-queue-status'),
    path('recognition-analytics/', RecognitionAnalyticsView.as_view(), name='admin-recognition-analytics'),
    path('active-classrooms/', ActiveClassroomsView.as_view(), name='admin-active-classrooms'),
]
