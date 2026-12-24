"""
JWT authentication that rejects MFA challenge tokens.

Challenge tokens (issued by ``/auth/login/`` when MFA is enabled) are
short-lived access tokens carrying an ``mfa_challenge`` claim. They must only
be usable at ``/auth/mfa/challenge/``; any other endpoint treats them as
unauthenticated.
"""
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.settings import api_settings


class FaceTrackJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        if validated_token.get('mfa_challenge'):
            raise InvalidToken('MFA challenge token cannot be used for this endpoint.')
        return super().get_user(validated_token)
