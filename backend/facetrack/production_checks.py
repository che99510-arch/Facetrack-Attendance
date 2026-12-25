"""
Fail-fast production startup validation (DJANGO_DEBUG=False / production settings).

Verifies required secrets, cryptographic key formats, and critical production
invariants at startup without ever logging or embedding secret values in error
messages.

SQLite/PostgreSQL parity & Render deployment note:
- Locally (without Render), ``DATABASE_URL`` may be left unset to use SQLite.
- When ``DATABASE_URL`` is configured (e.g. Render Postgres ``postgres://...`` or
  ``postgresql://...?sslmode=require``), its format and non-placeholder credentials
  are strictly verified without exposing credentials.
- When running on Render (``RENDER`` env var is set), ``DATABASE_URL`` is required
  and console/dummy email backends are rejected.
"""
from __future__ import annotations

import base64
import binascii
import logging
import os
from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger('facetrack')

# Known development / template placeholder values that must never pass in production.
_PLACEHOLDER_SUBSTRINGS = (
    'change-in-production',
    'your-very-secret',
    'your-fernet-key',
    'your-email@',
    'your-app-password',
    'your-school-api-key',
    'dev-only-',
    'replace-in-prod',
    'replace-me',
    'change-me',
    'changeme',
    'insecure',
    'django-insecure',
)

_PLACEHOLDER_EXACT = {
    'secret',
    'password',
    'pass',
    'facetrack_pass',
    'your-secret-key',
    'your-fernet-key-here',
    'dev-only-fernet-replace-in-prod====',
    'your-very-secret-key-change-in-production',
    'your-school-api-key',
    'your-email@gmail.com',
    'your-app-password',
    'your-password',
}

VALID_RECEIPT_ALGORITHMS = ('Ed25519', 'HMAC-SHA256')
VALID_SCHOOL_ADAPTERS = ('rest', 'simulated', 'mock')
INSECURE_EMAIL_BACKENDS = (
    'django.core.mail.backends.console.EmailBackend',
    'django.core.mail.backends.dummy.EmailBackend',
)
SMTP_EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
ESP_EMAIL_BACKEND = 'facetrack.email_backend.ESPEmailBackend'
VALID_EMAIL_PROVIDERS = ('resend', 'brevo')
MIN_SECRET_KEY_LENGTH = 32
MIN_HMAC_SECRET_LENGTH = 32


def _is_placeholder(value: str | None) -> bool:
    if not value:
        return True
    cleaned = str(value).strip().lower()
    if not cleaned:
        return True
    if cleaned in _PLACEHOLDER_EXACT:
        return True
    return any(tok in cleaned for tok in _PLACEHOLDER_SUBSTRINGS)


def _parse_bool_env(raw) -> bool:
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return False
    return str(raw).strip().lower() in ('1', 'true', 'yes', 'on')


def _is_valid_http_url(url: str | None) -> bool:
    if not url or not isinstance(url, str):
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in ('http', 'https') and bool(parsed.netloc)


def _validate_fernet_key(raw_key: str | None) -> str | None:
    """Return a safe error reason if ``raw_key`` is invalid, else None. Never echoes key."""
    if not raw_key or not str(raw_key).strip():
        return (
            'BIOMETRIC_ENCRYPTION_KEY must be set in production '
            '(generate via: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())").'
        )
    cleaned = str(raw_key).strip()
    if _is_placeholder(cleaned):
        return 'BIOMETRIC_ENCRYPTION_KEY must not use a development or placeholder value.'

    from cryptography.fernet import Fernet
    try:
        key_bytes = cleaned.encode('utf-8')
        decoded = base64.urlsafe_b64decode(key_bytes)
        if len(decoded) != 32:
            return 'BIOMETRIC_ENCRYPTION_KEY must decode to exactly 32 bytes (url-safe base64 Fernet key).'
        Fernet(key_bytes)
    except (ValueError, TypeError, binascii.Error):
        return 'BIOMETRIC_ENCRYPTION_KEY is not a valid Fernet key (expected 32 url-safe base64-encoded bytes).'
    return None


def _validate_ed25519_private_key(raw_key: str | None) -> str | None:
    """Validate Ed25519 private key format (PEM or 32-byte base64 seed). Never echoes key."""
    if not raw_key or not str(raw_key).strip():
        return (
            'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM must be set in production when '
            'FACETRACK_RECEIPT_SIGNING_ALGORITHM is Ed25519 (PEM private key or 32-byte base64 seed).'
        )
    cleaned = str(raw_key).strip()
    if _is_placeholder(cleaned):
        return 'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM must not use a placeholder value.'

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    if 'BEGIN' in cleaned:
        pem_text = cleaned.replace('\\n', '\n')
        try:
            loaded = serialization.load_pem_private_key(pem_text.encode('utf-8'), password=None)
        except Exception:
            return (
                'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM could not be parsed as an unencrypted '
                'PEM private key (supports literal or "\\n"-escaped newlines).'
            )
        if not isinstance(loaded, Ed25519PrivateKey):
            return 'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM must be an Ed25519 private key (not RSA/ECDSA/other).'
        return None

    # Otherwise validate as raw base64-encoded 32-byte Ed25519 seed
    try:
        seed = base64.b64decode(cleaned.encode('ascii'), validate=True)
    except (ValueError, binascii.Error, UnicodeEncodeError):
        return (
            'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM must be either an Ed25519 PEM private key '
            'or a valid base64-encoded 32-byte seed.'
        )
    if len(seed) != 32:
        return (
            'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM decoded base64 seed must be exactly 32 bytes '
            f'(got {len(seed)} bytes).'
        )
    try:
        Ed25519PrivateKey.from_private_bytes(seed)
    except Exception:
        return 'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM could not initialize an Ed25519PrivateKey.'
    return None


def _validate_database_url(db_url: str) -> str | None:
    """Validate DATABASE_URL syntax & reject placeholder creds without leaking URL/password."""
    cleaned = (db_url or '').strip()
    if not cleaned:
        return None
    if _is_placeholder(cleaned):
        return 'DATABASE_URL must not use development or placeholder credentials.'

    parsed = urlparse(cleaned)
    if not parsed.scheme or (parsed.scheme != 'sqlite' and not parsed.netloc):
        return 'DATABASE_URL is malformed (expected scheme://user:pass@host:port/dbname).'
    if parsed.password and _is_placeholder(parsed.password):
        return 'DATABASE_URL contains a placeholder password.'
    if parsed.scheme.startswith('postgres') and (parsed.hostname in ('postgres', 'localhost') and parsed.password == 'facetrack_pass'):
        return 'DATABASE_URL contains default development placeholder credentials.'

    try:
        import dj_database_url
        cfg = dj_database_url.parse(cleaned, conn_max_age=60)
        engine = cfg.get('ENGINE', '')
        if engine not in ('django.db.backends.postgresql', 'django.db.backends.sqlite3'):
            return f'DATABASE_URL resolved to unsupported database engine "{engine}".'
    except Exception:
        return 'DATABASE_URL could not be parsed by dj-database-url.'
    return None


def _validate_redis_url(redis_url: str) -> str | None:
    """Validate Redis URL syntax without logging credentials."""
    cleaned = (redis_url or '').strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in ('redis', 'rediss') or not parsed.hostname:
        return 'REDIS_URL must be a valid redis:// or rediss:// URL.'
    if parsed.password and _is_placeholder(parsed.password):
        return 'REDIS_URL contains a placeholder password.'
    return None


def _get_setting(settings_obj, name: str, default=None):
    if settings_obj is None:
        from django.conf import settings as django_settings
        return getattr(django_settings, name, default)
    if isinstance(settings_obj, dict):
        return settings_obj.get(name, default)
    return getattr(settings_obj, name, default)


def validate_production_settings(settings_obj=None, env=None) -> list[str]:
    """
    Validate production security, cryptographic keys, database, and email config.

    Returns a list of human-readable, secret-free error descriptions. Empty list
    means all production checks passed.
    """
    env_map = os.environ if env is None else env
    errors: list[str] = []
    on_render = _parse_bool_env(env_map.get('RENDER'))
    settings_module = str(env_map.get('DJANGO_SETTINGS_MODULE', '') or '')
    is_strict_production_settings = settings_module == 'facetrack.settings.production'

    # 1. SECRET_KEY
    secret_key = _get_setting(settings_obj, 'SECRET_KEY', '')
    if not secret_key or not str(secret_key).strip():
        errors.append('SECRET_KEY must be set in production.')
    elif _is_placeholder(secret_key):
        errors.append('SECRET_KEY must not use a development or placeholder value.')
    elif len(str(secret_key).strip()) < MIN_SECRET_KEY_LENGTH:
        errors.append(f'SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters long.')

    # 2. BIOMETRIC_ENCRYPTION_KEY (Fernet — used for embeddings, TOTP MFA, and SMS secrets)
    fernet_key = _get_setting(settings_obj, 'BIOMETRIC_ENCRYPTION_KEY', '')
    fernet_err = _validate_fernet_key(fernet_key)
    if fernet_err:
        errors.append(fernet_err)

    # 3. Session receipt signing algorithm & key formats (Ed25519 / HMAC-SHA256)
    raw_alg = str(_get_setting(settings_obj, 'FACETRACK_RECEIPT_SIGNING_ALGORITHM', 'Ed25519') or 'Ed25519').strip()
    alg_norm = None
    for supported in VALID_RECEIPT_ALGORITHMS:
        if raw_alg.lower() == supported.lower():
            alg_norm = supported
            break
    if alg_norm is None:
        errors.append(
            f'FACETRACK_RECEIPT_SIGNING_ALGORITHM must be one of {VALID_RECEIPT_ALGORITHMS} '
            f'(got "{raw_alg}").'
        )

    ed25519_pem = _get_setting(settings_obj, 'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM', '')
    hmac_secret = _get_setting(settings_obj, 'FACETRACK_RECEIPT_HMAC_SECRET', '')

    if alg_norm == 'Ed25519':
        ed_err = _validate_ed25519_private_key(ed25519_pem)
        if ed_err:
            errors.append(ed_err)
    elif ed25519_pem and str(ed25519_pem).strip():
        # Validate format whenever explicitly configured, even if HMAC is active
        ed_err = _validate_ed25519_private_key(ed25519_pem)
        if ed_err:
            errors.append(ed_err)

    if alg_norm == 'HMAC-SHA256':
        if not hmac_secret or not str(hmac_secret).strip():
            errors.append(
                'FACETRACK_RECEIPT_HMAC_SECRET must be set in production when '
                'FACETRACK_RECEIPT_SIGNING_ALGORITHM is HMAC-SHA256.'
            )
        elif _is_placeholder(hmac_secret):
            errors.append('FACETRACK_RECEIPT_HMAC_SECRET must not use a placeholder value.')
        elif len(str(hmac_secret).strip()) < MIN_HMAC_SECRET_LENGTH:
            errors.append(
                f'FACETRACK_RECEIPT_HMAC_SECRET must be at least {MIN_HMAC_SECRET_LENGTH} characters long.'
            )
    elif hmac_secret and str(hmac_secret).strip():
        if _is_placeholder(hmac_secret):
            errors.append('FACETRACK_RECEIPT_HMAC_SECRET must not use a placeholder value.')
        elif len(str(hmac_secret).strip()) < MIN_HMAC_SECRET_LENGTH:
            errors.append(
                f'FACETRACK_RECEIPT_HMAC_SECRET must be at least {MIN_HMAC_SECRET_LENGTH} characters long.'
            )

    # 4. DATABASE_URL (Render provides Postgres automatically; local dev without Postgres may use SQLite)
    db_url = _get_setting(settings_obj, 'DATABASE_URL', '')
    if db_url and str(db_url).strip():
        db_err = _validate_database_url(str(db_url))
        if db_err:
            errors.append(db_err)
    elif on_render:
        errors.append(
            'DATABASE_URL must be set when deploying on Render '
            '(bind a Render PostgreSQL instance to inject DATABASE_URL automatically).'
        )

    # 5. REDIS_URL / REDIS_TLS_URL (optional locally; validated when configured)
    redis_url = _get_setting(settings_obj, 'REDIS_URL', '') or env_map.get('REDIS_TLS_URL', '')
    if redis_url and str(redis_url).strip():
        redis_err = _validate_redis_url(str(redis_url))
        if redis_err:
            errors.append(redis_err)

    # 6. ALLOWED_HOSTS & CORS_ALLOWED_ORIGINS & FRONTEND_URL
    allowed_hosts = _get_setting(settings_obj, 'ALLOWED_HOSTS', [])
    if isinstance(allowed_hosts, str):
        allowed_hosts = [h.strip() for h in allowed_hosts.split(',') if h.strip()]
    if not allowed_hosts:
        errors.append('ALLOWED_HOSTS must define at least one host in production.')
    elif any(h == '*' for h in allowed_hosts):
        errors.append("ALLOWED_HOSTS must not contain '*' when DJANGO_DEBUG=False.")

    cors_origins = _get_setting(settings_obj, 'CORS_ALLOWED_ORIGINS', [])
    if isinstance(cors_origins, str):
        cors_origins = [o.strip() for o in cors_origins.split(',') if o.strip()]
    for origin in cors_origins or []:
        if origin == '*':
            errors.append("CORS_ALLOWED_ORIGINS must not contain '*' when credentials are allowed.")
            break
        if not _is_valid_http_url(origin):
            errors.append('CORS_ALLOWED_ORIGINS contains an invalid origin URL (expected http:// or https://).')
            break

    frontend_url = _get_setting(settings_obj, 'FRONTEND_URL', '')
    if frontend_url and str(frontend_url).strip() and not _is_valid_http_url(str(frontend_url)):
        errors.append('FRONTEND_URL must be a valid http:// or https:// URL.')

    # 7. Email configuration (SMTP backend active in production.py)
    email_backend = str(_get_setting(settings_obj, 'EMAIL_BACKEND', '') or '').strip()
    if email_backend == SMTP_EMAIL_BACKEND:
        email_host = str(_get_setting(settings_obj, 'EMAIL_HOST', '') or '').strip()
        if not email_host or _is_placeholder(email_host):
            errors.append('EMAIL_HOST must be configured with a real SMTP host in production.')

        email_port = _get_setting(settings_obj, 'EMAIL_PORT', None)
        try:
            port_int = int(email_port)
            if not (1 <= port_int <= 65535):
                errors.append('EMAIL_PORT must be an integer between 1 and 65535.')
        except (TypeError, ValueError):
            errors.append('EMAIL_PORT must be an integer between 1 and 65535.')

        use_tls = bool(_get_setting(settings_obj, 'EMAIL_USE_TLS', True))
        use_ssl = bool(_get_setting(settings_obj, 'EMAIL_USE_SSL', False))
        if use_tls and use_ssl:
            errors.append('EMAIL_USE_TLS and EMAIL_USE_SSL cannot both be enabled simultaneously.')

        email_user = str(_get_setting(settings_obj, 'EMAIL_HOST_USER', '') or '').strip()
        email_pass = str(_get_setting(settings_obj, 'EMAIL_HOST_PASSWORD', '') or '').strip()
        if not email_user or _is_placeholder(email_user):
            errors.append('EMAIL_HOST_USER must be configured with non-placeholder SMTP credentials in production.')
        if not email_pass or _is_placeholder(email_pass):
            errors.append('EMAIL_HOST_PASSWORD must be configured with non-placeholder SMTP credentials in production.')
    elif email_backend == ESP_EMAIL_BACKEND:
        esp_key = str(_get_setting(settings_obj, 'FACETRACK_EMAIL_API_KEY', '') or '').strip()
        if not esp_key or _is_placeholder(esp_key):
            errors.append('FACETRACK_EMAIL_API_KEY must be configured with a real ESP API key in production.')
        esp_provider = str(_get_setting(settings_obj, 'FACETRACK_EMAIL_PROVIDER', '') or '').strip().lower()
        if esp_provider not in VALID_EMAIL_PROVIDERS:
            errors.append("FACETRACK_EMAIL_PROVIDER must be 'resend' or 'brevo' in production.")
    elif email_backend in INSECURE_EMAIL_BACKENDS and (on_render or is_strict_production_settings):
        errors.append(
            f'EMAIL_BACKEND "{email_backend}" cannot be used in production/Render for verification '
            'and password-reset emails; configure django.core.mail.backends.smtp.EmailBackend '
            'with valid SMTP credentials, or facetrack.email_backend.ESPEmailBackend with an '
            'ESP API key.'
        )
    elif not email_backend:
        errors.append('EMAIL_BACKEND must be configured in production.')

    # 8. School system connector configuration (when configured to REST)
    sms_adapter = str(_get_setting(settings_obj, 'SCHOOL_SYSTEM_ADAPTER', 'mock') or 'mock').strip().lower()
    if sms_adapter not in VALID_SCHOOL_ADAPTERS:
        errors.append(f'SCHOOL_SYSTEM_ADAPTER must be one of {VALID_SCHOOL_ADAPTERS} (got "{sms_adapter}").')
    elif sms_adapter == 'rest':
        sms_url = str(_get_setting(settings_obj, 'SCHOOL_SYSTEM_BASE_URL', '') or '').strip()
        sms_key = str(_get_setting(settings_obj, 'SCHOOL_SYSTEM_API_KEY', '') or '').strip()
        if not _is_valid_http_url(sms_url):
            errors.append('SCHOOL_SYSTEM_BASE_URL must be a valid http:// or https:// URL when SCHOOL_SYSTEM_ADAPTER=rest.')
        if not sms_key or _is_placeholder(sms_key):
            errors.append('SCHOOL_SYSTEM_API_KEY must be set with a non-placeholder value when SCHOOL_SYSTEM_ADAPTER=rest.')
        sms_auth = str(_get_setting(settings_obj, 'SCHOOL_SYSTEM_AUTH_SCHEME', 'bearer') or 'bearer').strip().lower()
        if sms_auth not in ('bearer', 'api_key', 'basic'):
            errors.append(f'SCHOOL_SYSTEM_AUTH_SCHEME must be one of bearer, api_key, basic (got "{sms_auth}").')
        elif sms_auth == 'basic':
            sms_user = str(_get_setting(settings_obj, 'SCHOOL_SYSTEM_USERNAME', '') or '').strip()
            if not sms_user:
                errors.append('SCHOOL_SYSTEM_USERNAME must be set when SCHOOL_SYSTEM_AUTH_SCHEME=basic.')

    # 9. Optional Sentry DSN format check (never echo DSN)
    sentry_dsn = str(_get_setting(settings_obj, 'SENTRY_DSN', '') or env_map.get('SENTRY_DSN', '') or '').strip()
    if sentry_dsn:
        parsed_dsn = urlparse(sentry_dsn)
        if parsed_dsn.scheme not in ('http', 'https') or '@' not in parsed_dsn.netloc:
            errors.append('SENTRY_DSN is set but does not match a valid Sentry DSN URL format.')

    return errors


def enforce_production_settings(settings_obj=None, env=None) -> None:
    """
    Fail fast with ``ImproperlyConfigured`` when production settings are invalid.

    Never logs or includes secret values in the exception message or log output.
    """
    errors = validate_production_settings(settings_obj=settings_obj, env=env)
    if not errors:
        return

    summary_lines = [f'  - {msg}' for msg in errors]
    message = (
        'FaceTrack production startup aborted (DJANGO_DEBUG=False) due to invalid or '
        'missing security configuration (secret values are never logged):\n'
        + '\n'.join(summary_lines)
    )
    logger.error('Production startup check failed (%d issue(s)); refusing to start.', len(errors))
    raise ImproperlyConfigured(message)
