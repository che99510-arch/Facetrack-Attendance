"""
FaceTrack Development Settings
"""
from .base import *

DEBUG = True

ALLOWED_HOSTS = ['*']

# Development email backend
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# Disable rate limiting in development
RATELIMIT_ENABLE = False

# Dev-only biometric encryption key — NEVER use in production.
# Generate a real key: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
if not BIOMETRIC_ENCRYPTION_KEY:
    BIOMETRIC_ENCRYPTION_KEY = 'dev-only-fernet-replace-in-prod===='  # replaced below
    from cryptography.fernet import Fernet
    BIOMETRIC_ENCRYPTION_KEY = Fernet.generate_key().decode()

# Django Debug Toolbar (optional — installed when needed)
try:
    import debug_toolbar  # noqa: F401
    INSTALLED_APPS += ['debug_toolbar']
    MIDDLEWARE += ['debug_toolbar.middleware.DebugToolbarMiddleware']
    INTERNAL_IPS = ['127.0.0.1']
except ImportError:
    pass
