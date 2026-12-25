from django.urls import path
from . import views
from .platform_views import (
    PlatformAuditSummaryView,
    PlatformDeadLetterListView,
    PlatformDeadLetterResolveView,
    PlatformDeadLetterRetryView,
    PlatformGlobalHealthView,
    PlatformInstitutionStatusView,
)

urlpatterns = [
    path('', views.InstitutionListCreateView.as_view(), name='institution-list'),
    path('<uuid:pk>/', views.InstitutionDetailView.as_view(), name='institution-detail'),
    path('settings/', views.InstitutionSettingsView.as_view(), name='institution-settings'),
    path('faculties/', views.FacultyListView.as_view(), name='faculty-list'),
    path('departments/', views.DepartmentListView.as_view(), name='department-list'),
    path('levels/', views.AcademicLevelListView.as_view(), name='academic-level-list'),
    path('org-nodes/', views.OrgNodeReadOnlyListView.as_view(), name='org-node-readonly-list'),
    path('memberships/', views.InstitutionMembershipListView.as_view(), name='institution-membership-list'),
]

platform_urlpatterns = [
    path('health/', PlatformGlobalHealthView.as_view(), name='platform-global-health'),
    path('dead-letter/', PlatformDeadLetterListView.as_view(), name='platform-dead-letter-list'),
    path('dead-letter/<uuid:pk>/retry/', PlatformDeadLetterRetryView.as_view(), name='platform-dead-letter-retry'),
    path('dead-letter/<uuid:pk>/resolve/', PlatformDeadLetterResolveView.as_view(), name='platform-dead-letter-resolve'),
    path('institutions/<uuid:pk>/status/', PlatformInstitutionStatusView.as_view(), name='platform-institution-status'),
    path('audit-summary/', PlatformAuditSummaryView.as_view(), name='platform-audit-summary'),
]
