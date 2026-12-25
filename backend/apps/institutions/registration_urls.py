from django.urls import path
from .registration import (
    InstitutionRegisterView,
    EmailVerificationView,
    ResendVerificationView,
    InviteCodeDetailView,
    InviteCodeRedeemView,
    ProofSubmissionView,
    ApplicationStatusView,
    ApplicationListView,
    ApplicationApproveView,
    ApplicationRejectView,
    ApplicationActivateTrialView,
    ProofCodeListCreateView,
    ProofCodeRevokeView,
    InvitationListCreateView,
    InvitationRevokeView,
    InvitationDetailView,
    InvitationAcceptView,
    OnboardingStatusView,
    DPARecordListView,
)

urlpatterns = [
    # Track A & Track B — two-track onboarding intake
    path('', InstitutionRegisterView.as_view(), name='institution-register'),
    path('verify/<str:token>/', EmailVerificationView.as_view(), name='institution-verify-email'),
    path('resend-verification/', ResendVerificationView.as_view(), name='institution-resend-verification'),
    path('invite-codes/redeem/', InviteCodeRedeemView.as_view(), name='institution-invite-code-redeem'),
    path('invite-codes/<str:code>/', InviteCodeDetailView.as_view(), name='institution-invite-code-detail'),
    path('proof/', ProofSubmissionView.as_view(), name='institution-proof'),
    path('application/', ApplicationStatusView.as_view(), name='institution-application-status'),
    # Platform admin review + hashed single-use invite codes
    path('applications/', ApplicationListView.as_view(), name='institution-application-list'),
    path('applications/<uuid:pk>/approve/', ApplicationApproveView.as_view(), name='institution-application-approve'),
    path('applications/<uuid:pk>/reject/', ApplicationRejectView.as_view(), name='institution-application-reject'),
    path('applications/<uuid:pk>/activate-trial/', ApplicationActivateTrialView.as_view(), name='institution-application-activate-trial'),
    path('proof-codes/', ProofCodeListCreateView.as_view(), name='proof-code-list'),
    path('proof-codes/<uuid:pk>/revoke/', ProofCodeRevokeView.as_view(), name='proof-code-revoke'),
    # Staff membership invitations
    path('invitations/', InvitationListCreateView.as_view(), name='invitation-list'),
    path('invitations/<uuid:pk>/revoke/', InvitationRevokeView.as_view(), name='invitation-revoke'),
    path('invitations/<str:token>/', InvitationDetailView.as_view(), name='invitation-detail'),
    path('invitations/<str:token>/accept/', InvitationAcceptView.as_view(), name='invitation-accept'),
    # Onboarding + DPA
    path('onboarding/', OnboardingStatusView.as_view(), name='institution-onboarding'),
    path('dpa/', DPARecordListView.as_view(), name='institution-dpa-records'),
]
