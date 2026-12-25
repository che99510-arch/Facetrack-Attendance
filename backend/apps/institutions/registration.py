"""
Institution registration and invitation lifecycle — Stage 3.

Track A — institution self-service application
  POST /api/v1/register/                       intake → PENDING_APPROVAL
  GET  /api/v1/register/verify/<token>/        email verification
  POST /api/v1/register/proof/                 prove legitimacy (domain or referral code)
  GET  /api/v1/register/onboarding/            onboarding progress (auth)
  PATCH /api/v1/register/onboarding/           advance onboarding step (auth)
  POST /api/v1/register/application/           re-read own application (auth)

Track A — platform admin review (super_admin)
  GET  /api/v1/register/applications/          list applications
  POST /api/v1/register/applications/<pk>/approve/     human approval
  POST /api/v1/register/applications/<pk>/reject/      rejection with reason
  POST /api/v1/register/applications/<pk>/activate-trial/  start the trial
  POST /api/v1/register/proof-codes/           create a referral code
  GET  /api/v1/register/proof-codes/           list referral codes

Track B — invitation-only staff membership
  POST   /api/v1/register/invitations/          create invitation (school admin)
  GET    /api/v1/register/invitations/          list invitations (school admin)
  POST   /api/v1/register/invitations/<pk>/revoke/   revoke invitation
  GET    /api/v1/register/invitations/<token>/  public: inspect invitation
  POST   /api/v1/register/invitations/<token>/accept/  public: accept + create account

Status lifecycle (Institution.status):
  intake → pending_approval → proof_verified → approved → trial_active
  terminal/paused: rejected, suspended, expired, archived
"""
import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import AuditService
from apps.users.models import User

from .models import (Institution, InstitutionApplication, InstitutionMembership,
                     InstitutionSettings, Invitation, ProofCode, DPARecord)

logger = logging.getLogger('facetrack')

ONBOARDING_STEPS = ['connection', 'sync', 'enrollment', 'policy', 'ready']
FRONTEND_URL = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
VERIFICATION_RESEND_COOLDOWN_SECONDS = getattr(
    settings, 'VERIFICATION_RESEND_COOLDOWN_SECONDS', 60
)


def _lifecycle_stage(institution) -> str:
    """Human/API-readable onboarding stage for an institution."""
    if institution is None:
        return ''
    if institution.status in (Institution.Status.INTAKE,
                              Institution.Status.PENDING_VERIFICATION):
        return 'PENDING_EMAIL'
    return institution.status.upper()


def _normalize_activation_target(raw: str) -> str:
    val = (raw or 'trial_active').strip().lower()
    if val in ('active', 'ACTIVE'):
        return Institution.Status.ACTIVE
    return Institution.Status.TRIAL_ACTIVE


def _activate_institution_via_invite(institution, proof_code, applicant=None, request=None):
    """
    Activate an institution immediately via a consumed single-use hashed invite code.
    Grants either TRIAL_ACTIVE (30-day trial) or ACTIVE depending on proof_code.activation_target.
    """
    target_status = _normalize_activation_target(proof_code.activation_target)
    now = timezone.now()

    institution.status = target_status
    institution.verified_at = institution.verified_at or now
    institution.verification_token = ''
    if target_status == Institution.Status.TRIAL_ACTIVE:
        institution.trial_ends_at = now + timedelta(days=30)
    else:
        institution.trial_ends_at = None
    institution.save(update_fields=[
        'status', 'verified_at', 'verification_token', 'trial_ends_at', 'updated_at'
    ])

    User.objects.filter(institution=institution, role='school_admin').update(is_verified=True)

    application, _ = InstitutionApplication.objects.get_or_create(
        institution=institution,
        defaults={
            'applicant': applicant,
            'applicant_email': (applicant.email if applicant else institution.contact_email),
            'status': (InstitutionApplication.Status.TRIAL_ACTIVE
                       if target_status == Institution.Status.TRIAL_ACTIVE
                       else InstitutionApplication.Status.APPROVED),
        },
    )
    application.proof_method = InstitutionApplication.ProofMethod.REFERRAL_CODE
    # Store only a truncated hash prefix — never the raw invite code.
    application.referral_code_used = f'invite:{proof_code.code_hash[:12]}'
    application.proof_verified_at = now
    application.reviewed_by = proof_code.created_by
    application.reviewed_at = now
    application.rejection_reason = ''
    if target_status == Institution.Status.TRIAL_ACTIVE:
        application.status = InstitutionApplication.Status.TRIAL_ACTIVE
        application.trial_ends_at = institution.trial_ends_at
    else:
        application.status = InstitutionApplication.Status.APPROVED
        application.trial_ends_at = None
    application.save(update_fields=[
        'proof_method', 'referral_code_used', 'proof_verified_at',
        'reviewed_by', 'reviewed_at', 'rejection_reason', 'status',
        'trial_ends_at', 'updated_at',
    ])

    AuditService.log(
        user=applicant, action='INSTITUTION_ACTIVATED_VIA_INVITE',
        resource_type='institution', resource_id=str(institution.id),
        request=request,
        extra_data={'target_status': target_status, 'proof_code_id': str(proof_code.id)},
    )
    return institution

#: Email domains that are never accepted as proof of institutional identity.
FREE_EMAIL_DOMAINS = {
    'gmail.com', 'googlemail.com', 'yahoo.com', 'yahoo.co.uk', 'hotmail.com',
    'outlook.com', 'live.com', 'msn.com', 'icloud.com', 'me.com', 'aol.com',
    'protonmail.com', 'proton.me', 'gmx.com', 'mail.com', 'yandex.com',
    'zoho.com', 'qq.com', '163.com', '126.com', 'mail.ru', 'tutanota.com',
}


def _hash(value: str) -> str:
    return hashlib.sha256(value.strip().encode('utf-8')).hexdigest()


def _client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()[:45]
    return (request.META.get('REMOTE_ADDR') or '')[:45] or None


def _email_domain(email: str) -> str:
    return email.rsplit('@', 1)[-1].lower() if '@' in email else ''


def _institution_emails_for_domain(domain: str):
    """Emails on ``domain`` belonging to institution staff (not students)."""
    if not domain:
        return []
    return list(
        User.objects.filter(email__iendswith=f'@{domain}', is_active=True)
        .exclude(role='student').values_list('email', flat=True)[:3])


def _notify_institution_admins(institution, subject, template, context):
    """Send a transactional email to the institution's school admins."""
    from django.core.mail import EmailMultiAlternatives
    from django.template.loader import render_to_string
    from django.utils.html import strip_tags

    recipients = list(
        User.objects.filter(institution=institution, role='school_admin',
                            is_active=True).values_list('email', flat=True))
    if not recipients:
        return
    try:
        html = render_to_string(template, context)
        msg = EmailMultiAlternatives(
            subject=subject, body=strip_tags(html),
            from_email=settings.DEFAULT_FROM_EMAIL, to=recipients)
        msg.attach_alternative(html, 'text/html')
        msg.send(fail_silently=False)
    except Exception as exc:  # pragma: no cover - delivery is best-effort
        logger.error('Institution notification failed (%s): %s', subject, exc)


# ── Track A: intake ─────────────────────────────────────────────────────────

class InstitutionRegisterView(APIView):
    """
    Public two-track onboarding intake endpoint.

    Track 1 — Standard Request Access (no ``invite_code``):
      Creates an institution in ``intake`` (``PENDING_EMAIL``) + ``school_admin``
      account + ``InstitutionApplication`` and sends the email-verification link.
      After verification it moves to ``PENDING_APPROVAL`` until a platform admin
      approves it and activates the trial.

    Track 2 — Single-Use Invite Code (``invite_code`` supplied):
      Validates and atomically consumes a hashed single-use ``ProofCode`` created
      by a platform admin, then activates the institution directly into
      ``TRIAL_ACTIVE`` (30-day trial) or ``ACTIVE`` according to the invite code.
    """
    permission_classes = [AllowAny]
    throttle_scope = 'register'

    def post(self, request):
        from .serializers import InstitutionRegistrationSerializer
        serializer = InstitutionRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        raw_invite = (data.get('invite_code') or '').strip()

        proof_code = None
        if raw_invite:
            with transaction.atomic():
                proof_code = (ProofCode.objects
                              .select_for_update()
                              .filter(code_hash=_hash(raw_invite))
                              .first())
                if proof_code is None or not proof_code.is_single_use_available:
                    return Response(
                        {'invite_code': 'Invalid, expired, or already used invite code.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                institution = Institution.objects.create(
                    name=data['institution_name'],
                    code=data['institution_code'].upper(),
                    contact_email=data['email'],
                    status=Institution.Status.INTAKE,
                )
                InstitutionSettings.objects.create(institution=institution)

                base_username = data.get('username') or data['email'].split('@')[0]
                username = base_username
                n = 1
                while User.objects.filter(username=username).exists():
                    username = f'{base_username}{n}'
                    n += 1

                admin = User.objects.create_user(
                    email=data['email'],
                    username=username,
                    password=data['password'],
                    first_name=data.get('first_name', ''),
                    last_name=data.get('last_name', ''),
                    role='school_admin',
                    institution=institution,
                    is_verified=True,
                )
                InstitutionMembership.objects.create(
                    user=admin, institution=institution,
                    role='school_admin', is_default=True,
                )
                proof_code.consume()
                _activate_institution_via_invite(
                    institution, proof_code, applicant=admin, request=request
                )

            logger.info(
                'Institution activated via single-use invite: %s (%s) -> %s',
                institution.name, institution.code, institution.status,
            )
            return Response({
                'message': (
                    'Invite code accepted. Your institution is active and ready to use.'
                ),
                'institution_id': str(institution.id),
                'institution_code': institution.code,
                'institution_name': institution.name,
                'email': admin.email,
                'status': institution.status,
                'lifecycle_stage': _lifecycle_stage(institution),
                'track': 'invite',
                'is_operational': institution.is_operational,
                'requires_email_verification': False,
                'trial_ends_at': (institution.trial_ends_at.isoformat()
                                  if institution.trial_ends_at else None),
                'login_url': f'{FRONTEND_URL}/login',
            }, status=status.HTTP_201_CREATED)

        # ── Track 1: Standard Request Access (PENDING_EMAIL → verify → PENDING_APPROVAL) ──
        with transaction.atomic():
            institution = Institution.objects.create(
                name=data['institution_name'],
                code=data['institution_code'].upper(),
                contact_email=data['email'],
                status=Institution.Status.INTAKE,
            )
            InstitutionSettings.objects.create(institution=institution)
            token = institution.generate_verification_token()

            base_username = data.get('username') or data['email'].split('@')[0]
            username = base_username
            n = 1
            while User.objects.filter(username=username).exists():
                username = f'{base_username}{n}'
                n += 1

            admin = User.objects.create_user(
                email=data['email'],
                username=username,
                password=data['password'],
                first_name=data.get('first_name', ''),
                last_name=data.get('last_name', ''),
                role='school_admin',
                institution=institution,
                is_verified=False,
            )
            InstitutionMembership.objects.create(
                user=admin, institution=institution,
                role='school_admin', is_default=True)

            InstitutionApplication.objects.create(
                institution=institution,
                applicant=admin,
                applicant_email=admin.email,
                applicant_name=f'{admin.first_name} {admin.last_name}'.strip(),
                institution_type=data.get('institution_type', ''),
                country=data.get('country', ''),
                notes=data.get('notes', ''),
                status=InstitutionApplication.Status.SUBMITTED,
                email_domain=_email_domain(admin.email),
            )

        verify_url = f'{FRONTEND_URL}/register/verify/{token}/'
        _send_verification_email(admin, institution, verify_url)

        logger.info('Institution application: %s (%s)', institution.name, institution.code)
        return Response({
            'message': (
                'Application received (status: PENDING_EMAIL). Please check your '
                'email to verify your address. After verification a platform '
                'administrator will review your application.'
            ),
            'institution_id': str(institution.id),
            'institution_code': institution.code,
            'institution_name': institution.name,
            'email': admin.email,
            'status': institution.status,
            'lifecycle_stage': 'PENDING_EMAIL',
            'track': 'approval',
            'is_operational': False,
            'requires_email_verification': True,
            'pending_url': f'{FRONTEND_URL}/onboarding/pending',
        }, status=status.HTTP_201_CREATED)


class EmailVerificationView(APIView):
    """
    Verify the applicant's email address.

    - Without an ``invite_code`` (Track 1): moves ``intake`` (PENDING_EMAIL) to
      ``pending_approval`` (does NOT start a trial).
    - With a valid single-use hashed ``invite_code`` (Track 2): marks email
      verified AND activates the institution directly into ``TRIAL_ACTIVE`` or
      ``ACTIVE`` according to the invite code.
    """
    permission_classes = [AllowAny]
    throttle_scope = 'verify'

    def _verify(self, request, token, raw_invite=''):
        raw_invite = (raw_invite or '').strip()
        with transaction.atomic():
            institution = (Institution.objects
                           .select_for_update()
                           .filter(verification_token=token,
                                   status=Institution.Status.INTAKE)
                           .first())
            if institution is None:
                return Response(
                    {'detail': 'Invalid or expired verification link.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if raw_invite:
                proof_code = (ProofCode.objects
                              .select_for_update()
                              .filter(code_hash=_hash(raw_invite))
                              .first())
                if proof_code is None or not proof_code.is_single_use_available:
                    return Response(
                        {'invite_code': 'Invalid, expired, or already used invite code.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                applicant = (User.objects
                             .filter(institution=institution, role='school_admin')
                             .first())
                proof_code.consume()
                _activate_institution_via_invite(
                    institution, proof_code, applicant=applicant, request=request
                )
                AuditService.log(
                    user=None, action='INSTITUTION_EMAIL_VERIFIED',
                    resource_type='institution', resource_id=str(institution.id),
                    request=request)
                return Response({
                    'message': (
                        'Email verified and single-use invite code accepted. '
                        'Your institution is now active.'
                    ),
                    'institution_id': str(institution.id),
                    'institution_code': institution.code,
                    'institution_name': institution.name,
                    'status': institution.status,
                    'lifecycle_stage': _lifecycle_stage(institution),
                    'track': 'invite',
                    'is_operational': institution.is_operational,
                    'trial_ends_at': (institution.trial_ends_at.isoformat()
                                      if institution.trial_ends_at else None),
                    'login_url': f'{FRONTEND_URL}/login',
                })

            institution.verify_email()

            User.objects.filter(institution=institution,
                                role='school_admin').update(is_verified=True)

            application = getattr(institution, 'application', None)
            if application is not None:
                application.status = InstitutionApplication.Status.PENDING_APPROVAL
                application.save(update_fields=['status', 'updated_at'])

            AuditService.log(
                user=None, action='INSTITUTION_EMAIL_VERIFIED',
                resource_type='institution', resource_id=str(institution.id),
                request=request)

        logger.info('Institution email verified: %s', institution.name)
        return Response({
            'message': (
                'Email verified. Your application is now pending approval by a '
                'platform administrator.'
            ),
            'institution_id': str(institution.id),
            'institution_code': institution.code,
            'institution_name': institution.name,
            'status': institution.status,
            'lifecycle_stage': 'PENDING_APPROVAL',
            'track': 'approval',
            'is_operational': False,
            'pending_url': f'{FRONTEND_URL}/onboarding/pending',
            'login_url': f'{FRONTEND_URL}/login',
        })

    def get(self, request, token):
        return self._verify(request, token, request.query_params.get('invite_code', ''))

    def post(self, request, token):
        return self._verify(request, token, request.data.get('invite_code', ''))


class ResendVerificationView(APIView):
    """
    POST /api/v1/register/resend-verification/  { email } — non-enumerating.

    Always returns 200 with the same message regardless of whether the email
    belongs to an unverified, verified, or non-existent account.
    """
    permission_classes = [AllowAny]
    throttle_scope = 'password_reset'

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        generic_msg = (
            'If a pending application exists for that email address, a new '
            'verification link has been sent. Check your inbox and spam folder.'
        )
        if email:
            institution = (Institution.objects
                           .filter(contact_email__iexact=email,
                                   status=Institution.Status.INTAKE)
                           .first())
            if institution is not None:
                recently_updated = (
                    institution.updated_at
                    and (timezone.now() - institution.updated_at).total_seconds()
                    < VERIFICATION_RESEND_COOLDOWN_SECONDS
                )
                if not recently_updated:
                    admin = (User.objects
                             .filter(institution=institution,
                                     role='school_admin', is_active=True)
                             .first())
                    if admin is not None:
                        token = institution.generate_verification_token()
                        verify_url = f'{FRONTEND_URL}/register/verify/{token}/'
                        _send_verification_email(admin, institution, verify_url)
        return Response({'message': generic_msg}, status=status.HTTP_200_OK)


class InviteCodeDetailView(APIView):
    """
    GET /api/v1/register/invite-codes/<code>/ — validate a hashed single-use invite code.
    Returns non-enumerating 404 for nonexistent, expired, revoked, or already used codes.
    """
    permission_classes = [AllowAny]
    throttle_scope = 'invitation'

    def get(self, request, code):
        raw = (code or '').strip()
        if not raw:
            return Response(
                {'valid': False, 'detail': 'This invite code is invalid, expired, or has already been used.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        proof = ProofCode.objects.filter(code_hash=_hash(raw)).first()
        if proof is None or not proof.is_single_use_available:
            return Response(
                {'valid': False, 'detail': 'This invite code is invalid, expired, or has already been used.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({
            'valid': True,
            'institution_hint': proof.institution_hint,
            'activation_target': _normalize_activation_target(proof.activation_target),
            'expires_at': proof.expires_at,
            'remaining_uses': 1,
        })


class InviteCodeRedeemView(APIView):
    """
    POST /api/v1/register/invite-codes/redeem/  { invite_code }

    Allows an authenticated ``school_admin`` whose institution is currently
    awaiting email verification / approval to redeem a hashed single-use invite
    code and activate their institution directly into ``TRIAL_ACTIVE`` or ``ACTIVE``.
    """
    permission_classes = [IsAuthenticated]
    throttle_scope = 'verify'

    def post(self, request):
        user = request.user
        if user.role != 'school_admin' or not user.institution_id:
            return Response(
                {'detail': 'Only a School Admin with an institution can redeem an institution invite code.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        raw_invite = (request.data.get('invite_code') or request.data.get('code') or '').strip()
        if not raw_invite:
            return Response(
                {'invite_code': 'An invite code is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            institution = Institution.objects.select_for_update().get(pk=user.institution_id)
            if institution.status in Institution.OPERATIONAL_STATUSES:
                return Response(
                    {'detail': 'Your institution is already active.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if institution.status in (Institution.Status.SUSPENDED,
                                      Institution.Status.ARCHIVED):
                return Response(
                    {'detail': 'This institution is locked and cannot redeem an invite code.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            proof_code = (ProofCode.objects
                          .select_for_update()
                          .filter(code_hash=_hash(raw_invite))
                          .first())
            if proof_code is None or not proof_code.is_single_use_available:
                return Response(
                    {'invite_code': 'Invalid, expired, or already used invite code.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            proof_code.consume()
            _activate_institution_via_invite(
                institution, proof_code, applicant=user, request=request
            )

        application = getattr(institution, 'application', None)
        return Response({
            'message': 'Invite code redeemed. Your institution is now active.',
            'status': institution.status,
            'lifecycle_stage': _lifecycle_stage(institution),
            'is_operational': institution.is_operational,
            'trial_ends_at': (institution.trial_ends_at.isoformat()
                              if institution.trial_ends_at else None),
            'application': {
                'institution_id': str(institution.id),
                'institution_name': institution.name,
                'institution_code': institution.code,
                'status': institution.status,
                'lifecycle_stage': _lifecycle_stage(institution),
                'is_operational': institution.is_operational,
                'application_status': application.status if application else None,
                'trial_ends_at': (institution.trial_ends_at.isoformat()
                                  if institution.trial_ends_at else None),
            },
        })


class ProofSubmissionView(APIView):
    """
    POST /api/v1/register/proof/ — prove institutional legitimacy.

    Two proof methods are accepted:
    - ``email_domain``: the applicant's email is on an institutional domain
      (not a free mail provider) that matches the institution's contact email
      or another staff account.
    - ``referral_code``: a single-use, expiring referral code issued by a
      platform admin.

    On success the institution moves to ``proof_verified``.
    """
    permission_classes = [AllowAny]
    throttle_scope = 'verify'

    def post(self, request):
        institution_id = request.data.get('institution_id')
        method = (request.data.get('method') or '').strip()
        code = (request.data.get('code') or '').strip()

        if method not in ('email_domain', 'referral_code'):
            return Response(
                {'detail': 'method must be "email_domain" or "referral_code".'},
                status=status.HTTP_400_BAD_REQUEST)

        institution = (Institution.objects
                       .filter(id=institution_id).first())
        if institution is None:
            return Response({'detail': 'Institution not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if institution.status not in (Institution.Status.PENDING_APPROVAL,
                                      Institution.Status.INTAKE):
            return Response(
                {'detail': 'This institution is not awaiting proof.'},
                status=status.HTTP_400_BAD_REQUEST)

        application = getattr(institution, 'application', None)
        if application is None:
            return Response({'detail': 'No application on file.'},
                            status=status.HTTP_400_BAD_REQUEST)

        if method == 'email_domain':
            # The email verification link itself proves the applicant controls
            # an address on the institutional domain.
            if institution.verified_at is None:
                return Response(
                    {'detail': 'Email address has not been verified yet. '
                               'Verify your email address first.'},
                    status=status.HTTP_400_BAD_REQUEST)
            domain = (application.email_domain
                      or _email_domain(application.applicant_email))
            if not domain or domain in FREE_EMAIL_DOMAINS:
                return Response(
                    {'detail': 'A free email provider domain cannot be used as '
                               'proof. Use an institutional email or a referral code.'},
                    status=status.HTTP_400_BAD_REQUEST)
            application.email_domain_verified = True
            application.proof_method = InstitutionApplication.ProofMethod.EMAIL_DOMAIN
            application.proof_verified_at = timezone.now()
            application.status = InstitutionApplication.Status.PROOF_VERIFIED
            application.save(update_fields=[
                'email_domain_verified', 'proof_method', 'proof_verified_at',
                'status', 'updated_at'])
            institution.status = Institution.Status.PROOF_VERIFIED
            institution.save(update_fields=['status', 'updated_at'])
            AuditService.log(
                user=None, action='INSTITUTION_PROOF_VERIFIED',
                resource_type='institution', resource_id=str(institution.id),
                request=request, extra_data={'method': 'email_domain'})
            return Response({
                'message': 'Institutional domain verified. Awaiting platform approval.',
                'status': institution.status,
            })

        # ── referral code ────────────────────────────────────────────────
        if not code:
            return Response({'detail': 'A referral code is required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        proof = (ProofCode.objects
                 .filter(code_hash=_hash(code)).first())
        if proof is None or not proof.is_valid:
            return Response({'detail': 'Invalid or expired referral code.'},
                            status=status.HTTP_400_BAD_REQUEST)

        proof.uses += 1
        proof.save(update_fields=['uses'])
        application.proof_method = InstitutionApplication.ProofMethod.REFERRAL_CODE
        application.referral_code_used = code[:64]
        application.proof_verified_at = timezone.now()
        application.status = InstitutionApplication.Status.PROOF_VERIFIED
        application.save(update_fields=[
            'proof_method', 'referral_code_used', 'proof_verified_at',
            'status', 'updated_at'])
        institution.status = Institution.Status.PROOF_VERIFIED
        institution.save(update_fields=['status', 'updated_at'])
        AuditService.log(
            user=None, action='INSTITUTION_PROOF_VERIFIED',
            resource_type='institution', resource_id=str(institution.id),
            request=request, extra_data={'method': 'referral_code'})
        return Response({
            'message': 'Referral code accepted. Awaiting platform approval.',
            'status': institution.status,
        })


class ApplicationStatusView(APIView):
    """GET /api/v1/register/application/ — the signed-in applicant's status."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        institution = getattr(request.user, 'institution', None)
        if institution is None:
            return Response({'detail': 'No institution context.'},
                            status=status.HTTP_400_BAD_REQUEST)
        application = getattr(institution, 'application', None)
        used_invite = bool(
            application and (application.referral_code_used or '').startswith('invite:')
        )
        return Response({
            'institution_id': str(institution.id),
            'institution_name': institution.name,
            'institution_code': institution.code,
            'contact_email': institution.contact_email,
            'status': institution.status,
            'lifecycle_stage': _lifecycle_stage(institution),
            'track': 'invite' if used_invite else 'approval',
            'is_operational': institution.is_operational,
            'can_redeem_invite': (
                not institution.is_operational
                and institution.status not in (Institution.Status.SUSPENDED,
                                               Institution.Status.ARCHIVED)
            ),
            'application_status': application.status if application else None,
            'proof_method': application.proof_method if application else '',
            'email_verified': institution.verified_at is not None,
            'rejection_reason': application.rejection_reason if application else '',
            'trial_ends_at': (institution.trial_ends_at.isoformat()
                              if institution.trial_ends_at else None),
        })


# ── Track A: platform admin review ──────────────────────────────────────────

class ApplicationListView(APIView):
    """GET /api/v1/register/applications/ — platform admin review queue."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.role != 'super_admin':
            return Response({'detail': 'Platform Super Admin access required.'},
                            status=status.HTTP_403_FORBIDDEN)
        qs = InstitutionApplication.objects.select_related(
            'institution', 'applicant', 'reviewed_by').all()
        status_filter = request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)
        all_apps = InstitutionApplication.objects.all()
        summary = {
            'total': all_apps.count(),
            'pending': all_apps.filter(status__in=[
                InstitutionApplication.Status.SUBMITTED,
                InstitutionApplication.Status.PENDING_APPROVAL,
                InstitutionApplication.Status.PROOF_VERIFIED,
            ]).count(),
            'approved': all_apps.filter(status=InstitutionApplication.Status.APPROVED).count(),
            'trial_active': all_apps.filter(status=InstitutionApplication.Status.TRIAL_ACTIVE).count(),
            'rejected': all_apps.filter(status=InstitutionApplication.Status.REJECTED).count(),
        }
        return Response({
            'count': qs.count(),
            'summary': summary,
            'results': [_application_payload(a) for a in qs],
        })


def _application_payload(app):
    return {
        'id': str(app.id),
        'institution_id': str(app.institution_id),
        'institution_name': app.institution.name,
        'institution_code': app.institution.code,
        'institution_status': app.institution.status,
        'applicant_email': app.applicant_email,
        'applicant_name': app.applicant_name,
        'institution_type': app.institution_type,
        'country': app.country,
        'notes': app.notes,
        'status': app.status,
        'proof_method': app.proof_method,
        'email_domain': app.email_domain,
        'email_domain_verified': app.email_domain_verified,
        'referral_code_used': app.referral_code_used,
        'proof_verified_at': app.proof_verified_at,
        'reviewed_by': app.reviewed_by.email if app.reviewed_by else None,
        'reviewed_at': app.reviewed_at,
        'rejection_reason': app.rejection_reason,
        'trial_ends_at': app.trial_ends_at,
        'created_at': app.created_at,
    }


class ApplicationApproveView(APIView):
    """POST /api/v1/register/applications/<pk>/approve/ — human approval."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if request.user.role != 'super_admin':
            return Response({'detail': 'Platform Super Admin access required.'},
                            status=status.HTTP_403_FORBIDDEN)
        application = (InstitutionApplication.objects.select_related('institution')
                       .filter(pk=pk).first())
        if application is None:
            return Response({'detail': 'Application not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if application.status not in (
                InstitutionApplication.Status.PROOF_VERIFIED,
                InstitutionApplication.Status.PENDING_APPROVAL,
                InstitutionApplication.Status.SUBMITTED):
            return Response(
                {'detail': f'Application cannot be approved from status '
                           f'"{application.status}".'},
                status=status.HTTP_400_BAD_REQUEST)

        institution = application.institution
        institution.approve()
        application.status = InstitutionApplication.Status.APPROVED
        application.reviewed_by = request.user
        application.reviewed_at = timezone.now()
        application.rejection_reason = ''
        application.save(update_fields=[
            'status', 'reviewed_by', 'reviewed_at', 'rejection_reason',
            'updated_at'])

        AuditService.log(
            user=request.user, action='INSTITUTION_APPROVED',
            resource_type='institution', resource_id=str(institution.id),
            request=request)
        _notify_institution_admins(
            institution, 'Your FaceTrack institution has been approved',
            'emails/institution_approved.html',
            {'institution_name': institution.name,
             'login_url': f'{FRONTEND_URL}/login'})
        return Response({
            'message': 'Institution approved. You can now start its trial.',
            'status': institution.status,
            'application': _application_payload(application),
        })


class ApplicationRejectView(APIView):
    """POST /api/v1/register/applications/<pk>/reject/ — reject with reason."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if request.user.role != 'super_admin':
            return Response({'detail': 'Platform Super Admin access required.'},
                            status=status.HTTP_403_FORBIDDEN)
        application = (InstitutionApplication.objects.select_related('institution')
                       .filter(pk=pk).first())
        if application is None:
            return Response({'detail': 'Application not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        reason = (request.data.get('reason') or '').strip()
        if len(reason) < 5:
            return Response({'detail': 'A rejection reason (min 5 characters) is required.'},
                            status=status.HTTP_400_BAD_REQUEST)

        institution = application.institution
        institution.reject(reason)
        application.status = InstitutionApplication.Status.REJECTED
        application.reviewed_by = request.user
        application.reviewed_at = timezone.now()
        application.rejection_reason = reason
        application.save(update_fields=[
            'status', 'reviewed_by', 'reviewed_at', 'rejection_reason',
            'updated_at'])
        AuditService.log(
            user=request.user, action='INSTITUTION_REJECTED',
            resource_type='institution', resource_id=str(institution.id),
            request=request, extra_data={'reason': reason})
        _notify_institution_admins(
            institution, 'Your FaceTrack institution application was not approved',
            'emails/institution_rejected.html',
            {'institution_name': institution.name, 'reason': reason})
        return Response({
            'message': 'Application rejected.',
            'status': institution.status,
            'application': _application_payload(application),
        })


class ApplicationActivateTrialView(APIView):
    """POST /api/v1/register/applications/<pk>/activate-trial/ — start trial."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if request.user.role != 'super_admin':
            return Response({'detail': 'Platform Super Admin access required.'},
                            status=status.HTTP_403_FORBIDDEN)
        application = (InstitutionApplication.objects.select_related('institution')
                       .filter(pk=pk).first())
        if application is None:
            return Response({'detail': 'Application not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if application.status != InstitutionApplication.Status.APPROVED:
            return Response(
                {'detail': 'The application must be approved before the trial '
                           'can be activated.'},
                status=status.HTTP_400_BAD_REQUEST)

        days = int(request.data.get('days') or 30)
        institution = application.institution
        institution.activate_trial(days=days)
        application.status = InstitutionApplication.Status.TRIAL_ACTIVE
        application.trial_ends_at = institution.trial_ends_at
        application.save(update_fields=['status', 'trial_ends_at', 'updated_at'])
        AuditService.log(
            user=request.user, action='INSTITUTION_TRIAL_ACTIVATED',
            resource_type='institution', resource_id=str(institution.id),
            request=request, extra_data={'days': days})
        return Response({
            'message': f'Trial activated for {days} days.',
            'status': institution.status,
            'trial_ends_at': institution.trial_ends_at.isoformat(),
            'application': _application_payload(application),
        })


class ProofCodeListCreateView(APIView):
    """GET/POST /api/v1/register/proof-codes/ — platform admin referral codes."""
    permission_classes = [IsAuthenticated]

    def _guard(self, request):
        if request.user.role != 'super_admin':
            return Response({'detail': 'Platform Super Admin access required.'},
                            status=status.HTTP_403_FORBIDDEN)
        return None

    def get(self, request):
        denied = self._guard(request)
        if denied:
            return denied
        codes = ProofCode.objects.select_related('created_by').all()
        return Response({
            'count': codes.count(),
            'results': [{
                'id': str(c.id),
                'label': c.label,
                'institution_hint': c.institution_hint,
                'activation_target': c.activation_target,
                'expires_at': c.expires_at,
                'max_uses': c.max_uses,
                'uses': c.uses,
                'is_valid': c.is_valid,
                'is_single_use_available': c.is_single_use_available,
                'revoked_at': c.revoked_at,
                'created_by': c.created_by.email if c.created_by else None,
                'created_at': c.created_at,
            } for c in codes],
        })

    def post(self, request):
        denied = self._guard(request)
        if denied:
            return denied
        label = (request.data.get('label') or '').strip()[:200]
        institution_hint = (request.data.get('institution_hint') or '').strip()[:200]
        expires_hours = int(request.data.get('expires_hours') or 72)
        single_use = request.data.get('single_use', True)
        max_uses = 1 if single_use else int(request.data.get('max_uses') or 1)
        activation_target = _normalize_activation_target(
            request.data.get('activation_target')
        )
        raw = secrets.token_urlsafe(18)
        proof = ProofCode.objects.create(
            code_hash=_hash(raw),
            label=label,
            institution_hint=institution_hint,
            activation_target=activation_target,
            expires_at=timezone.now() + timedelta(hours=expires_hours),
            max_uses=max(1, min(max_uses, 50)),
            created_by=request.user,
        )
        AuditService.log(
            user=request.user, action='PROOF_CODE_CREATED',
            resource_type='proof_code', resource_id=str(proof.id),
            request=request,
            extra_data={'activation_target': activation_target, 'max_uses': proof.max_uses})
        # The raw code is shown exactly once — only its hash is stored.
        return Response({
            'id': str(proof.id),
            'code': raw,
            'label': proof.label,
            'institution_hint': proof.institution_hint,
            'activation_target': proof.activation_target,
            'expires_at': proof.expires_at,
            'max_uses': proof.max_uses,
            'invite_url': f'{FRONTEND_URL}/invite/{raw}',
        }, status=status.HTTP_201_CREATED)


class ProofCodeRevokeView(APIView):
    """POST /api/v1/register/proof-codes/<pk>/revoke/ — revoke an active hashed invite code."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if request.user.role != 'super_admin':
            return Response({'detail': 'Platform Super Admin access required.'},
                            status=status.HTTP_403_FORBIDDEN)
        proof = ProofCode.objects.filter(pk=pk).first()
        if proof is None:
            return Response({'detail': 'Referral code not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if proof.revoked_at is not None:
            return Response({'detail': 'Referral code is already revoked.'},
                            status=status.HTTP_400_BAD_REQUEST)
        proof.revoked_at = timezone.now()
        proof.save(update_fields=['revoked_at'])
        AuditService.log(
            user=request.user, action='PROOF_CODE_REVOKED',
            resource_type='proof_code', resource_id=str(proof.id),
            request=request, extra_data={'label': proof.label})
        return Response({
            'id': str(proof.id),
            'label': proof.label,
            'revoked_at': proof.revoked_at,
            'is_valid': False,
        })


# ── Track B: invitation-only staff membership ───────────────────────────────

def _can_invite(inviter, role):
    """Role authority matrix for invitations (server-side)."""
    if inviter.role == 'super_admin':
        return role in Invitation.INVITABLE_ROLES
    if inviter.role == 'school_admin':
        # A school admin may invite any institution role except another
        # school_admin (privilege escalation guard).
        return role in ('department_admin', 'lecturer',
                        'attendance_officer', 'technical_operator')
    return False


class InvitationListCreateView(APIView):
    """
    GET/POST /api/v1/register/invitations/ — school admins invite staff.

    The invitation is always scoped to the inviter's institution (resolved
    server-side) and the role is validated against the inviter's authority.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from facetrack.tenancy import resolve_institution
        if request.user.role == 'super_admin':
            # Platform admins are not pinned to an institution: they may list
            # every invitation, or narrow to one with ?institution_id=.
            institution = resolve_institution(
                request, request.query_params.get('institution_id'))
            qs = Invitation.objects.select_related(
                'invited_by', 'accepted_by', 'institution')
            if institution is not None:
                qs = qs.filter(institution=institution)
        else:
            institution = resolve_institution(request)
            if institution is None:
                return Response({'detail': 'An institution must be specified.'},
                                status=status.HTTP_400_BAD_REQUEST)
            qs = Invitation.objects.filter(institution=institution).select_related(
                'invited_by', 'accepted_by')
        return Response({
            'count': qs.count(),
            'results': [_invitation_payload(inv) for inv in qs],
        })

    def post(self, request):
        from facetrack.tenancy import resolve_institution
        from .serializers import InvitationCreateSerializer

        # A super_admin must say which institution the invitation belongs to.
        institution = resolve_institution(
            request, request.data.get('institution_id'))
        if institution is None:
            return Response({'detail': 'An institution must be specified.'},
                            status=status.HTTP_400_BAD_REQUEST)

        serializer = InvitationCreateSerializer(data=request.data,
                                                context={'request': request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        role = data['role']

        if not _can_invite(request.user, role):
            return Response(
                {'detail': 'You are not allowed to invite a user with that role.'},
                status=status.HTTP_403_FORBIDDEN)

        raw_token = secrets.token_urlsafe(32)
        invitation = Invitation.objects.create(
            institution=institution,
            email=data['email'].lower(),
            role=role,
            department=data.get('department'),
            invited_by=request.user,
            token_hash=_hash(raw_token),
            expires_at=timezone.now() + timedelta(hours=data.get('expires_hours') or 72),
        )
        AuditService.log(
            user=request.user, action='INVITATION_CREATED',
            resource_type='invitation', resource_id=str(invitation.id),
            request=request,
            extra_data={'email': invitation.email, 'role': role})
        accept_url = f'{FRONTEND_URL}/register/invitation/{raw_token}'
        _send_invitation_email(invitation, accept_url)
        payload = _invitation_payload(invitation)
        payload['accept_url'] = accept_url
        payload['invite_url'] = f'{FRONTEND_URL}/invite/{raw_token}'
        return Response(payload, status=status.HTTP_201_CREATED)


def _invitation_payload(inv):
    return {
        'id': str(inv.id),
        'email': inv.email,
        'role': inv.role,
        'institution_id': str(inv.institution_id),
        'institution_name': inv.institution.name,
        'department': str(inv.department_id) if inv.department_id else None,
        'status': inv.status,
        'expires_at': inv.expires_at,
        'accepted_at': inv.accepted_at,
        'created_at': inv.created_at,
    }


class InvitationRevokeView(APIView):
    """POST /api/v1/register/invitations/<pk>/revoke/ — revoke a pending invite."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from facetrack.tenancy import resolve_institution
        if request.user.role == 'super_admin':
            # Platform admins may revoke any invitation, regardless of
            # institution.
            invitation = Invitation.objects.filter(pk=pk).first()
        else:
            institution = resolve_institution(request)
            invitation = (Invitation.objects.filter(pk=pk)
                          .filter(institution=institution).first()
                          if institution else None)
        if invitation is None:
            return Response({'detail': 'Invitation not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if invitation.status == Invitation.Status.ACCEPTED:
            return Response({'detail': 'Accepted invitations cannot be revoked.'},
                            status=status.HTTP_400_BAD_REQUEST)
        invitation.status = Invitation.Status.REVOKED
        invitation.save(update_fields=['status', 'updated_at'])
        AuditService.log(
            user=request.user, action='INVITATION_REVOKED',
            resource_type='invitation', resource_id=str(invitation.id),
            request=request)
        return Response({'message': 'Invitation revoked.',
                         'status': invitation.status})


class InvitationDetailView(APIView):
    """GET /api/v1/register/invitations/<token>/ — public invite inspection."""
    permission_classes = [AllowAny]
    throttle_scope = 'invitation'

    def get(self, request, token):
        invitation = (Invitation.objects
                      .select_related('institution')
                      .filter(token_hash=_hash(token)).first())
        if invitation is None:
            return Response({'detail': 'Invitation not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if not invitation.is_valid:
            return Response(
                {'detail': 'This invitation has expired or is no longer valid.',
                 'status': invitation.status},
                status=status.HTTP_400_BAD_REQUEST)
        return Response({
            'email': invitation.email,
            'role': invitation.role,
            'institution_name': invitation.institution.name,
            'expires_at': invitation.expires_at,
            'already_registered': User.objects.filter(
                email__iexact=invitation.email).exists(),
        })


class InvitationAcceptView(APIView):
    """
    POST /api/v1/register/invitations/<token>/accept/
    body: {password, first_name?, last_name?}

    Creates the staff account (if the email is new) and the institution
    membership, then consumes the invitation. A user who already has an
    account is NOT re-created — the invitation is linked to the existing
    account only when the email matches exactly.
    """
    permission_classes = [AllowAny]
    throttle_scope = 'invitation'

    def post(self, request, token):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError

        invitation = (Invitation.objects
                      .select_related('institution')
                      .filter(token_hash=_hash(token)).first())
        if invitation is None:
            return Response({'detail': 'Invitation not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if not invitation.is_valid:
            return Response(
                {'detail': 'This invitation has expired or is no longer valid.'},
                status=status.HTTP_400_BAD_REQUEST)

        password = request.data.get('password') or ''
        first_name = (request.data.get('first_name') or '').strip()[:100]
        last_name = (request.data.get('last_name') or '').strip()[:100]

        existing = User.objects.filter(email__iexact=invitation.email).first()
        if existing is None:
            if len(password) < 8:
                return Response({'password': 'Password must be at least 8 characters.'},
                                status=status.HTTP_400_BAD_REQUEST)
            try:
                validate_password(password)
            except DjangoValidationError as exc:
                return Response({'password': list(exc.messages)},
                                status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            if existing is None:
                username = invitation.email.split('@')[0]
                base = username
                n = 1
                while User.objects.filter(username=username).exists():
                    username = f'{base}{n}'
                    n += 1
                user = User.objects.create_user(
                    email=invitation.email,
                    username=username,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    role=invitation.role,
                    institution=invitation.institution,
                    is_verified=True,
                )
            else:
                user = existing
                # Never escalate an existing account's role via an invitation.
                if user.role == 'super_admin':
                    return Response(
                        {'detail': 'This account cannot accept an invitation.'},
                        status=status.HTTP_400_BAD_REQUEST)

            membership, created = InstitutionMembership.objects.get_or_create(
                user=user, institution=invitation.institution,
                defaults={'role': invitation.role,
                          'department': invitation.department,
                          'is_default': user.institution_id is None})
            if not created and membership.role != invitation.role:
                membership.role = invitation.role
                membership.save(update_fields=['role'])

            invitation.status = Invitation.Status.ACCEPTED
            invitation.accepted_at = timezone.now()
            invitation.accepted_by = user
            invitation.save(update_fields=['status', 'accepted_at', 'accepted_by',
                                           'updated_at'])

        AuditService.log(
            user=user, action='INVITATION_ACCEPTED',
            resource_type='invitation', resource_id=str(invitation.id),
            request=request)
        return Response({
            'message': 'Invitation accepted. You can now sign in.',
            'email': user.email,
            'role': invitation.role,
            'institution_name': invitation.institution.name,
            'login_url': f'{FRONTEND_URL}/login',
        }, status=status.HTTP_200_OK)


# ── Onboarding (unchanged semantics, Stage 3 status names) ─────────────────

class OnboardingStatusView(APIView):
    """
    Read or advance the onboarding wizard step for the authenticated
    school admin's institution.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from facetrack.tenancy import resolve_institution
        institution = resolve_institution(request)
        if not institution:
            return Response({'detail': 'No institution context.'},
                            status=status.HTTP_400_BAD_REQUEST)

        current_idx = (ONBOARDING_STEPS.index(institution.onboarding_step)
                       if institution.onboarding_step in ONBOARDING_STEPS else 0)

        from apps.integration.setup_status import build_db_verified_setup_status
        db_status = build_db_verified_setup_status(institution)

        return Response({
            'institution_id': str(institution.id),
            'institution_name': institution.name,
            'current_step': institution.onboarding_step,
            'current_step_index': current_idx,
            'total_steps': len(ONBOARDING_STEPS),
            'steps': ONBOARDING_STEPS,
            'is_complete': institution.onboarding_step == 'ready',
            'status': institution.status,
            'is_trial': institution.is_trial_active,
            'trial_ends_at': (institution.trial_ends_at.isoformat()
                              if institution.trial_ends_at else None),
            # Phase 3: 5 DB-verified setup steps (additive, backwards-compatible)
            'db_verified': db_status['db_verified'],
            'verified_steps': db_status['verified_steps'],
            'verified_count': db_status['verified_count'],
            'verified_complete': db_status['verified_complete'],
            'next_unverified_step': db_status['next_unverified_step'],
            'canonical_counts': db_status['canonical_counts'],
        })

    def patch(self, request):
        """Mark the next onboarding step as reached."""
        from facetrack.tenancy import resolve_institution
        institution = resolve_institution(request)
        if not institution:
            return Response({'detail': 'No institution context.'},
                            status=status.HTTP_400_BAD_REQUEST)

        new_step = request.data.get('step')
        if new_step not in ONBOARDING_STEPS:
            return Response(
                {'detail': f'Invalid step. Valid steps: {ONBOARDING_STEPS}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        current_idx = (ONBOARDING_STEPS.index(institution.onboarding_step)
                       if institution.onboarding_step in ONBOARDING_STEPS else 0)
        new_idx = ONBOARDING_STEPS.index(new_step)
        if new_idx < current_idx:
            return Response(
                {'detail': 'Cannot go back to a previous onboarding step.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        institution.onboarding_step = new_step
        institution.save(update_fields=['onboarding_step'])

        # Activate institution when onboarding completes (legacy trial path).
        if new_step == 'ready' and institution.status in (
                Institution.Status.TRIAL, Institution.Status.TRIAL_ACTIVE):
            institution.status = Institution.Status.ACTIVE
            institution.save(update_fields=['status'])

        return Response({
            'step': institution.onboarding_step,
            'is_complete': institution.onboarding_step == 'ready',
        })


# ── DPA record ──────────────────────────────────────────────────────────────

class DPARecordListView(APIView):
    """GET /api/v1/register/dpa/ — DPA acceptance history for the institution."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from facetrack.tenancy import resolve_institution
        institution = resolve_institution(request)
        if institution is None:
            return Response({'detail': 'No institution context.'},
                            status=status.HTTP_400_BAD_REQUEST)
        records = DPARecord.objects.filter(institution=institution)
        return Response({
            'count': records.count(),
            'results': [{
                'id': str(r.id),
                'version': r.version,
                'accepted_by': r.accepted_by_email,
                'accepted_at': r.accepted_at,
                'ip_address': r.ip_address,
            } for r in records],
        })


# ── Email helpers ───────────────────────────────────────────────────────────

def _send_verification_email(user, institution, verify_url: str):
    """Send email verification link to the new school admin."""
    try:
        from django.core.mail import EmailMultiAlternatives
        from django.template.loader import render_to_string
        from django.utils.html import strip_tags

        html = render_to_string('emails/email_verification.html', {
            'first_name': user.first_name or user.email,
            'institution_name': institution.name,
            'verify_url': verify_url,
            'support_email': getattr(settings, 'FACETRACK_SUPPORT_EMAIL',
                                     settings.DEFAULT_FROM_EMAIL),
        })
        msg = EmailMultiAlternatives(
            subject='Verify your FaceTrack institution email',
            body=strip_tags(html),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        )
        msg.attach_alternative(html, 'text/html')
        msg.send(fail_silently=False)
        logger.info('Verification email sent to %s', user.email)
    except Exception as e:
        logger.error('Verification email failed for %s: %s', user.email, e)


def _send_invitation_email(invitation, accept_url: str):
    try:
        from django.core.mail import EmailMultiAlternatives
        from django.template.loader import render_to_string
        from django.utils.html import strip_tags

        html = render_to_string('emails/staff_invitation.html', {
            'institution_name': invitation.institution.name,
            'role': invitation.role.replace('_', ' ').title(),
            'invited_by': (invitation.invited_by.full_name
                           if invitation.invited_by else 'your administrator'),
            'accept_url': accept_url,
            'expires_at': invitation.expires_at,
            'support_email': getattr(settings, 'FACETRACK_SUPPORT_EMAIL',
                                     settings.DEFAULT_FROM_EMAIL),
        })
        msg = EmailMultiAlternatives(
            subject=f'You have been invited to {invitation.institution.name} on FaceTrack',
            body=strip_tags(html),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[invitation.email],
        )
        msg.attach_alternative(html, 'text/html')
        msg.send(fail_silently=False)
        logger.info('Invitation email sent to %s', invitation.email)
    except Exception as e:
        logger.error('Invitation email failed for %s: %s', invitation.email, e)
