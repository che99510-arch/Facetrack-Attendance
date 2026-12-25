"""
Authentication views — JWT login (with TOTP MFA challenge & first-login MFA
setup enforcement signal), refresh, logout, password change, and MFA enrolment.

Login flow (Phase 2 hardened):
 1. POST /auth/login/  {email, password, [remember]}
    - Invalid credentials / unknown email / inactive user → identical 401
      (non-enumerating + constant-time password check, throttled, scope ``login``)
    - Valid credentials + MFA enabled → 200 {mfa_required: true, challenge_token, remember}
    - Valid credentials + MFA not enabled → 200 {access, refresh, user, mfa_setup_required, remember}
      * For Platform Admin (super_admin) and School Admin (school_admin) on first
        login (or while MFA is disabled), ``mfa_setup_required`` is True so the
        client enforces TOTP MFA enrolment immediately.
      * ``remember=True`` issues a 30-day refresh token; ``remember=False`` (default)
        issues a 1-day refresh token.
 2. POST /auth/mfa/challenge/  {challenge_token, code[, recovery_code, remember]}
    - Verifies the short-lived challenge token and the TOTP/recovery code
    - Returns {access, refresh, user, mfa_setup_required: False, remember} on success
"""
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.audit.services import AuditService
from apps.users.models import User
from apps.users.serializers import UserSerializer, ChangePasswordSerializer
from .authentication import validate_token_version
from .stepup import require_recent_auth

from . import mfa

logger = logging.getLogger('facetrack')

#: Challenge tokens are short-lived and carry this claim so they can never be
#: accepted as a regular access token by the JWT authentication class.
MFA_CHALLENGE_CLAIM = 'mfa_challenge'

#: Refresh token lifetimes for standard vs "Remember me" sessions.
STANDARD_REFRESH_LIFETIME = timedelta(hours=24)
REMEMBER_ME_REFRESH_LIFETIME = timedelta(days=30)

#: Precomputed dummy hash so unknown-email login requests still perform a
#: real PBKDF2 password check (mitigating timing enumeration).
_DUMMY_PASSWORD_HASH = None


def _get_dummy_hash() -> str:
    global _DUMMY_PASSWORD_HASH
    if _DUMMY_PASSWORD_HASH is None:
        from django.contrib.auth.hashers import make_password
        _DUMMY_PASSWORD_HASH = make_password('facetrack-dummy-timing-guard-9f3a')
    return _DUMMY_PASSWORD_HASH


def _issue_challenge_token(user) -> str:
    token = RefreshToken.for_user(user)
    token[MFA_CHALLENGE_CLAIM] = True
    return str(token.access_token)


def _parse_bool(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ('true', '1', 'yes', 'on')
    return bool(value)


def revoke_all_user_sessions(user, current_refresh_raw=None):
    """Blacklist all outstanding refresh tokens for ``user`` so no stale
    browser/device session remains active after a password change or reset."""
    from rest_framework_simplejwt.token_blacklist.models import (
        BlacklistedToken, OutstandingToken,
    )
    for ot in OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True):
        BlacklistedToken.objects.get_or_create(token=ot)
    if current_refresh_raw:
        try:
            RefreshToken(current_refresh_raw).blacklist()
        except TokenError:
            pass


class FaceTrackTokenRefreshView(TokenRefreshView):
    """Refresh JWT pair while enforcing token_version and preserving session claims."""

    def post(self, request, *args, **kwargs):
        raw_refresh = request.data.get('refresh')
        if raw_refresh:
            try:
                refresh = RefreshToken(raw_refresh)
                if refresh.get('mfa_challenge'):
                    raise TokenError('MFA challenge token cannot be used to refresh.')
                user_id = refresh.payload.get(api_settings.USER_ID_CLAIM)
                from apps.users.models import User
                user = User.objects.filter(**{api_settings.USER_ID_FIELD: user_id, 'is_active': True}).first()
                if user is None:
                    raise TokenError('User not found or inactive.')
                validate_token_version(user, refresh.payload)
            except (InvalidToken, TokenError) as exc:
                raise AuthenticationFailed(str(exc))
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200 and raw_refresh:
            try:
                old_refresh = RefreshToken(raw_refresh)
                new_access_raw = response.data.get('access')
                if new_access_raw:
                    new_access = RefreshToken(new_access_raw)
                    for claim in ('auth_time', 'token_version'):
                        if claim in old_refresh.payload:
                            new_access[claim] = old_refresh.payload[claim]
                    response.data['access'] = str(new_access)
            except TokenError:
                pass
        return response


def _issue_session_tokens(user, request=None, remember=False):
    refresh = RefreshToken.for_user(user)
    # Apply Remember me lifetime vs short standard session lifetime.
    refresh.set_exp(
        claim='exp',
        from_time=refresh.current_time,
        lifetime=REMEMBER_ME_REFRESH_LIFETIME if remember else STANDARD_REFRESH_LIFETIME,
    )
    # Stamp the moment the first factor (password) succeeded and the current
    # monotonic token_version so password changes invalidate all older tokens.
    refresh['auth_time'] = int(time.time())
    refresh['token_version'] = int(getattr(user, 'token_version', 1))
    access = refresh.access_token
    access['auth_time'] = refresh['auth_time']
    access['token_version'] = refresh['token_version']
    mfa_setup_required = user.role in mfa.MFA_REQUIRED_ROLES and not user.mfa_enabled
    return {
        'access': str(access),
        'refresh': str(refresh),
        'user': UserSerializer(user).data,
        'mfa_setup_required': mfa_setup_required,
        'remember': bool(remember),
    }


class LoginView(APIView):
    """
    Obtain JWT access + refresh tokens (or an MFA challenge when MFA is on).

    Hardened against account enumeration: unknown email, wrong password, and
    disabled account all return the same 401 error message with a uniform
    password verification cost. Rate limited by ``login`` throttle scope.
    """
    permission_classes = [AllowAny]
    throttle_scope = 'login'

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        password = request.data.get('password') or ''
        remember = _parse_bool(request.data.get('remember', False))

        if not email or not password:
            return Response(
                {'detail': 'Email and password are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            # Constant-time dummy hash verification prevents email timing enumeration.
            from django.contrib.auth.hashers import check_password
            check_password(password, _get_dummy_hash())
            return Response(
                {'detail': 'Invalid email or password.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not user.is_active or not user.check_password(password):
            return Response(
                {'detail': 'Invalid email or password.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if user.mfa_enabled:
            AuditService.log(
                user=user, action='MFA_CHALLENGE_ISSUED',
                resource_type='auth', request=request)
            return Response({
                'mfa_required': True,
                'challenge_token': _issue_challenge_token(user),
                'remember': remember,
            }, status=status.HTTP_200_OK)

        mfa_setup_required = user.role in mfa.MFA_REQUIRED_ROLES and not user.mfa_enabled
        if mfa_setup_required:
            AuditService.log(
                user=user, action='MFA_SETUP_REQUIRED',
                resource_type='auth', request=request,
                extra_data={'role': user.role})

        data = _issue_session_tokens(user, request, remember=remember)
        AuditService.log(
            user=user, action='USER_LOGIN', resource_type='auth', request=request)
        return Response(data, status=status.HTTP_200_OK)


class MFAChallengeView(APIView):
    """Second login step: exchange a challenge token + TOTP for JWTs."""
    permission_classes = [AllowAny]
    throttle_scope = 'mfa'

    def post(self, request):
        challenge = request.data.get('challenge_token')
        code = request.data.get('code', '')
        use_recovery = _parse_bool(request.data.get('recovery_code', False))
        remember = _parse_bool(request.data.get('remember', False))

        if not challenge:
            return Response({'detail': 'challenge_token is required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            token = AccessToken(challenge)
            if not token.get(MFA_CHALLENGE_CLAIM):
                raise TokenError('Not a challenge token')
            user_id = token['user_id']
        except (TokenError, KeyError):
            return Response({'detail': 'Invalid or expired challenge token.'},
                            status=status.HTTP_401_UNAUTHORIZED)

        user = User.objects.filter(id=user_id, is_active=True).first()
        if user is None or not user.mfa_enabled:
            return Response({'detail': 'Invalid challenge.'},
                            status=status.HTTP_401_UNAUTHORIZED)

        ok = mfa.verify_second_factor(user, code, recovery=use_recovery)
        if not ok:
            AuditService.log(
                user=user, action='MFA_FAILED', resource_type='auth',
                request=request)
            return Response({'detail': 'Invalid verification code.'},
                            status=status.HTTP_401_UNAUTHORIZED)

        user.last_mfa_at = timezone.now()
        user.save(update_fields=['last_mfa_at'])

        data = _issue_session_tokens(user, request, remember=remember)
        AuditService.log(
            user=user,
            action='USER_LOGIN_MFA' if not use_recovery else 'USER_LOGIN_MFA_RECOVERY',
            resource_type='auth', request=request)
        return Response(data, status=status.HTTP_200_OK)


class LogoutView(APIView):
    """Blacklist the refresh token to invalidate session."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get('refresh')
        if not refresh_token:
            return Response(
                {'detail': 'Refresh token is required.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
            AuditService.log(
                user=request.user,
                action='USER_LOGOUT',
                resource_type='auth',
                request=request
            )
            return Response({'detail': 'Successfully logged out.'}, status=status.HTTP_200_OK)
        except TokenError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)


class ChangePasswordView(APIView):
    """Change authenticated user's password and rotate active session tokens."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = request.user
        if not user.check_password(serializer.validated_data['old_password']):
            return Response(
                {'old_password': 'Incorrect password.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        new_password = serializer.validated_data['new_password']
        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return Response(
                {'new_password': list(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(new_password)
        user.token_version = int(getattr(user, 'token_version', 1)) + 1
        user.save(update_fields=['password', 'token_version', 'updated_at'])

        # Revoke all previously issued refresh tokens across all devices and
        # invalidate all prior access tokens via incremented token_version.
        revoke_all_user_sessions(user, current_refresh_raw=request.data.get('current_refresh'))

        AuditService.log(
            user=user,
            action='PASSWORD_CHANGED',
            resource_type='auth',
            request=request
        )
        # Issue fresh tokens stamped with the new token_version so the active
        # browser session continues seamlessly while older sessions are dead.
        session_data = _issue_session_tokens(user, request, remember=_parse_bool(request.data.get('remember', False)))
        return Response({
            'detail': 'Password changed successfully.',
            'access': session_data['access'],
            'refresh': session_data['refresh'],
            'sessions_revoked': True,
        })


# ── MFA enrolment management (authenticated) ────────────────────────────────

class MFAStatusView(APIView):
    """GET /auth/mfa/status/ — current MFA state for the signed-in user."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        return Response({
            'mfa_enabled': user.mfa_enabled,
            'mfa_required': user.role in mfa.MFA_REQUIRED_ROLES,
            'recovery_codes_remaining': len(user.mfa_recovery_codes or []),
            'last_mfa_at': user.last_mfa_at.isoformat() if user.last_mfa_at else None,
        })


class MFAEnrolBeginView(APIView):
    """POST /auth/mfa/enrol/ — start enrolment, returns QR + provisioning URI."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if request.user.mfa_enabled:
            return Response(
                {'detail': 'MFA is already enabled. Disable it first to re-enrol.'},
                status=status.HTTP_400_BAD_REQUEST)
        require_recent_auth(request)
        payload = mfa.begin_enrolment(request.user)
        AuditService.log(
            user=request.user, action='MFA_ENROL_STARTED',
            resource_type='auth', request=request)
        return Response({
            'secret': payload['secret'],
            'provisioning_uri': payload['provisioning_uri'],
            'qr_code': payload['qr_code'],
        })


class MFAEnrolConfirmView(APIView):
    """POST /auth/mfa/enrol/confirm/  {code} — verify and enable MFA."""
    permission_classes = [IsAuthenticated]
    throttle_scope = 'mfa'

    def post(self, request):
        code = request.data.get('code', '')
        if request.user.mfa_enabled:
            return Response({'detail': 'MFA is already enabled.'},
                            status=status.HTTP_400_BAD_REQUEST)
        result = mfa.confirm_enrolment(request.user, code)
        if result is None:
            return Response({'detail': 'Invalid verification code.'},
                            status=status.HTTP_400_BAD_REQUEST)
        AuditService.log(
            user=request.user, action='MFA_ENABLED',
            resource_type='auth', request=request)
        return Response({
            'detail': 'MFA enabled.',
            'mfa_enabled': True,
            'recovery_codes': result['recovery_codes'],
        })


class MFADisableView(APIView):
    """POST /auth/mfa/disable/  {password} — disable MFA (re-auth required)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        password = request.data.get('password', '')
        if not request.user.check_password(password):
            return Response({'password': 'Incorrect password.'},
                            status=status.HTTP_400_BAD_REQUEST)
        mfa.disable_mfa(request.user)
        AuditService.log(
            user=request.user, action='MFA_DISABLED',
            resource_type='auth', request=request)
        return Response({'detail': 'MFA disabled.', 'mfa_enabled': False})


class MFARecoveryCodesView(APIView):
    """POST /auth/mfa/recovery-codes/  {password} — regenerate recovery codes."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not request.user.mfa_enabled:
            return Response({'detail': 'MFA is not enabled.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if not request.user.check_password(request.data.get('password', '')):
            return Response({'password': 'Incorrect password.'},
                            status=status.HTTP_400_BAD_REQUEST)
        plain = mfa.generate_recovery_codes()
        request.user.mfa_recovery_codes = mfa.hash_recovery_codes(plain)
        request.user.save(update_fields=['mfa_recovery_codes'])
        AuditService.log(
            user=request.user, action='MFA_RECOVERY_CODES_REGENERATED',
            resource_type='auth', request=request)
        return Response({'recovery_codes': plain})
