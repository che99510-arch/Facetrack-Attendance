from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from .views import (
    LoginView, LogoutView, ChangePasswordView,
    MFAChallengeView, MFAStatusView, MFAEnrolBeginView, MFAEnrolConfirmView,
    MFADisableView, MFARecoveryCodesView,
)
from .password_reset import PasswordResetRequestView, PasswordResetConfirmView

urlpatterns = [
    path('login/', LoginView.as_view(), name='auth-login'),
    path('refresh/', TokenRefreshView.as_view(), name='auth-refresh'),
    path('logout/', LogoutView.as_view(), name='auth-logout'),
    path('change-password/', ChangePasswordView.as_view(), name='auth-change-password'),
    # Forgot password (public, rate limited, non-enumerating)
    path('password-reset/', PasswordResetRequestView.as_view(), name='auth-password-reset'),
    path('password-reset/confirm/', PasswordResetConfirmView.as_view(), name='auth-password-reset-confirm'),
    # MFA (Stage 3)
    path('mfa/challenge/', MFAChallengeView.as_view(), name='auth-mfa-challenge'),
    path('mfa/status/', MFAStatusView.as_view(), name='auth-mfa-status'),
    path('mfa/enrol/', MFAEnrolBeginView.as_view(), name='auth-mfa-enrol'),
    path('mfa/enrol/confirm/', MFAEnrolConfirmView.as_view(), name='auth-mfa-enrol-confirm'),
    path('mfa/disable/', MFADisableView.as_view(), name='auth-mfa-disable'),
    path('mfa/recovery-codes/', MFARecoveryCodesView.as_view(), name='auth-mfa-recovery-codes'),
]
