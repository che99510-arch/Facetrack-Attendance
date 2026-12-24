"""
FaceTrack Production Settings
"""
from .base import *

DEBUG = False

# Security
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
X_FRAME_OPTIONS = 'DENY'

# Email — override backend for production (SMTP).
# All other settings (host, port, credentials) come from base.py via env vars.
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'

# Sentry (optional — only initializes when SENTRY_DSN is set and the SDK is installed)
try:
    import sentry_sdk
    _dsn = config('SENTRY_DSN', default='')
    if _dsn:
        from sentry_sdk.integrations.django import DjangoIntegration
        from sentry_sdk.integrations.celery import CeleryIntegration
        sentry_sdk.init(
            dsn=_dsn,
            integrations=[DjangoIntegration(), CeleryIntegration()],
            traces_sample_rate=0.1,
            send_default_pii=False,
        )
except ImportError:
    pass
