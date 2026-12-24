"""
TOTP multi-factor authentication (Stage 3).

Security design:
- TOTP secret is generated with ``pyotp`` (RFC 6238, 30-second step, 6 digits,
  SHA-1) and stored **encrypted** with Fernet (``BIOMETRIC_ENCRYPTION_KEY``).
- Enrolment is a two-step flow: ``begin`` stores the pending secret (not yet
  active) and returns an ``otpauth://`` URI plus a QR-code data URI; ``confirm``
  verifies the first code and only then sets ``mfa_enabled = True``.
- Recovery codes are 10 random single-use codes; only SHA-256 hashes are
  stored. Using a recovery code consumes it and is audited.
- Login for an MFA-enabled user requires a second step: password → challenge
  token → TOTP (or recovery code) → JWT.
"""
from __future__ import annotations

import base64
import hashlib
import io
import logging
import secrets

import pyotp
import qrcode
from django.conf import settings
from django.utils import timezone
from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger('facetrack')

#: Roles that are required to enrol in MFA (enforced at login/console level).
MFA_REQUIRED_ROLES = ('super_admin', 'school_admin')
RECOVERY_CODE_COUNT = 10
RECOVERY_CODE_BYTES = 5  # → 10 hex chars per code


# ── Encryption helpers ──────────────────────────────────────────────────────

def _fernet():
    key = getattr(settings, 'BIOMETRIC_ENCRYPTION_KEY', '')
    if not key:
        raise RuntimeError('BIOMETRIC_ENCRYPTION_KEY is not configured.')
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_secret(raw: str) -> str:
    return _fernet().encrypt(raw.encode('utf-8')).decode('ascii')


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ''
    try:
        return _fernet().decrypt(ciphertext.encode('ascii')).decode('utf-8')
    except InvalidToken:
        logger.warning('MFA secret could not be decrypted (key changed?)')
        return ''


# ── TOTP ────────────────────────────────────────────────────────────────────

def generate_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, user) -> str:
    issuer = 'FaceTrack'
    account = getattr(user, 'email', '') or str(user)
    totp = pyotp.TOTP(secret)
    return totp.provisioning_uri(name=account, issuer_name=issuer)


def qr_data_uri(uri: str) -> str:
    """Render the provisioning URI as a PNG data URI for <img src>."""
    img = qrcode.make(uri)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    encoded = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/png;base64,{encoded}'


def verify_totp(secret: str, code: str, valid_window: int = 1) -> bool:
    if not secret or not code:
        return False
    code = str(code).strip().replace(' ', '')
    if not code.isdigit():
        return False
    try:
        return pyotp.TOTP(secret).verify(code, valid_window=valid_window)
    except Exception:
        return False


# ── Recovery codes ──────────────────────────────────────────────────────────

def hash_recovery_code(code: str) -> str:
    return hashlib.sha256(code.strip().lower().encode('utf-8')).hexdigest()


def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    return [secrets.token_hex(RECOVERY_CODE_BYTES) for _ in range(count)]


def hash_recovery_codes(codes: list[str]) -> list[str]:
    return [hash_recovery_code(c) for c in codes]


def consume_recovery_code(user, code: str) -> bool:
    """Return True and remove the matching hash if ``code`` is a valid unused
    recovery code for ``user``."""
    digest = hash_recovery_code(code)
    stored = list(user.mfa_recovery_codes or [])
    if digest not in stored:
        return False
    stored.remove(digest)
    user.mfa_recovery_codes = stored
    user.save(update_fields=['mfa_recovery_codes'])
    return True


# ── Enrolment state machine ─────────────────────────────────────────────────

def begin_enrolment(user) -> dict:
    """
    Create a pending TOTP secret for ``user`` (not yet enabled) and return the
    provisioning URI + QR data URI.
    """
    secret = generate_secret()
    user.mfa_secret = encrypt_secret(secret)
    # A pending secret is stored but mfa_enabled stays False until confirmed.
    user.save(update_fields=['mfa_secret'])
    uri = provisioning_uri(secret, user)
    return {
        'secret': secret,
        'provisioning_uri': uri,
        'qr_code': qr_data_uri(uri),
    }


def confirm_enrolment(user, code: str) -> dict | None:
    """
    Verify the first TOTP code against the pending secret. On success enable
    MFA, generate fresh recovery codes and return them (plaintext, shown once).
    Returns None when the code does not verify.
    """
    secret = decrypt_secret(user.mfa_secret)
    if not secret or not verify_totp(secret, code):
        return None
    plain_codes = generate_recovery_codes()
    user.mfa_enabled = True
    user.mfa_recovery_codes = hash_recovery_codes(plain_codes)
    user.last_mfa_at = timezone.now()
    user.save(update_fields=['mfa_enabled', 'mfa_recovery_codes', 'last_mfa_at'])
    return {'recovery_codes': plain_codes}


def disable_mfa(user):
    user.mfa_enabled = False
    user.mfa_secret = ''
    user.mfa_recovery_codes = []
    user.save(update_fields=['mfa_enabled', 'mfa_secret', 'mfa_recovery_codes'])


def verify_second_factor(user, code: str, recovery: bool = False) -> bool:
    """Verify either a TOTP code or (when ``recovery``) a recovery code."""
    if recovery:
        return consume_recovery_code(user, code)
    secret = decrypt_secret(user.mfa_secret)
    return verify_totp(secret, code)
