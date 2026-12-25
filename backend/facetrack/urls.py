"""
FaceTrack URL Configuration
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView

api_v1_patterns = [
    # Public institution self-service registration (no auth)
    path('register/', include('apps.institutions.registration_urls')),

    # Institutions (multi-tenancy core)
    path('institutions/', include('apps.institutions.urls')),

    # Platform Super Admin Console (Phase 6 — strictly super_admin, zero silent impersonation)
    path('platform/', include(__import__('apps.institutions.urls', fromlist=['platform_urlpatterns']).platform_urlpatterns)),

    # Authentication
    path('auth/', include('apps.authentication.urls')),

    # User Management
    path('users/', include('apps.users.urls')),

    # Students
    path('students/', include('apps.students.urls')),

    # Courses
    path('courses/', include('apps.courses.urls')),

    # Timetables
    path('timetables/', include('apps.timetables.urls')),

    # Camera Sources
    path('cameras/', include('apps.cameras.urls')),

    # Attendance Sessions
    path('sessions/', include('apps.sessions.urls')),

    # Attendance Records & Approval
    path('attendance/', include('apps.attendance.urls')),

    # Face Embeddings
    path('embeddings/', include('apps.embeddings.urls')),

    # Recognition logs & unknown faces
    path('recognition/', include('apps.recognition.urls')),

    # Notifications
    path('notifications/', include('apps.notifications.urls')),

    # Integration (School System)
    path('integration/', include('apps.integration.urls')),

    # Academic & Canonical Sync Hub (Phase 3)
    path('academics/', include('apps.integration.academic_urls')),

    # Student APIs (consumed by existing school portal)
    path('student/', include('apps.student_api.urls')),

    # Admin Monitoring
    path('admin-monitor/', include('apps.audit.urls')),

    # Reporting
    path('reporting/', include('apps.reporting.urls')),

    # Public policy documents (no auth) — Phase C7
    path('public/consent-policy/', __import__('apps.embeddings.c7_views', fromlist=['PublicConsentPolicyView']).PublicConsentPolicyView.as_view(), name='public-consent-policy'),
    path('public/dpa/', __import__('apps.embeddings.c7_views', fromlist=['PublicDPAView']).PublicDPAView.as_view(), name='public-dpa'),

    # Health Check
    path('health/', include('facetrack.health')),
]

urlpatterns = [
    path('django-admin/', admin.site.urls),

    # Simulated SMS (demo/development only — served in-process)
    path('sms/', include('simulated_sms.sms_api.urls')),

    # API v1
    path('api/v1/', include(api_v1_patterns)),

    # API Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    try:
        import debug_toolbar
        urlpatterns = [path('__debug__/', include(debug_toolbar.urls))] + urlpatterns
    except ImportError:
        pass
