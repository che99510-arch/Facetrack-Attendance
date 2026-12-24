"""
Recent-authentication step-up (Stage 3).

Sensitive credential operations (API key / webhook secret rotation) require
the user to have authenticated *recently*. A JWT issued by ``/auth/login/``
or ``/auth/mfa/challenge/`` carries an ``auth_time`` claim (the time the
password step succeeded). ``require_recent_auth`` checks it against
``STEP_UP_MAX_AGE_SECONDS`` and raises 403 with ``code: 'step_up_required'``
so the frontend can prompt for re-authentication.

Tokens issued before this feature (no ``auth_time`` claim) fall back to the
token ``iat`` claim, which is an acceptable proxy for their issue time.
"""
from __future__ import annotations

from django.conf import settings
from rest_framework.exceptions import APIException


def _max_age():
    return int(getattr(settings, 'STEP_UP_MAX_AGE_SECONDS', 900))


class StepUpRequired(APIException):
    status_code = 403
    default_detail = 'Recent authentication is required for this action.'
    default_code = 'step_up_required'

    def __init__(self, detail=None, code=None):
        super().__init__(detail or self.default_detail, code or self.default_code)


def get_auth_time(request):
    """Return the unix timestamp of the user's authentication, or None.

    Challenge tokens (``mfa_challenge`` claim) are not session tokens and must
    never satisfy step-up.
    """
    token = getattr(request, 'auth', None)
    if token is None:
        return None
    try:
        claims = token.payload
    except Exception:
        return None
    if claims.get('mfa_challenge'):
        return None
    return claims.get('auth_time') or claims.get('iat')


def is_recent_auth(request) -> bool:
    auth_time = get_auth_time(request)
    if auth_time is None:
        return False
    try:
        age = float(claims_now()) - float(auth_time)
    except Exception:
        return False
    return 0 <= age <= _max_age()


def claims_now():
    import time
    return time.time()


def require_recent_auth(request):
    """Raise StepUpRequired unless the request's token is fresh."""
    if not is_recent_auth(request):
        raise StepUpRequired()
