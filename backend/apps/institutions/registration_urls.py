from django.urls import path
from .registration import (
    InstitutionRegisterView,
    EmailVerificationView,
    ProofSubmissionView,
    ApplicationStatusView,
    ApplicationListView,
    ApplicationApproveView,
    ApplicationRejectView,
    ApplicationActivateTrialView,
    ProofCodeListCreateView,
    InvitationListCreateView,
    InvitationRevokeView,
    InvitationDetailView,
    InvitationAcceptView,
    OnboardingStatusView,
    DPARecordListView,
)

urlpatterns = [
    # Track A — public intake
    path('', InstitutionRegisterView.as_view(), name='institution-register'),
    path('verify/<str:token>/', EmailVerificationView.as_view(), name='institution-verify-email'),
    path('proof/', ProofSubmissionView.as_view(), name='institution-proof'),
    path('application/', ApplicationStatusView.as_view(), name='institution-application-status'),
    # Track A — platform admin review
    path('applications/', ApplicationListView.as_view(), name='institution-application-list'),
    path('applications/<uuid:pk>/approve/', ApplicationApproveView.as_view(), name='institution-application-approve'),
    path('applications/<uuid:pk>/reject/', ApplicationRejectView.as_view(), name='institution-application-reject'),
    path('applications/<uuid:pk>/activate-trial/', ApplicationActivateTrialView.as_view(), name='institution-application-activate-trial'),
    path('proof-codes/', ProofCodeListCreateView.as_view(), name='proof-code-list'),
    # Track B — invitations
    path('invitations/', InvitationListCreateView.as_view(), name='invitation-list'),
    path('invitations/<uuid:pk>/revoke/', InvitationRevokeView.as_view(), name='invitation-revoke'),
    path('invitations/<str:token>/', InvitationDetailView.as_view(), name='invitation-detail'),
    path('invitations/<str:token>/accept/', InvitationAcceptView.as_view(), name='invitation-accept'),
    # Onboarding + DPA
    path('onboarding/', OnboardingStatusView.as_view(), name='institution-onboarding'),
    path('dpa/', DPARecordListView.as_view(), name='institution-dpa-records'),
]
