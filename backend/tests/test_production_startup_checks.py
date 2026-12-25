"""
Tests for fail-fast production startup validation (DJANGO_DEBUG=False),
env-var wiring (Ed25519/HMAC receipt keys, FRONTEND_URL, EMAIL_USE_SSL),
zero-secret-leak guarantees, and Render/SQLite parity.
"""
import base64
import os
import subprocess
import sys
import types

import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.exceptions import ImproperlyConfigured

from facetrack.production_checks import (
    SMTP_EMAIL_BACKEND,
    enforce_production_settings,
    validate_production_settings,
)


def _gen_ed25519_pem(escaped_newlines: bool = False) -> str:
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode('ascii')
    return pem.replace('\n', '\\n') if escaped_newlines else pem


def _gen_ed25519_b64_seed() -> str:
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return base64.b64encode(raw).decode('ascii')


def _valid_prod_settings(**overrides):
    base = {
        'SECRET_KEY': 'S3cur3Pr0dSecretKeyWithMoreThan32Chars!987654321',
        'DEBUG': False,
        'BIOMETRIC_ENCRYPTION_KEY': Fernet.generate_key().decode('ascii'),
        'FACETRACK_RECEIPT_SIGNING_ALGORITHM': 'Ed25519',
        'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM': _gen_ed25519_pem(),
        'FACETRACK_RECEIPT_HMAC_SECRET': '',
        'DATABASE_URL': '',  # Local SQLite allowed when not on Render
        'REDIS_URL': '',
        'ALLOWED_HOSTS': ['facetrack.onrender.com'],
        'CORS_ALLOWED_ORIGINS': ['https://app.facetrack.edu'],
        'FRONTEND_URL': 'https://app.facetrack.edu',
        'EMAIL_BACKEND': SMTP_EMAIL_BACKEND,
        'EMAIL_HOST': 'smtp.resend.com',
        'EMAIL_PORT': 587,
        'EMAIL_USE_TLS': True,
        'EMAIL_USE_SSL': False,
        'EMAIL_HOST_USER': 'resend',
        'EMAIL_HOST_PASSWORD': 'real-smtp-password-not-placeholder',
        'SCHOOL_SYSTEM_ADAPTER': 'mock',
        'SCHOOL_SYSTEM_BASE_URL': '',
        'SCHOOL_SYSTEM_API_KEY': '',
        'SENTRY_DSN': '',
    }
    base.update(overrides)
    return types.SimpleNamespace(**base)


class TestProductionStartupChecks:

    def test_valid_local_prod_sqlite_config_passes_without_postgres_or_docker(self):
        cfg = _valid_prod_settings(DATABASE_URL='')
        errors = validate_production_settings(
            settings_obj=cfg,
            env={'DJANGO_DEBUG': 'False', 'DJANGO_SETTINGS_MODULE': 'facetrack.settings.production'},
        )
        assert errors == []
        enforce_production_settings(
            settings_obj=cfg,
            env={'DJANGO_DEBUG': 'False', 'DJANGO_SETTINGS_MODULE': 'facetrack.settings.production'},
        )

    def test_valid_render_postgres_and_escaped_ed25519_pem_pass(self):
        cfg = _valid_prod_settings(
            DATABASE_URL='postgresql://ft_user:StrongRenderPass99@dpg-abc123-a.oregon-postgres.render.com/facetrack?sslmode=require',
            FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM=_gen_ed25519_pem(escaped_newlines=True),
            REDIS_URL='rediss://default:StrongRedisPass99@red-abc.render.com:6379',
        )
        errors = validate_production_settings(
            settings_obj=cfg,
            env={
                'DJANGO_DEBUG': 'False',
                'RENDER': 'true',
                'DJANGO_SETTINGS_MODULE': 'facetrack.settings.production',
            },
        )
        assert errors == []

    def test_valid_ed25519_base64_seed_passes(self):
        cfg = _valid_prod_settings(
            FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM=_gen_ed25519_b64_seed(),
        )
        assert validate_production_settings(settings_obj=cfg, env={'DJANGO_DEBUG': 'False'}) == []

    def test_valid_hmac_sha256_receipt_config_passes(self):
        cfg = _valid_prod_settings(
            FACETRACK_RECEIPT_SIGNING_ALGORITHM='HMAC-SHA256',
            FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM='',
            FACETRACK_RECEIPT_HMAC_SECRET='a-very-strong-dedicated-hmac-secret-key-over-32-chars',
        )
        assert validate_production_settings(settings_obj=cfg, env={'DJANGO_DEBUG': 'False'}) == []

    @pytest.mark.parametrize('bad_key,expected_fragment', [
        ('', 'BIOMETRIC_ENCRYPTION_KEY must be set'),
        ('your-fernet-key-here', 'placeholder'),
        ('dev-only-fernet-replace-in-prod====', 'placeholder'),
        ('short-invalid-key', 'valid Fernet key'),
        (base64.urlsafe_b64encode(b'too-short-16bytes').decode('ascii'), 'exactly 32 bytes'),
    ])
    def test_biometric_fernet_key_validation(self, bad_key, expected_fragment):
        cfg = _valid_prod_settings(BIOMETRIC_ENCRYPTION_KEY=bad_key)
        errors = validate_production_settings(settings_obj=cfg, env={'DJANGO_DEBUG': 'False'})
        assert any(expected_fragment in e for e in errors)

    def test_secret_key_rejects_dev_default_and_short_values(self):
        for bad in ('', 'facetrack-dev-only-secret-key-change-in-production-0001', 'your-very-secret-key-change-in-production', 'short-key'):
            cfg = _valid_prod_settings(SECRET_KEY=bad)
            errors = validate_production_settings(settings_obj=cfg, env={'DJANGO_DEBUG': 'False'})
            assert any('SECRET_KEY' in e for e in errors)

    def test_ed25519_key_rejects_missing_malformed_rsa_and_wrong_seed_length(self):
        rsa_pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode('ascii')

        for bad, frag in [
            ('', 'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM must be set'),
            ('-----BEGIN PRIVATE KEY-----\nNOT-VALID-PEM\n-----END PRIVATE KEY-----', 'could not be parsed'),
            (rsa_pem, 'must be an Ed25519 private key'),
            (base64.b64encode(b'only-16-bytes!!!').decode('ascii'), 'exactly 32 bytes'),
        ]:
            cfg = _valid_prod_settings(FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM=bad)
            errors = validate_production_settings(settings_obj=cfg, env={'DJANGO_DEBUG': 'False'})
            assert any(frag in e for e in errors), f'Expected {frag!r} in {errors}'

    def test_hmac_secret_and_algorithm_validation(self):
        cfg_bad_alg = _valid_prod_settings(FACETRACK_RECEIPT_SIGNING_ALGORITHM='RSA')
        assert any('FACETRACK_RECEIPT_SIGNING_ALGORITHM' in e for e in validate_production_settings(cfg_bad_alg, env={}))

        cfg_missing_hmac = _valid_prod_settings(
            FACETRACK_RECEIPT_SIGNING_ALGORITHM='HMAC-SHA256',
            FACETRACK_RECEIPT_HMAC_SECRET='',
        )
        assert any('FACETRACK_RECEIPT_HMAC_SECRET must be set' in e for e in validate_production_settings(cfg_missing_hmac, env={}))

        cfg_short_hmac = _valid_prod_settings(
            FACETRACK_RECEIPT_SIGNING_ALGORITHM='HMAC-SHA256',
            FACETRACK_RECEIPT_HMAC_SECRET='too-short-hmac',
        )
        assert any('at least 32 characters' in e for e in validate_production_settings(cfg_short_hmac, env={}))

    def test_render_requires_database_url_and_rejects_console_email(self):
        cfg_no_db = _valid_prod_settings(DATABASE_URL='')
        errors = validate_production_settings(settings_obj=cfg_no_db, env={'RENDER': 'true'})
        assert any('DATABASE_URL must be set when deploying on Render' in e for e in errors)

        cfg_console_email = _valid_prod_settings(
            EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend',
        )
        errors = validate_production_settings(
            settings_obj=cfg_console_email,
            env={'RENDER': 'true', 'DJANGO_SETTINGS_MODULE': 'facetrack.settings.production'},
        )
        assert any('EMAIL_BACKEND' in e for e in errors)

    def test_smtp_and_network_security_checks(self):
        cfg = _valid_prod_settings(
            EMAIL_HOST_USER='your-email@gmail.com',
            EMAIL_HOST_PASSWORD='',
            EMAIL_USE_TLS=True,
            EMAIL_USE_SSL=True,
            ALLOWED_HOSTS=['*'],
            CORS_ALLOWED_ORIGINS=['*'],
            SCHOOL_SYSTEM_ADAPTER='rest',
            SCHOOL_SYSTEM_BASE_URL='not-a-url',
            SCHOOL_SYSTEM_API_KEY='your-school-api-key',
        )
        errors = validate_production_settings(settings_obj=cfg, env={'DJANGO_DEBUG': 'False'})
        joined = '\n'.join(errors)
        assert 'EMAIL_HOST_USER' in joined
        assert 'EMAIL_HOST_PASSWORD' in joined
        assert 'EMAIL_USE_TLS and EMAIL_USE_SSL' in joined
        assert "ALLOWED_HOSTS must not contain '*'" in joined
        assert "CORS_ALLOWED_ORIGINS must not contain '*'" in joined
        assert 'SCHOOL_SYSTEM_BASE_URL' in joined
        assert 'SCHOOL_SYSTEM_API_KEY' in joined

    def test_never_logs_or_includes_secret_values_in_errors_or_logs(self, caplog):
        sentinel_secret = 'SENTINEL-SECRET-VALUE-MUST-NEVER-APPEAR-99999'
        sentinel_fernet = 'SENTINEL-BAD-FERNET-MUST-NEVER-APPEAR-88888'
        sentinel_ed25519 = 'SENTINEL-BAD-ED25519-PEM-MUST-NEVER-APPEAR-77777'
        sentinel_db_pass = 'SENTINEL-DB-PASSWORD-MUST-NEVER-APPEAR-66666'
        sentinel_smtp_pass = 'SENTINEL-SMTP-PASS-MUST-NEVER-APPEAR-55555'

        cfg = _valid_prod_settings(
            SECRET_KEY=sentinel_secret,
            BIOMETRIC_ENCRYPTION_KEY=sentinel_fernet,
            FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM=sentinel_ed25519,
            DATABASE_URL=f'bad-scheme://user:{sentinel_db_pass}@host/db',
            EMAIL_HOST_PASSWORD=sentinel_smtp_pass,
        )
        with caplog.at_level('ERROR', logger='facetrack'):
            with pytest.raises(ImproperlyConfigured) as exc_info:
                enforce_production_settings(settings_obj=cfg, env={'DJANGO_DEBUG': 'False'})

        full_output = str(exc_info.value) + '\n' + caplog.text
        for secret in (sentinel_secret, sentinel_fernet, sentinel_ed25519, sentinel_db_pass, sentinel_smtp_pass):
            assert secret not in full_output

    def test_receipts_service_supports_escaped_pem_and_rejects_malformed_configured_key(self, settings):
        from apps.audit.receipts import _load_or_derive_ed25519_private_key
        from django.test import override_settings

        escaped_pem = _gen_ed25519_pem(escaped_newlines=True)
        with override_settings(FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM=escaped_pem):
            key = _load_or_derive_ed25519_private_key()
            assert isinstance(key, Ed25519PrivateKey)

        sentinel_bad = 'BAD-ED25519-SECRET-DO-NOT-LEAK'
        with override_settings(FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM=sentinel_bad):
            with pytest.raises(ValueError) as exc_info:
                _load_or_derive_ed25519_private_key()
            assert sentinel_bad not in str(exc_info.value)

    def test_subprocess_production_settings_and_django_debug_false_fail_fast_without_leaking(self):
        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        python_bin = sys.executable
        sentinel = 'SUPER-SECRET-MUST-NOT-LEAK-IN-SUBPROCESS-424242'

        for settings_mod in ('facetrack.settings.production', 'facetrack.settings.development'):
            env = os.environ.copy()
            env.update({
                'DJANGO_SETTINGS_MODULE': settings_mod,
                'DJANGO_DEBUG': 'False',
                'DEBUG': 'False',
                'SECRET_KEY': sentinel,  # too short -> must fail fast without printing sentinel
                'BIOMETRIC_ENCRYPTION_KEY': 'your-fernet-key-here',
                'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM': '',
                'FACETRACK_RECEIPT_HMAC_SECRET': '',
                'EMAIL_HOST_USER': 'your-email@gmail.com',
                'EMAIL_HOST_PASSWORD': sentinel,
            })
            proc = subprocess.run(
                [python_bin, '-c', 'import django; django.setup()'],
                cwd=backend_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert proc.returncode != 0, f'{settings_mod} should have failed fast'
            combined = proc.stdout + proc.stderr
            assert 'ImproperlyConfigured' in combined
            assert sentinel not in combined

    def test_production_py_uses_smtp_backend_not_esp_adapter(self):
        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        python_bin = sys.executable
        env = os.environ.copy()
        env.update({
            'DJANGO_SETTINGS_MODULE': 'facetrack.settings.production',
            'DJANGO_DEBUG': 'False',
            'DEBUG': 'False',
            'SECRET_KEY': 'StrongProductionSecretKeyForSubprocessTest1234567890',
            'BIOMETRIC_ENCRYPTION_KEY': Fernet.generate_key().decode('ascii'),
            'FACETRACK_RECEIPT_SIGNING_ALGORITHM': 'Ed25519',
            'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM': _gen_ed25519_pem(escaped_newlines=True),
            'FACETRACK_RECEIPT_HMAC_SECRET': '',
            'ALLOWED_HOSTS': 'facetrack.onrender.com',
            'CORS_ALLOWED_ORIGINS': 'https://app.facetrack.edu',
            'FRONTEND_URL': 'https://app.facetrack.edu',
            'EMAIL_HOST': 'smtp.example.com',
            'EMAIL_PORT': '587',
            'EMAIL_USE_TLS': 'True',
            'EMAIL_USE_SSL': 'False',
            'EMAIL_HOST_USER': 'mailer@example.com',
            'EMAIL_HOST_PASSWORD': 'valid-smtp-app-password',
        })
        proc = subprocess.run(
            [python_bin, '-c', 'import django; django.setup(); from django.conf import settings; print(settings.DEBUG, settings.EMAIL_BACKEND, settings.FRONTEND_URL)'],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert f'False {SMTP_EMAIL_BACKEND} https://app.facetrack.edu' in proc.stdout
