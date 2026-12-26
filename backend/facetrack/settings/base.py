"""
FaceTrack Base Settings
"""
import os
from pathlib import Path
from datetime import timedelta
from decouple import config
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Ensure runtime directories exist (logs, media) — required on a fresh checkout
for _runtime_dir in ('logs', 'media', 'media/students', 'media/snapshots', 'staticfiles'):
    (BASE_DIR / _runtime_dir).mkdir(parents=True, exist_ok=True)

SECRET_KEY = config('SECRET_KEY', default='facetrack-dev-only-secret-key-change-in-production-0001')

# Support both DJANGO_DEBUG (Render / standard Django deployment) and DEBUG (.env.example).
# DJANGO_DEBUG takes precedence when explicitly set.
_django_debug_env = config('DJANGO_DEBUG', default=None)
if _django_debug_env is not None:
    DEBUG = str(_django_debug_env).strip().lower() in ('1', 'true', 'yes', 'on')
else:
    DEBUG = config('DEBUG', default=False, cast=bool)

ALLOWED_HOSTS = [
    h.strip()
    for h in config('ALLOWED_HOSTS', default='localhost,127.0.0.1').split(',')
    if h.strip()
]

# Application definition
DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'facetrack.apps.FacetrackConfig',
]

THIRD_PARTY_APPS = [
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'django_filters',
    'channels',
    'django_celery_beat',
    'django_celery_results',
    'drf_spectacular',
]

LOCAL_APPS = [
    'apps.institutions',
    'apps.authentication',
    'apps.users',
    'apps.students',
    'apps.courses',
    'apps.timetables',
    'apps.cameras',
    'apps.sessions',
    'apps.attendance',
    'apps.recognition',
    'apps.embeddings',
    'apps.notifications',
    'apps.integration',
    'apps.audit',
    'apps.student_api',
    'apps.reporting',
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'apps.audit.middleware.AuditLogMiddleware',
]

ROOT_URLCONF = 'facetrack.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'facetrack.wsgi.application'
ASGI_APPLICATION = 'facetrack.asgi.application'

# Database
# Render / Production: Render automatically injects DATABASE_URL (postgres:// or postgresql://...?sslmode=require).
# Local development (no Docker/PostgreSQL needed): leave DATABASE_URL unset to use SQLite (db.sqlite3).
DATABASE_URL = config('DATABASE_URL', default='').strip()

if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.parse(DATABASE_URL, conn_max_age=60, conn_health_checks=True),
    }
else:
    DATABASES = {
        'default': {
            **dj_database_url.parse(f'sqlite:///{BASE_DIR / "db.sqlite3"}'),
            # SQLite tuning for local development (spec §8):
            # WAL journal, NORMAL synchronous mode, foreign key enforcement,
            # generous busy timeout. Pragmas are applied via signal receiver
            # (init_command/transaction_mode require Django 5.1+).
            'CONN_MAX_AGE': 0,
            'OPTIONS': {
                'timeout': 30,
            },
        },
    }

# Cache & Channel Layers
# Redis is used when REDIS_URL (or REDIS_TLS_URL) is set. Without it, the
# platform runs in local mode: in-process cache, in-memory channel layer, and
# eager (inline) Celery execution — so a laptop with no Redis can run cleanly.
REDIS_URL = (config('REDIS_URL', default='') or config('REDIS_TLS_URL', default='')).strip()
USE_REDIS = bool(REDIS_URL)

# Platform observability: platform health flags backups older than this.
BACKUP_MAX_AGE_HOURS = config('BACKUP_MAX_AGE_HOURS', default=24, cast=int)

if USE_REDIS:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': REDIS_URL,
            'KEY_PREFIX': 'facetrack',
            'TIMEOUT': 300,
        }
    }
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {
                'hosts': [REDIS_URL],
                'capacity': 1500,
                'expiry': 10,
            },
        }
    }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'facetrack-local',
        }
    }
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels.layers.InMemoryChannelLayer',
        }
    }

# Auth
AUTH_USER_MODEL = 'users.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# JWT
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=config('JWT_ACCESS_MINUTES', default=60, cast=int)),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=config('JWT_REFRESH_DAYS', default=7, cast=int)),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
    'ALGORITHM': 'HS256',
    'AUTH_HEADER_TYPES': ('Bearer',),
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
}

# DRF
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'apps.authentication.authentication.FaceTrackJWTAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'facetrack.renderers.FaceTrackJSONRenderer',
    ],
    'DEFAULT_PAGINATION_CLASS': 'facetrack.pagination.StandardResultsPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'EXCEPTION_HANDLER': 'facetrack.exceptions.custom_exception_handler',
    # ── Rate limiting (Stage 3) ────────────────────────────────────────────
    # Scoped throttles are applied per-view via ``throttle_scope``. Anon and
    # user rates are per-scope so one hot endpoint cannot exhaust another.
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.ScopedRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'login': config('THROTTLE_LOGIN', default='20/min'),
        'password_reset': config('THROTTLE_PASSWORD_RESET', default='10/min'),
        'register': config('THROTTLE_REGISTER', default='10/min'),
        'verify': config('THROTTLE_VERIFY', default='30/min'),
        'mfa': config('THROTTLE_MFA', default='15/min'),
        'invitation': config('THROTTLE_INVITATION', default='30/min'),
    },
}

# Password reset tokens
PASSWORD_RESET_TTL_MINUTES = config('PASSWORD_RESET_TTL_MINUTES', default=60, cast=int)
PASSWORD_RESET_COOLDOWN_SECONDS = config('PASSWORD_RESET_COOLDOWN_SECONDS', default=60, cast=int)

# Stage 3: recent-authentication step-up window for sensitive credential
# operations (API key / webhook secret rotation, MFA enrolment).
STEP_UP_MAX_AGE_SECONDS = config('STEP_UP_MAX_AGE_SECONDS', default=900, cast=int)

# API Docs
SPECTACULAR_SETTINGS = {
    'TITLE': 'FaceTrack Attendance System API',
    'DESCRIPTION': 'Enterprise Face Recognition Attendance Management System',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
}

# Celery
CELERY_BROKER_URL = config('CELERY_BROKER_URL', default='').strip() or REDIS_URL or 'memory://'
CELERY_RESULT_BACKEND = 'django-db'
CELERY_CACHE_BACKEND = 'django-cache'
if not USE_REDIS:
    # Local mode: run tasks synchronously in-process (no broker/worker needed).
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'UTC'
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_ACKS_LATE = True

CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'

# Static beat schedule (apps/recognition/beat_schedule.py).
from apps.recognition.beat_schedule import BEAT_SCHEDULE  # noqa: E402
CELERY_BEAT_SCHEDULE = BEAT_SCHEDULE

# Queues
CELERY_TASK_QUEUES = {
    'recognition': {'exchange': 'recognition', 'routing_key': 'recognition'},
    'sync': {'exchange': 'sync', 'routing_key': 'sync'},
    'notifications': {'exchange': 'notifications', 'routing_key': 'notifications'},
    'retention': {'exchange': 'retention', 'routing_key': 'retention'},
    'default': {'exchange': 'default', 'routing_key': 'default'},
}
CELERY_TASK_DEFAULT_QUEUE = 'default'

# File Storage
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

# Face Recognition Settings
# Thresholds are on the cosine similarity scale (0–1) for InsightFace ArcFace.
# These are global defaults; per-institution values live in AttendancePolicy.
#   ≥ HIGH  → auto-accept
#   ≥ LOW   → pending lecturer verification
#   < LOW   → unknown face
FACE_RECOGNITION = {
    'HIGH_CONFIDENCE_THRESHOLD': config('HIGH_CONFIDENCE_THRESHOLD', default=0.50, cast=float),
    'LOW_CONFIDENCE_THRESHOLD': config('LOW_CONFIDENCE_THRESHOLD', default=0.35, cast=float),
    'FRAME_CAPTURE_INTERVAL': config('FRAME_CAPTURE_INTERVAL', default=2, cast=int),
    'MAX_FRAME_WIDTH': config('MAX_FRAME_WIDTH', default=640, cast=int),
    'MAX_FRAME_HEIGHT': config('MAX_FRAME_HEIGHT', default=640, cast=int),
    # InsightFace model pack. buffalo_l (default) is the most accurate CPU pack;
    # buffalo_s is smaller/faster if a memory-constrained host (e.g. Render
    # free, 512MB) struggles to load buffalo_l.
    'EMBEDDING_MODEL': config('FACE_MODEL_PACK', default='buffalo_l'),
    # Backend selector (env FACE_ENGINE_BACKEND). 'insightface' (default) loads
    # the real buffalo pack (512-D, needs ~2GB RAM at load). 'opencv' uses
    # YuNet+SFace (128-D, ~39MB, fits 512MB hosts — the free-tier backend).
    # 'stub' returns deterministic synthetic embeddings for E2E/CI where no
    # model can be downloaded. The stub refuses to initialise unless DEBUG is
    # True — it can never run in prod. Templates are NOT interchangeable
    # between backends: switching backends requires retraining.
    'ENGINE_BACKEND': config('FACE_ENGINE_BACKEND', default='insightface'),
    # Local cache for downloaded recognition models (the OpenCV backend uses
    # this dir; InsightFace uses ~/.insightface). Ephemeral on hosts without
    # a persistent disk — the OpenCV pack re-downloads in seconds.
    'MODEL_DIR': config('FACE_MODEL_DIR', default='~/.facetrack_models'),
    # Mirror overrides for air-gapped deployments (default: OpenCV model zoo).
    'OPENCV_YUNET_URL': config('FACE_OPENCV_YUNET_URL', default=''),
    'OPENCV_SFACE_URL': config('FACE_OPENCV_SFACE_URL', default=''),
    'EMBEDDING_DIM': 512,  # ArcFace R100 dim; active dim is engine.get_embedding_dim()
    'RECOGNITION_TOLERANCE': 0.35,           # kept for reference; use LOW_CONFIDENCE_THRESHOLD
    'EMBEDDING_CACHE_TTL': 3600,
    'MAX_PHOTOS_PER_STUDENT': 10,
}

# Biometric & connector encryption key (Fernet symmetric key, url-safe base64 32 bytes).
# Used by: embeddings/models.py (face templates), authentication/mfa.py (TOTP secrets),
# and integration/models.py (encrypted SMS API keys & webhook secrets).
# Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# REQUIRED in production (DJANGO_DEBUG=False). A dev-only fallback is set in development.py.
BIOMETRIC_ENCRYPTION_KEY = config('BIOMETRIC_ENCRYPTION_KEY', default='')

# ── Session Attendance Receipt Cryptographic Signing (Ed25519 / HMAC-SHA256) ───
# Ed25519 private key: PEM private key (supports literal or "\n"-escaped newlines on Render)
# OR raw base64-encoded 32-byte seed.
# Generate PEM:
#   python -c "from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; from cryptography.hazmat.primitives import serialization; k=Ed25519PrivateKey.generate(); print(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())"
FACETRACK_RECEIPT_SIGNING_ALGORITHM = config('FACETRACK_RECEIPT_SIGNING_ALGORITHM', default='Ed25519')
FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM = config('FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM', default='')
FACETRACK_RECEIPT_HMAC_SECRET = config('FACETRACK_RECEIPT_HMAC_SECRET', default='')

# ── URLs ───────────────────────────────────────────────────────────────────────
FRONTEND_URL = config('FRONTEND_URL', default='http://localhost:3000').strip().rstrip('/')

# ── Email ──────────────────────────────────────────────────────────────────────
# Default backend: console in development.py, SMTP in production.py.
# To use Gmail in dev, set EMAIL_HOST_USER and EMAIL_HOST_PASSWORD in .env
# and set EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend.
EMAIL_BACKEND = config(
    'EMAIL_BACKEND',
    default='django.core.mail.backends.console.EmailBackend',
)
EMAIL_HOST = config('EMAIL_HOST', default='smtp.gmail.com')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)
EMAIL_USE_SSL = config('EMAIL_USE_SSL', default=False, cast=bool)
EMAIL_TIMEOUT = config('EMAIL_TIMEOUT', default=30, cast=int)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
# HTTP email API (ESP) for hosts that block SMTP (e.g. Render Free).
# EMAIL_BACKEND=facetrack.email_backend.ESPEmailBackend
# FACETRACK_EMAIL_PROVIDER=resend|brevo, FACETRACK_EMAIL_API_KEY=re_...
FACETRACK_EMAIL_PROVIDER = config('FACETRACK_EMAIL_PROVIDER', default='resend').lower()
FACETRACK_EMAIL_API_KEY = config('FACETRACK_EMAIL_API_KEY', default='')
DEFAULT_FROM_EMAIL = config(
    'DEFAULT_FROM_EMAIL',
    default='FaceTrack <noreply@facetrack.app>',
)
# Used as reply-to and in templates
FACETRACK_SUPPORT_EMAIL = config('FACETRACK_SUPPORT_EMAIL', default=EMAIL_HOST_USER)

# ── School System Integration (legacy global defaults; per-institution creds live encrypted in DB) ──
SCHOOL_SYSTEM_ADAPTER = config('SCHOOL_SYSTEM_ADAPTER', default='mock')
SCHOOL_SYSTEM_BASE_URL = config('SCHOOL_SYSTEM_BASE_URL', default='')
SCHOOL_SYSTEM_API_KEY = config('SCHOOL_SYSTEM_API_KEY', default='')
SCHOOL_SYSTEM_TIMEOUT = config('SCHOOL_SYSTEM_TIMEOUT', default=30, cast=int)
# Production REST connector options (see docs/SMS_INTEGRATION.md):
# - AUTH_SCHEME: bearer (default) | api_key (custom header) | basic
# - VERIFY_TLS: set False ONLY for on-prem school servers with self-signed certs
SCHOOL_SYSTEM_AUTH_SCHEME = config('SCHOOL_SYSTEM_AUTH_SCHEME', default='bearer')
SCHOOL_SYSTEM_API_KEY_HEADER = config('SCHOOL_SYSTEM_API_KEY_HEADER', default='X-API-Key')
SCHOOL_SYSTEM_USERNAME = config('SCHOOL_SYSTEM_USERNAME', default='')
SCHOOL_SYSTEM_VERIFY_TLS = config('SCHOOL_SYSTEM_VERIFY_TLS', default=True, cast=bool)
SIMULATED_SMS_URL = config('SIMULATED_SMS_URL', default='http://localhost:8001')

# ── Onboarding / Auth Operational Windows ──────────────────────────────────────
VERIFICATION_RESEND_COOLDOWN_SECONDS = config('VERIFICATION_RESEND_COOLDOWN_SECONDS', default=60, cast=int)

# Session Settings
ATTENDANCE_SESSION = {
    'AUTO_CLOSE_MINUTES': config('SESSION_AUTO_CLOSE_MINUTES', default=15, cast=int),
    'EARLY_OPEN_MINUTES': config('SESSION_EARLY_OPEN_MINUTES', default=5, cast=int),
}

# CORS
CORS_ALLOWED_ORIGINS = [
    o.strip()
    for o in config(
        'CORS_ALLOWED_ORIGINS',
        default='http://localhost:3000,http://127.0.0.1:3000'
    ).split(',')
    if o.strip()
]
CORS_ALLOW_CREDENTIALS = True

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = config('TIME_ZONE', default='UTC')
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Logging
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'verbose'},
        'file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': BASE_DIR / 'logs' / 'facetrack.log',
            'maxBytes': 10 * 1024 * 1024,
            'backupCount': 5,
            'formatter': 'verbose',
        },
    },
    'root': {'handlers': ['console', 'file'], 'level': 'INFO'},
    'loggers': {
        'django': {'handlers': ['console', 'file'], 'level': 'WARNING', 'propagate': False},
        'facetrack': {'handlers': ['console', 'file'], 'level': 'DEBUG', 'propagate': False},
        'recognition': {'handlers': ['console', 'file'], 'level': 'DEBUG', 'propagate': False},
    },
}
