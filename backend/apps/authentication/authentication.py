"""
JWT authentication backend that rejects MFA challenge tokens and stale
tokens issued prior to a password change/reset.

Challenge tokens (issued by ``/auth/login/`` when MFA is enabled) are
short-lived access tokens carrying an ``mfa_challenge`` claim. They must only
be usable at ``/auth/mfa/challenge/``; any other endpoint treats them as
unauthenticated.

Every session token issued by FaceTrack carries a ``token_version`` claim
matching ``User.token_version``. Incrementing ``token_version`` on password
change or password reset immediately invalidates all existing access and
refresh tokens across all devices.
"""
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken


def validate_token_version(user, token_payload):
    """Raise InvalidToken when a token's version is stale after password change/reset."""
    token_ver = token_payload.get('token_version')
    if token_ver is not None:
        if int(token_ver) != int(user.token_version):
            raise InvalidToken('Session invalidated due to password change. Please sign in again.')
    elif getattr(user, 'token_version', 1) > 1:
        raise InvalidToken('Session invalidated due to password change. Please sign in again.')


class FaceTrackJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        if validated_token.get('mfa_challenge'):
            raise InvalidToken('MFA challenge token cannot be used for this endpoint.')
        user = super().get_user(validated_token)
        validate_token_version(user, validated_token)
        return user
