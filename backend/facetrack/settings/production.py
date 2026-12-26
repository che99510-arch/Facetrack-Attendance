"""
FaceTrack Production Settings
"""
from decouple import config
from .base import *

DEBUG = False

# Security
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_SSL_REDIRECT = True
# Render (and any TLS-terminating proxy) forwards plain HTTP to the container
# with X-Forwarded-Proto: https. Without this Django 301-redirects every
# request — including CORS preflights, which browsers reject outright.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
X_FRAME_OPTIONS = 'DENY'

# Email — defaults to Django's SMTP backend in production (no ESP HTTP adapter
# is installed). Honors an explicit EMAIL_BACKEND env override if supplied.
EMAIL_BACKEND = config(
    'EMAIL_BACKEND',
    default='django.core.mail.backends.smtp.EmailBackend',
)

# Optional Sentry DSN (validated by production_checks before init)
SENTRY_DSN = config('SENTRY_DSN', default='').strip()

# Fail-fast production startup validation (verifies required secrets and key
# formats immediately on import without ever logging secret values).
from facetrack.production_checks import enforce_production_settings  # noqa: E402
enforce_production_settings(globals())

# Sentry (optional — only initializes when SENTRY_DSN is set and the SDK is installed)
if SENTRY_DSN:
    try:
        import sentry_sdk
        from sentry_sdk.integrations.django import DjangoIntegration
        from sentry_sdk.integrations.celery import CeleryIntegration
        sentry_sdk.init(
            dsn=SENTRY_DSN,
            integrations=[DjangoIntegration(), CeleryIntegration()],
            traces_sample_rate=0.1,
            send_default_pii=False,
        )
    except ImportError:
        pass
