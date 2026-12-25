from django.urls import path
from .academic_views import (
    AcademicOrgNodesReadOnlyView,
    AcademicSetupStatusView,
    CanonicalCoursesListView,
    CanonicalEnrollmentsListView,
    CanonicalPersonsListView,
    CanonicalSchemaView,
    CanonicalSectionSlotsView,
)

urlpatterns = [
    path('org-nodes/', AcademicOrgNodesReadOnlyView.as_view(), name='academics-org-nodes'),
    path('canonical-schema/', CanonicalSchemaView.as_view(), name='academics-canonical-schema'),
    path('canonical/org-nodes/', AcademicOrgNodesReadOnlyView.as_view(), name='canonical-org-nodes'),
    path('canonical/persons/', CanonicalPersonsListView.as_view(), name='canonical-persons'),
    path('canonical/courses/', CanonicalCoursesListView.as_view(), name='canonical-courses'),
    path('canonical/section-slots/', CanonicalSectionSlotsView.as_view(), name='canonical-section-slots'),
    path('canonical/enrollments/', CanonicalEnrollmentsListView.as_view(), name='canonical-enrollments'),
    path('setup-status/', AcademicSetupStatusView.as_view(), name='academics-setup-status'),
    path('setup-status/verify/', AcademicSetupStatusView.as_view(), name='academics-setup-verify'),
]
