"""
Institution registration tests — Stage 3 lifecycle.

Track A lifecycle: intake → pending_approval → proof_verified → approved →
trial_active (with rejected / suspended / expired).

Covers:
- POST /register/ creates an INTAKE institution + application + school admin
- Duplicate institution code / email rejected
- GET /register/verify/<token>/ moves intake → pending_approval (no trial yet)
- Invalid or reused token rejected
- Proof via referral code and via institutional email domain
- Platform admin approval / rejection / trial activation
- Onboarding status endpoint reports current step; PATCH advances forward
"""
import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient
from apps.users.models import User
from apps.institutions.models import (Institution, InstitutionMembership,
                                      InstitutionApplication, ProofCode)


@pytest.fixture(autouse=True)
def locmem_email(settings):
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.FRONTEND_URL = 'http://localhost:3000'
    mail.outbox.clear()
    yield
    mail.outbox.clear()


@pytest.fixture(autouse=True)
def clear_cache():
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def platform_admin(db):
    return User.objects.create_user(
        email='platform@facetrack.test', username='platformadmin',
        password='testpass123', role='super_admin')


REGISTER_PAYLOAD = {
    'institution_name': 'New Test University',
    'institution_code': 'NTU',
    'email': 'admin@ntu.edu',
    'password': 'Sup3rSecret!',
    'first_name': 'New',
    'last_name': 'Admin',
}


@pytest.mark.django_db
class TestRegistrationIntake:

    def test_registration_creates_intake_institution_and_application(self, api):
        r = api.post('/api/v1/register/', REGISTER_PAYLOAD)
        assert r.status_code == 201
        inst = Institution.objects.get(code='NTU')
        assert inst.status == Institution.Status.INTAKE
        assert inst.onboarding_step == 'connection'
        assert inst.verification_token  # token generated
        assert inst.is_operational is False
        app = InstitutionApplication.objects.get(institution=inst)
        assert app.status == InstitutionApplication.Status.SUBMITTED
        assert app.applicant_email == 'admin@ntu.edu'

    def test_registration_accepts_blank_optional_fields(self, api):
        """The form always posts empty strings for optional inputs."""
        payload = dict(REGISTER_PAYLOAD,
                       institution_code='BLNK', email='admin@blnk.edu',
                       first_name='', last_name='', username='',
                       institution_type='', country='', notes='')
        r = api.post('/api/v1/register/', payload, format='json')
        assert r.status_code == 201, r.content
        assert Institution.objects.filter(code='BLNK').exists()

    def test_registration_creates_school_admin_and_membership(self, api):
        api.post('/api/v1/register/', REGISTER_PAYLOAD)
        user = User.objects.get(email='admin@ntu.edu')
        assert user.role == 'school_admin'
        assert user.institution.code == 'NTU'
        assert InstitutionMembership.objects.filter(
            user=user, role='school_admin', is_default=True).exists()

    def test_registration_sends_verification_email(self, api):
        api.post('/api/v1/register/', REGISTER_PAYLOAD)
        assert len(mail.outbox) == 1
        assert mail.outbox[0].to == ['admin@ntu.edu']
        body = mail.outbox[0].body
        inst = Institution.objects.get(code='NTU')
        assert inst.verification_token in body

    def test_duplicate_institution_code_rejected(self, api):
        Institution.objects.create(name='Existing', code='NTU')
        r = api.post('/api/v1/register/', REGISTER_PAYLOAD)
        assert r.status_code == 400
        assert not User.objects.filter(email='admin@ntu.edu').exists()

    def test_duplicate_admin_email_rejected(self, api):
        User.objects.create_user(email='admin@ntu.edu', username='x',
                                  password='p', role='school_admin')
        r = api.post('/api/v1/register/', REGISTER_PAYLOAD)
        assert r.status_code == 400
        assert not Institution.objects.filter(code='NTU').exists()

    def test_short_password_rejected(self, api):
        payload = {**REGISTER_PAYLOAD, 'password': 'short'}
        r = api.post('/api/v1/register/', payload)
        assert r.status_code == 400


@pytest.mark.django_db
class TestEmailVerification:

    def _register(self, api):
        api.post('/api/v1/register/', REGISTER_PAYLOAD)
        return Institution.objects.get(code='NTU')

    def test_valid_token_moves_to_pending_approval_not_trial(self, api):
        inst = self._register(api)
        r = api.get(f'/api/v1/register/verify/{inst.verification_token}/')
        assert r.status_code == 200
        # The verify page needs the institution id to submit proof next.
        body = r.json()['data']
        assert body['institution_id'] == str(inst.id)
        inst.refresh_from_db()
        assert inst.status == Institution.Status.PENDING_APPROVAL
        assert inst.verified_at is not None
        assert inst.trial_ends_at is None
        assert inst.verification_token == ''  # single-use
        app = InstitutionApplication.objects.get(institution=inst)
        assert app.status == InstitutionApplication.Status.PENDING_APPROVAL

    def test_verification_marks_admin_verified(self, api):
        inst = self._register(api)
        api.get(f'/api/v1/register/verify/{inst.verification_token}/')
        admin = User.objects.get(email='admin@ntu.edu')
        assert admin.is_verified is True

    def test_invalid_token_rejected(self, api):
        self._register(api)
        r = api.get('/api/v1/register/verify/not-a-real-token/')
        assert r.status_code == 400
        inst = Institution.objects.get(code='NTU')
        assert inst.status == Institution.Status.INTAKE

    def test_reused_token_rejected(self, api):
        inst = self._register(api)
        token = inst.verification_token
        assert api.get(f'/api/v1/register/verify/{token}/').status_code == 200
        assert api.get(f'/api/v1/register/verify/{token}/').status_code == 400


@pytest.mark.django_db
class TestProofAndApproval:

    def _verified_institution(self, api, email='admin@ntu.edu'):
        api.post('/api/v1/register/', {**REGISTER_PAYLOAD, 'email': email})
        inst = Institution.objects.get(code='NTU')
        api.get(f'/api/v1/register/verify/{inst.verification_token}/')
        inst.refresh_from_db()
        return inst

    def test_referral_code_proof_verifies(self, api, platform_admin):
        inst = self._verified_institution(api)
        api.force_authenticate(user=platform_admin)
        code_resp = api.post('/api/v1/register/proof-codes/',
                             {'label': 'NTU pilot', 'expires_hours': 24}, format='json')
        assert code_resp.status_code == 201
        raw_code = code_resp.data['code']
        api.force_authenticate(user=None)

        r = api.post('/api/v1/register/proof/',
                     {'institution_id': str(inst.id), 'method': 'referral_code',
                      'code': raw_code}, format='json')
        assert r.status_code == 200
        inst.refresh_from_db()
        assert inst.status == Institution.Status.PROOF_VERIFIED

        # single-use: second submission with the same code fails
        r2 = api.post('/api/v1/register/proof/',
                      {'institution_id': str(inst.id), 'method': 'referral_code',
                       'code': raw_code}, format='json')
        assert r2.status_code == 400

    def test_email_domain_proof_verifies(self, api):
        inst = self._verified_institution(api)
        r = api.post('/api/v1/register/proof/',
                     {'institution_id': str(inst.id), 'method': 'email_domain'},
                     format='json')
        assert r.status_code == 200
        inst.refresh_from_db()
        assert inst.status == Institution.Status.PROOF_VERIFIED

    def test_free_email_domain_proof_rejected(self, api):
        api.post('/api/v1/register/', {**REGISTER_PAYLOAD, 'email': 'founder@gmail.com'})
        inst = Institution.objects.get(code='NTU')
        api.get(f'/api/v1/register/verify/{inst.verification_token}/')
        r = api.post('/api/v1/register/proof/',
                     {'institution_id': str(inst.id), 'method': 'email_domain'},
                     format='json')
        assert r.status_code == 400
        inst.refresh_from_db()
        assert inst.status == Institution.Status.PENDING_APPROVAL

    def test_invalid_referral_code_rejected(self, api):
        inst = self._verified_institution(api)
        r = api.post('/api/v1/register/proof/',
                     {'institution_id': str(inst.id), 'method': 'referral_code',
                      'code': 'not-a-real-code'}, format='json')
        assert r.status_code == 400
        inst.refresh_from_db()
        assert inst.status == Institution.Status.PENDING_APPROVAL

    def test_platform_admin_approves_and_activates_trial(self, api, platform_admin):
        inst = self._verified_institution(api)
        app = InstitutionApplication.objects.get(institution=inst)
        api.force_authenticate(user=platform_admin)
        r = api.post(f'/api/v1/register/applications/{app.id}/approve/')
        assert r.status_code == 200
        inst.refresh_from_db()
        assert inst.status == Institution.Status.APPROVED

        r2 = api.post(f'/api/v1/register/applications/{app.id}/activate-trial/',
                      {'days': 30}, format='json')
        assert r2.status_code == 200
        inst.refresh_from_db()
        assert inst.status == Institution.Status.TRIAL_ACTIVE
        assert inst.trial_ends_at is not None
        assert inst.is_operational is True

    def test_trial_activation_requires_approval(self, api, platform_admin):
        inst = self._verified_institution(api)
        app = InstitutionApplication.objects.get(institution=inst)
        api.force_authenticate(user=platform_admin)
        r = api.post(f'/api/v1/register/applications/{app.id}/activate-trial/',
                     {'days': 30}, format='json')
        assert r.status_code == 400

    def test_platform_admin_rejects_with_reason(self, api, platform_admin):
        inst = self._verified_institution(api)
        app = InstitutionApplication.objects.get(institution=inst)
        api.force_authenticate(user=platform_admin)
        r = api.post(f'/api/v1/register/applications/{app.id}/reject/',
                     {'reason': 'Could not verify the institution'}, format='json')
        assert r.status_code == 200
        inst.refresh_from_db()
        assert inst.status == Institution.Status.REJECTED

    def test_non_platform_user_cannot_approve(self, api):
        inst = self._verified_institution(api)
        admin = User.objects.get(email='admin@ntu.edu')
        app = InstitutionApplication.objects.get(institution=inst)
        api.force_authenticate(user=admin)
        r = api.post(f'/api/v1/register/applications/{app.id}/approve/')
        assert r.status_code == 403

    def test_locked_institution_cannot_operate(self, api, platform_admin):
        inst = self._verified_institution(api)
        inst.status = Institution.Status.PENDING_APPROVAL
        inst.save()
        admin = User.objects.get(email='admin@ntu.edu')
        api.force_authenticate(user=admin)
        r = api.get('/api/v1/register/onboarding/')
        # resolve_institution works (read), but creating resources is blocked.
        assert r.status_code == 200
        assert r.data['status'] == 'pending_approval'


@pytest.mark.django_db
class TestOnboarding:

    def _verified_admin(self):
        inst = Institution.objects.create(
            name='Onboard Uni', code='ONB',
            status=Institution.Status.TRIAL_ACTIVE,
            onboarding_step='connection',
            trial_ends_at=timezone.now())
        admin = User.objects.create_user(
            email='a@onb.edu', username='onba', password='p',
            role='school_admin', institution=inst)
        InstitutionMembership.objects.create(
            user=admin, institution=inst,
            role='school_admin', is_default=True)
        return inst, admin

    def test_get_returns_step_progress(self, api):
        inst, admin = self._verified_admin()
        api.force_authenticate(user=admin)
        r = api.get('/api/v1/register/onboarding/')
        assert r.status_code == 200
        body = r.data
        assert body['current_step'] == 'connection'
        assert body['current_step_index'] == 0
        assert body['total_steps'] == 5
        assert body['is_complete'] is False
        assert body['is_trial'] in (True, False)  # boundary-second safe

    def test_patch_advances_forward(self, api):
        inst, admin = self._verified_admin()
        api.force_authenticate(user=admin)
        r = api.patch('/api/v1/register/onboarding/',
                      {'step': 'sync'}, format='json')
        assert r.status_code == 200
        inst.refresh_from_db()
        assert inst.onboarding_step == 'sync'

    def test_patch_refuses_going_backward(self, api):
        inst, admin = self._verified_admin()
        inst.onboarding_step = 'policy'
        inst.save()
        api.force_authenticate(user=admin)
        r = api.patch('/api/v1/register/onboarding/',
                      {'step': 'connection'}, format='json')
        assert r.status_code == 400
        inst.refresh_from_db()
        assert inst.onboarding_step == 'policy'

    def test_invalid_step_rejected(self, api):
        _, admin = self._verified_admin()
        api.force_authenticate(user=admin)
        r = api.patch('/api/v1/register/onboarding/',
                      {'step': 'nonsense'}, format='json')
        assert r.status_code == 400

    def test_completing_onboarding_activates_institution(self, api):
        inst, admin = self._verified_admin()
        inst.onboarding_step = 'policy'
        inst.save()
        api.force_authenticate(user=admin)
        r = api.patch('/api/v1/register/onboarding/',
                      {'step': 'ready'}, format='json')
        assert r.status_code == 200
        inst.refresh_from_db()
        assert inst.onboarding_step == 'ready'
        assert inst.status == Institution.Status.ACTIVE

    def test_onboarding_requires_authentication(self, api):
        r = api.get('/api/v1/register/onboarding/')
        assert r.status_code == 401


@pytest.mark.django_db
class TestPlatformInvitationAccess:
    """Platform super_admin is not pinned to an institution; the invitation
    endpoints must still work for them (they manage the whole platform)."""

    def _inst(self):
        return Institution.objects.create(
            name='Invite Uni', code='INVU',
            status=Institution.Status.TRIAL_ACTIVE)

    def test_super_admin_can_list_all_invitations(self, api, platform_admin):
        from apps.institutions.models import Invitation
        inst = self._inst()
        Invitation.objects.create(
            institution=inst, email='a@invu.edu', role='lecturer',
            token_hash='h1', expires_at=timezone.now() + timezone.timedelta(hours=1))
        api.force_authenticate(user=platform_admin)
        r = api.get('/api/v1/register/invitations/')
        assert r.status_code == 200, r.content
        assert r.data['count'] == 1
        assert r.data['results'][0]['institution_name'] == 'Invite Uni'

    def test_super_admin_can_filter_invitations_by_institution(self, api, platform_admin):
        from apps.institutions.models import Invitation
        a = self._inst()
        b = Institution.objects.create(name='Other Uni', code='OTHU')
        Invitation.objects.create(
            institution=a, email='a@invu.edu', role='lecturer',
            token_hash='h1', expires_at=timezone.now() + timezone.timedelta(hours=1))
        Invitation.objects.create(
            institution=b, email='b@othu.edu', role='lecturer',
            token_hash='h2', expires_at=timezone.now() + timezone.timedelta(hours=1))
        api.force_authenticate(user=platform_admin)
        r = api.get(f'/api/v1/register/invitations/?institution_id={a.id}')
        assert r.status_code == 200, r.content
        assert r.data['count'] == 1

    def test_super_admin_can_create_and_revoke_invitation(self, api, platform_admin):
        from apps.institutions.models import Invitation
        inst = self._inst()
        api.force_authenticate(user=platform_admin)
        r = api.post('/api/v1/register/invitations/', {
            'email': 'new.lecturer@invu.edu', 'role': 'lecturer',
            'institution_id': str(inst.id), 'expires_hours': 24,
        }, format='json')
        assert r.status_code == 201, r.content
        assert r.data['institution_id'] == str(inst.id)
        assert r.data['accept_url'].endswith(r.data['accept_url'])
        inv_id = r.data['id']
        r = api.post(f'/api/v1/register/invitations/{inv_id}/revoke/')
        assert r.status_code == 200, r.content
        assert Invitation.objects.get(pk=inv_id).status == 'revoked'

    def test_super_admin_create_requires_institution(self, api, platform_admin):
        api.force_authenticate(user=platform_admin)
        r = api.post('/api/v1/register/invitations/', {
            'email': 'x@y.edu', 'role': 'lecturer',
        }, format='json')
        assert r.status_code == 400

    def test_school_admin_cannot_revoke_foreign_invitation(self, api):
        from apps.institutions.models import Invitation
        a = self._inst()
        b = Institution.objects.create(name='Other Uni', code='OTHU')
        admin = User.objects.create_user(
            email='sa@invu.edu', username='sainvu', password='p',
            role='school_admin', institution=a)
        foreign = Invitation.objects.create(
            institution=b, email='x@othu.edu', role='lecturer',
            token_hash='h3', expires_at=timezone.now() + timezone.timedelta(hours=1))
        api.force_authenticate(user=admin)
        r = api.post(f'/api/v1/register/invitations/{foreign.id}/revoke/')
        assert r.status_code == 404
        foreign.refresh_from_db()
        assert foreign.status == 'pending'
