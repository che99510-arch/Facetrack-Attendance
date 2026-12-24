"""
Authentication views — JWT login (with TOTP MFA challenge), refresh, logout,
password change, and MFA enrolment.

Login flow (Stage 3):
 1. POST /auth/login/  {email, password}
    - Invalid credentials → 401 (throttled, scope ``login``)
    - Valid credentials + MFA not enabled → {access, refresh, user}
    - Valid credentials + MFA enabled → 200 {mfa_required: true, challenge_token}
 2. POST /auth/mfa/challenge/  {challenge_token, code[, recovery_code]}
    - Verifies the short-lived challenge token and the TOTP/recovery code
    - Returns {access, refresh, user} on success
"""
import logging
import time

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.audit.services import AuditService
from apps.users.models import User
from apps.users.serializers import UserSerializer, ChangePasswordSerializer
from .stepup import require_recent_auth

from . import mfa

logger = logging.getLogger('facetrack')

#: Challenge tokens are short-lived and carry this claim so they can never be
#: accepted as a regular access token by the JWT authentication class.
MFA_CHALLENGE_CLAIM = 'mfa_challenge'


def _issue_challenge_token(user) -> str:
    token = RefreshToken.for_user(user)
    token[MFA_CHALLENGE_CLAIM] = True
    return str(token.access_token)


def _issue_session_tokens(user, request=None):
    refresh = RefreshToken.for_user(user)
    # Stamp the moment the first factor (password) succeeded so sensitive
    # operations can require a recent authentication (step-up).
    refresh['auth_time'] = int(time.time())
    refresh.access_token['auth_time'] = refresh['auth_time']
    return {
        'access': str(refresh.access_token),
        'refresh': str(refresh),
        'user': UserSerializer(user).data,
    }


class LoginView(APIView):
    """
    Obtain JWT access + refresh tokens (or an MFA challenge when MFA is on).

    Rate limited: ``login`` throttle scope. Failed logins and successful
    logins share the per-scope budget; MFA challenges are separately limited
    by the ``mfa`` scope.
    """
    permission_classes = [AllowAny]
    throttle_scope = 'login'

    def post(self, request):
        serializer = TokenObtainPairSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except Exception:
            # Invalid credentials / inactive user — return the standard 401.
            raise

        user = serializer.user

        if user.mfa_enabled:
            AuditService.log(
                user=user, action='MFA_CHALLENGE_ISSUED',
                resource_type='auth', request=request)
            return Response({
                'mfa_required': True,
                'challenge_token': _issue_challenge_token(user),
            }, status=status.HTTP_200_OK)

        data = _issue_session_tokens(user, request)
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
        use_recovery = bool(request.data.get('recovery_code', False))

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

        data = _issue_session_tokens(user, request)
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
    """Change authenticated user's password."""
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

        user.set_password(serializer.validated_data['new_password'])
        user.save()

        AuditService.log(
            user=user,
            action='PASSWORD_CHANGED',
            resource_type='auth',
            request=request
        )
        return Response({'detail': 'Password changed successfully.'})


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
