from django.urls import path
from . import views

urlpatterns = [
    path('', views.InstitutionListCreateView.as_view(), name='institution-list'),
    path('<uuid:pk>/', views.InstitutionDetailView.as_view(), name='institution-detail'),
    path('settings/', views.InstitutionSettingsView.as_view(), name='institution-settings'),
    path('faculties/', views.FacultyListView.as_view(), name='faculty-list'),
    path('departments/', views.DepartmentListView.as_view(), name='department-list'),
    path('levels/', views.AcademicLevelListView.as_view(), name='academic-level-list'),
    path('memberships/', views.InstitutionMembershipListView.as_view(), name='institution-membership-list'),
]
