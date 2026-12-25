"""
FaceTrack Development Settings
"""
from decouple import config
from .base import *

# Honor explicit DJANGO_DEBUG=False (or DEBUG=False) while defaulting to DEBUG=True
# for local development and pytest when neither env var is set.
_explicit_debug = config('DJANGO_DEBUG', default=config('DEBUG', default=None))
if _explicit_debug is None:
    DEBUG = True
else:
    DEBUG = str(_explicit_debug).strip().lower() in ('1', 'true', 'yes', 'on')

if DEBUG:
    ALLOWED_HOSTS = ['*']
    # Default to console email in development unless explicitly overridden via EMAIL_BACKEND.
    _explicit_email_backend = config('EMAIL_BACKEND', default=None)
    if _explicit_email_backend is None:
        EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
else:
    # Explicit DJANGO_DEBUG=False — enforce production host/CORS/SMTP security checks.
    if ALLOWED_HOSTS == ['localhost', '127.0.0.1']:
        ALLOWED_HOSTS = ['localhost', '127.0.0.1']

# Disable rate limiting only when DEBUG=True
if DEBUG:
    RATELIMIT_ENABLE = False

# Dev-only biometric encryption key — NEVER used when DEBUG=False (production check rejects it).
# Generate a real key: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
if DEBUG and not BIOMETRIC_ENCRYPTION_KEY:
    from cryptography.fernet import Fernet
    BIOMETRIC_ENCRYPTION_KEY = Fernet.generate_key().decode()

# Django Debug Toolbar (optional — installed when DEBUG=True and needed)
if DEBUG:
    try:
        import debug_toolbar  # noqa: F401
        INSTALLED_APPS += ['debug_toolbar']
        MIDDLEWARE += ['debug_toolbar.middleware.DebugToolbarMiddleware']
        INTERNAL_IPS = ['127.0.0.1']
    except ImportError:
        pass

if not DEBUG:
    from facetrack.production_checks import enforce_production_settings
    enforce_production_settings(globals())
