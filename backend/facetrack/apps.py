"""
Facetrack core AppConfig & Django system check registration.
"""
import os
from django.apps import AppConfig
from django.conf import settings
from django.core.checks import Tags, Warning, register


@register(Tags.security)
def check_production_security_settings(app_configs, **kwargs):
    """
    Surface production configuration errors during ``manage.py check --deploy``.
    Silent when ``DEBUG=True`` (local development).
    """
    if settings.DEBUG:
        return []
    from facetrack.production_checks import validate_production_settings
    errors = validate_production_settings(settings_obj=settings)
    return [
        Warning(
            msg,
            hint='Set the required production environment variables with valid non-placeholder values.',
            id='facetrack.production.E001',
        )
        for msg in errors
    ]


class FacetrackConfig(AppConfig):
    name = 'facetrack'
    verbose_name = 'FaceTrack Core'

    def ready(self):
        # Skip during Django's test runner setup when running under development settings.
        if not settings.DEBUG and os.environ.get('FACETRACK_SKIP_STARTUP_CHECK') != '1':
            from facetrack.production_checks import enforce_production_settings
            enforce_production_settings(settings_obj=settings)
