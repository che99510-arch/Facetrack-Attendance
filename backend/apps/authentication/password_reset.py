"""
Password reset — secure, expiring, single-use tokens (Stage 2-H).

Design:
- The raw token is a 256-bit URL-safe random string sent only in the email.
- Only a SHA-256 hash is stored (PasswordResetToken.token_hash), so a database
  read cannot be turned into a working reset link.
- Tokens expire after PASSWORD_RESET_TTL_MINUTES (default 60) and are marked
  used on first successful reset; requesting a new link invalidates the
  previous outstanding tokens for that user.
- The request endpoint always returns the same 200 response, whether or not
  the email exists (no account enumeration).
- Requests are rate limited (DRF scoped throttle + a per-email cooldown so a
  third party cannot mail-bomb an address by repeatedly calling the endpoint).
"""
import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from apps.audit.services import AuditService
from apps.users.models import User
from .models import PasswordResetToken

logger = logging.getLogger('facetrack')

FRONTEND_URL = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
RESET_TTL_MINUTES = getattr(settings, 'PASSWORD_RESET_TTL_MINUTES', 60)


def _cooldown_seconds():
    # Read at call time so tests / runtime settings overrides take effect.
    return getattr(settings, 'PASSWORD_RESET_COOLDOWN_SECONDS', 60)


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def issue_reset_token(user, request=None):
    """Invalidate previous tokens and create a new one. Returns the raw token."""
    now = timezone.now()
    PasswordResetToken.objects.filter(user=user, used_at__isnull=True).update(
        used_at=now)
    raw = secrets.token_urlsafe(32)
    PasswordResetToken.objects.create(
        user=user,
        token_hash=_hash_token(raw),
        expires_at=now + timedelta(minutes=RESET_TTL_MINUTES),
        requested_ip=_client_ip(request),
    )
    return raw


def _client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()[:45]
    return (request.META.get('REMOTE_ADDR') or '')[:45] or None


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        if attrs['new_password'] != attrs['confirm_password']:
            raise serializers.ValidationError(
                {'confirm_password': 'Passwords do not match.'})
        return attrs


class PasswordResetRequestView(APIView):
    """POST /api/v1/auth/password-reset/  { email }  — always 200."""
    permission_classes = [AllowAny]
    throttle_scope = 'password_reset'

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email'].strip().lower()

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None:
            now = timezone.now()
            recent = PasswordResetToken.objects.filter(
                user=user, created_at__gte=now - timedelta(seconds=_cooldown_seconds())
            ).exists()
            if not recent:
                raw = issue_reset_token(user, request)
                reset_url = f'{FRONTEND_URL}/reset-password/{raw}'
                try:
                    from apps.notifications.email_service import send_password_reset
                    send_password_reset(user, reset_url, expiry_hours=max(1, RESET_TTL_MINUTES // 60))
                except Exception:
                    logger.exception('Password reset email dispatch failed')
                AuditService.log(
                    user=user, action='PASSWORD_RESET_REQUESTED',
                    resource_type='auth', request=request)

        # Identical response for known and unknown addresses.
        return Response({
            'message': (
                'If an account exists for that email address, a password reset '
                'link has been sent. Check your inbox and spam folder.'
            )
        }, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    """POST /api/v1/auth/password-reset/confirm/  { token, new_password, confirm_password }"""
    permission_classes = [AllowAny]
    throttle_scope = 'password_reset'

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        now = timezone.now()
        token = (PasswordResetToken.objects
                 .select_related('user')
                 .filter(token_hash=_hash_token(data['token']),
                         used_at__isnull=True, expires_at__gt=now)
                 .first())
        if token is None or not token.user.is_active:
            return Response(
                {'detail': 'This reset link is invalid or has expired. Please request a new one.'},
                status=status.HTTP_400_BAD_REQUEST)

        user = token.user
        try:
            validate_password(data['new_password'], user=user)
        except DjangoValidationError as exc:
            return Response({'new_password': list(exc.messages)},
                            status=status.HTTP_400_BAD_REQUEST)

        user.set_password(data['new_password'])
        user.token_version = int(getattr(user, 'token_version', 1)) + 1
        user.save(update_fields=['password', 'token_version', 'updated_at'])
        token.used_at = now
        token.save(update_fields=['used_at'])

        # Any other outstanding reset tokens and active JWT sessions are now revoked.
        PasswordResetToken.objects.filter(
            user=user, used_at__isnull=True).update(used_at=now)
        from .views import revoke_all_user_sessions
        revoke_all_user_sessions(user)

        AuditService.log(
            user=user, action='PASSWORD_RESET_COMPLETED',
            resource_type='auth', request=request)
        return Response({'message': 'Your password has been reset. You can now sign in.'})
