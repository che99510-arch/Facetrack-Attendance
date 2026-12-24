"""
Stage 3 security tests: invitation-only membership (Track B), role-escalation
guards, TOTP MFA, recent-auth step-up and the application review queue.
"""
import secrets
from datetime import timedelta

import pyotp
import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.users.models import User
from apps.institutions.models import (Institution, InstitutionMembership,
                                      Invitation, InstitutionApplication)
from apps.audit.models import SystemAuditLog
from apps.authentication import mfa as mfa_mod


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
def inst(db):
    return Institution.objects.create(name='Invite Uni', code='INVU', status='active')


@pytest.fixture
def school_admin(db, inst):
    user = User.objects.create_user(
        email='sa@invu.edu', username='invusa', password='testpass123',
        role='school_admin', institution=inst)
    InstitutionMembership.objects.create(
        user=user, institution=inst, role='school_admin', is_default=True)
    return user


@pytest.fixture
def platform_admin(db):
    return User.objects.create_user(
        email='platform@facetrack.test', username='platformadmin',
        password='testpass123', role='super_admin')


# ── Track B: invitations ────────────────────────────────────────────────────

@pytest.mark.django_db
class TestInvitations:

    def _invite(self, api, inviter, **extra):
        api.force_authenticate(user=inviter)
        payload = {'email': 'newlecturer@invu.edu', 'role': 'lecturer',
                   'expires_hours': 48}
        payload.update(extra)
        r = api.post('/api/v1/register/invitations/', payload, format='json')
        api.force_authenticate(user=None)
        return r

    def test_school_admin_creates_invitation(self, api, school_admin, inst):
        r = self._invite(api, school_admin)
        assert r.status_code == 201
        data = r.data
        assert data['email'] == 'newlecturer@invu.edu'
        assert data['role'] == 'lecturer'
        assert data['institution_id'] == str(inst.id)
        assert data['accept_url'].startswith('http://localhost:3000/register/invitation/')
        inv = Invitation.objects.get(email='newlecturer@invu.edu')
        assert inv.status == Invitation.Status.PENDING
        assert inv.token_hash  # hashed, not raw
        assert inv.token_hash not in data['accept_url']  # raw token is in URL only
        assert len(mail.outbox) == 1
        assert mail.outbox[0].to == ['newlecturer@invu.edu']

    def test_school_admin_cannot_invite_super_admin(self, api, school_admin):
        r = self._invite(api, school_admin, role='super_admin')
        assert r.status_code == 400

    def test_school_admin_cannot_invite_another_school_admin(self, api, school_admin):
        r = self._invite(api, school_admin, role='school_admin')
        assert r.status_code == 403

    def test_lecturer_cannot_invite(self, api, inst):
        lecturer = User.objects.create_user(
            email='lec@invu.edu', username='invulec', password='testpass123',
            role='lecturer', institution=inst)
        r = self._invite(api, lecturer)
        assert r.status_code == 403

    def test_invitation_is_institution_scoped(self, api, school_admin, inst):
        other = Institution.objects.create(name='Other Uni', code='OTHERU', status='active')
        r = self._invite(api, school_admin, institution=str(other.id))
        assert r.status_code == 201
        inv = Invitation.objects.get(email='newlecturer@invu.edu')
        # institution cannot be overridden by the request body
        assert inv.institution_id == inst.id

    def test_invitation_detail_and_accept_creates_account(self, api, school_admin, inst):
        r = self._invite(api, school_admin)
        token = r.data['accept_url'].rsplit('/', 1)[-1]
        detail = api.get(f'/api/v1/register/invitations/{token}/')
        assert detail.status_code == 200
        assert detail.data['role'] == 'lecturer'
        assert detail.data['institution_name'] == 'Invite Uni'

        accept = api.post(f'/api/v1/register/invitations/{token}/accept/',
                          {'password': 'Str0ngPass!23', 'first_name': 'Ada',
                           'last_name': 'Lovelace'}, format='json')
        assert accept.status_code == 200
        user = User.objects.get(email='newlecturer@invu.edu')
        assert user.role == 'lecturer'
        assert user.institution_id == inst.id
        assert user.is_verified is True
        assert InstitutionMembership.objects.filter(
            user=user, institution=inst, role='lecturer').exists()
        inv = Invitation.objects.get(email='newlecturer@invu.edu')
        assert inv.status == Invitation.Status.ACCEPTED

        # single-use: replaying the link fails
        again = api.post(f'/api/v1/register/invitations/{token}/accept/',
                         {'password': 'Str0ngPass!23'}, format='json')
        assert again.status_code == 400

    def test_expired_invitation_rejected(self, api, school_admin):
        r = self._invite(api, school_admin)
        token = r.data['accept_url'].rsplit('/', 1)[-1]
        Invitation.objects.update(expires_at=timezone.now() - timedelta(hours=1))
        assert api.get(f'/api/v1/register/invitations/{token}/').status_code == 400
        assert api.post(f'/api/v1/register/invitations/{token}/accept/',
                        {'password': 'Str0ngPass!23'}, format='json').status_code == 400

    def test_revoked_invitation_rejected(self, api, school_admin):
        r = self._invite(api, school_admin)
        inv = Invitation.objects.get(email='newlecturer@invu.edu')
        api.force_authenticate(user=school_admin)
        revoke = api.post(f'/api/v1/register/invitations/{inv.id}/revoke/')
        api.force_authenticate(user=None)
        assert revoke.status_code == 200
        token = r.data['accept_url'].rsplit('/', 1)[-1]
        assert api.get(f'/api/v1/register/invitations/{token}/').status_code == 400

    def test_accept_does_not_escalate_existing_super_admin(self, api, school_admin,
                                                            platform_admin):
        # Invite the platform admin's email — acceptance must be refused.
        r = self._invite(api, school_admin, email=platform_admin.email)
        assert r.status_code == 201
        token = r.data['accept_url'].rsplit('/', 1)[-1]
        resp = api.post(f'/api/v1/register/invitations/{token}/accept/',
                        {'password': 'whatever123'}, format='json')
        assert resp.status_code == 400
        platform_admin.refresh_from_db()
        assert platform_admin.role == 'super_admin'

    def test_membership_list_post_is_closed(self, api, school_admin, inst):
        other = User.objects.create_user(
            email='x@invu.edu', username='invux', password='testpass123',
            role='lecturer', institution=inst)
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/institutions/memberships/',
                     {'user': str(other.id), 'institution': str(inst.id),
                      'role': 'super_admin'}, format='json')
        assert r.status_code == 405

    def test_user_create_cannot_mint_super_admin(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/users/',
                     {'email': 'evil@x.com', 'username': 'evil', 'role': 'super_admin',
                      'password': 'Str0ngPass!23',
                      'confirm_password': 'Str0ngPass!23'}, format='json')
        assert r.status_code == 400
        assert not User.objects.filter(email='evil@x.com').exists()

    def test_user_create_binds_actor_institution(self, api, school_admin, inst):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/users/',
                     {'email': 'staff@invu.edu', 'username': 'invustaff',
                      'role': 'lecturer', 'password': 'Str0ngPass!23',
                      'confirm_password': 'Str0ngPass!23'}, format='json')
        assert r.status_code == 201
        user = User.objects.get(email='staff@invu.edu')
        assert user.institution_id == inst.id


# ── MFA ─────────────────────────────────────────────────────────────────────

@pytest.mark.django_db
class TestMFA:

    def _enrol(self, api, user):
        """Enrol via a real login (step-up requires a fresh JWT)."""
        login = api.post('/api/v1/auth/login/', {'email': user.email,
                                                 'password': 'testpass123'}, format='json')
        assert login.status_code == 200
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        r = api.post('/api/v1/auth/mfa/enrol/')
        assert r.status_code == 200, r.data
        secret = r.data['secret']
        code = pyotp.TOTP(secret).now()
        c = api.post('/api/v1/auth/mfa/enrol/confirm/', {'code': code}, format='json')
        assert c.status_code == 200, c.data
        api.credentials()
        return secret, c.data['recovery_codes']

    def test_enrol_requires_recent_auth(self, api, school_admin):
        # force_authenticate carries no auth_time claim → step-up required
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/auth/mfa/enrol/')
        assert r.status_code == 403
        api.force_authenticate(user=None)

    def test_enrol_returns_qr_and_confirm_enables(self, api, school_admin):
        login = api.post('/api/v1/auth/login/', {'email': 'sa@invu.edu',
                                                 'password': 'testpass123'}, format='json')
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        begin = api.post('/api/v1/auth/mfa/enrol/')
        assert begin.status_code == 200
        assert begin.data['qr_code'].startswith('data:image/png;base64,')
        assert 'otpauth://' in begin.data['provisioning_uri']
        secret = begin.data['secret']
        code = pyotp.TOTP(secret).now()
        confirm = api.post('/api/v1/auth/mfa/enrol/confirm/', {'code': code}, format='json')
        assert confirm.status_code == 200
        assert confirm.data['mfa_enabled'] is True
        assert len(confirm.data['recovery_codes']) == mfa_mod.RECOVERY_CODE_COUNT
        school_admin.refresh_from_db()
        assert school_admin.mfa_enabled is True
        # secret stored encrypted, not plaintext
        assert school_admin.mfa_secret and school_admin.mfa_secret != secret
        assert secret not in school_admin.mfa_secret
        api.credentials()

    def test_wrong_code_does_not_enable(self, api, school_admin):
        login = api.post('/api/v1/auth/login/', {'email': 'sa@invu.edu',
                                                 'password': 'testpass123'}, format='json')
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        api.post('/api/v1/auth/mfa/enrol/')
        bad = api.post('/api/v1/auth/mfa/enrol/confirm/', {'code': '000000'}, format='json')
        assert bad.status_code == 400
        school_admin.refresh_from_db()
        assert school_admin.mfa_enabled is False
        api.credentials()

    def test_login_with_mfa_requires_challenge(self, api, school_admin):
        self._enrol(api, school_admin)
        r = api.post('/api/v1/auth/login/', {'email': 'sa@invu.edu',
                                             'password': 'testpass123'}, format='json')
        assert r.status_code == 200
        assert r.data['mfa_required'] is True
        assert 'challenge_token' in r.data
        assert 'access' not in r.data
        # challenge token is NOT accepted as a session token
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['challenge_token']}")
        me = api.get('/api/v1/users/me/')
        assert me.status_code == 401

    def test_challenge_completes_login_with_totp(self, api, school_admin):
        secret, _ = self._enrol(api, school_admin)
        r = api.post('/api/v1/auth/login/', {'email': 'sa@invu.edu',
                                             'password': 'testpass123'}, format='json')
        challenge = r.data['challenge_token']
        code = pyotp.TOTP(secret).now()
        done = api.post('/api/v1/auth/mfa/challenge/',
                        {'challenge_token': challenge, 'code': code}, format='json')
        assert done.status_code == 200
        assert 'access' in done.data and 'refresh' in done.data
        assert done.data['user']['email'] == 'sa@invu.edu'

    def test_challenge_rejects_bad_code(self, api, school_admin):
        secret, _ = self._enrol(api, school_admin)
        r = api.post('/api/v1/auth/login/', {'email': 'sa@invu.edu',
                                             'password': 'testpass123'}, format='json')
        bad = api.post('/api/v1/auth/mfa/challenge/',
                       {'challenge_token': r.data['challenge_token'],
                        'code': '111111'}, format='json')
        assert bad.status_code == 401

    def test_recovery_code_is_single_use(self, api, school_admin):
        secret, codes = self._enrol(api, school_admin)
        r = api.post('/api/v1/auth/login/', {'email': 'sa@invu.edu',
                                             'password': 'testpass123'}, format='json')
        done = api.post('/api/v1/auth/mfa/challenge/',
                        {'challenge_token': r.data['challenge_token'],
                         'code': codes[0], 'recovery_code': True}, format='json')
        assert done.status_code == 200
        # second use of the same recovery code fails
        r2 = api.post('/api/v1/auth/login/', {'email': 'sa@invu.edu',
                                              'password': 'testpass123'}, format='json')
        again = api.post('/api/v1/auth/mfa/challenge/',
                         {'challenge_token': r2.data['challenge_token'],
                          'code': codes[0], 'recovery_code': True}, format='json')
        assert again.status_code == 401

    def test_mfa_events_are_audited(self, api, school_admin):
        self._enrol(api, school_admin)
        actions = set(SystemAuditLog.objects.filter(user=school_admin)
                      .values_list('action', flat=True))
        assert 'MFA_ENROL_STARTED' in actions
        assert 'MFA_ENABLED' in actions

    def test_disable_requires_password(self, api, school_admin):
        secret, _ = self._enrol(api, school_admin)
        login = api.post('/api/v1/auth/login/', {'email': 'sa@invu.edu',
                                                 'password': 'testpass123'}, format='json')
        done = api.post('/api/v1/auth/mfa/challenge/',
                        {'challenge_token': login.data['challenge_token'],
                         'code': pyotp.TOTP(secret).now()}, format='json')
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {done.data['access']}")
        bad = api.post('/api/v1/auth/mfa/disable/', {'password': 'wrong'}, format='json')
        assert bad.status_code == 400
        ok = api.post('/api/v1/auth/mfa/disable/', {'password': 'testpass123'}, format='json')
        assert ok.status_code == 200
        school_admin.refresh_from_db()
        assert school_admin.mfa_enabled is False
        api.credentials()


# ── Recent-auth step-up ─────────────────────────────────────────────────────

@pytest.mark.django_db
class TestStepUp:

    def _login_token(self, api, user):
        r = api.post('/api/v1/auth/login/', {'email': user.email,
                                             'password': 'testpass123'}, format='json')
        assert r.status_code == 200
        return r.data['access']

    def test_rotate_key_requires_recent_auth(self, api, school_admin, inst):
        from apps.integration.models import SMSConnection
        conn = SMSConnection.objects.create(institution=inst, name='Primary',
                                            adapter_type='simulated')
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/integration/connections/{conn.id}/rotate-key/',
                     {'credential': 'api_key'}, format='json')
        # force_authenticate has no JWT claims → step-up required
        assert r.status_code == 403
        assert r.data.get('error', {}).get('code') == 'step_up_required' \
            or 'step_up' in str(r.data).lower()

    def test_rotate_key_with_fresh_jwt_succeeds(self, api, school_admin, inst):
        from apps.integration.models import SMSConnection
        conn = SMSConnection.objects.create(institution=inst, name='Primary',
                                            adapter_type='simulated')
        token = self._login_token(api, school_admin)
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        r = api.post(f'/api/v1/integration/connections/{conn.id}/rotate-key/',
                     {'credential': 'api_key'}, format='json')
        assert r.status_code == 200
        assert r.data['credential'] == 'api_key'
        assert len(r.data['value']) > 20
        conn.refresh_from_db()
        assert conn.get_api_key() == r.data['value']
        assert conn.api_key_rotated_at is not None

    def test_rotate_webhook_secret(self, api, school_admin, inst):
        from apps.integration.models import SMSConnection
        conn = SMSConnection.objects.create(institution=inst, name='Hook',
                                            adapter_type='simulated')
        token = self._login_token(api, school_admin)
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        r = api.post(f'/api/v1/integration/connections/{conn.id}/rotate-key/',
                     {'credential': 'webhook_secret'}, format='json')
        assert r.status_code == 200
        conn.refresh_from_db()
        assert conn.get_webhook_secret() == r.data['value']


# ── Application review queue ────────────────────────────────────────────────

@pytest.mark.django_db
class TestApplicationQueue:

    def test_only_platform_admin_lists_applications(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.get('/api/v1/register/applications/')
        assert r.status_code == 403

    def test_platform_admin_lists_applications(self, api, platform_admin):
        inst = Institution.objects.create(name='Queue Uni', code='QUEUEU', status='intake')
        InstitutionApplication.objects.create(
            institution=inst, applicant_email='a@queueu.edu', status='pending_approval')
        api.force_authenticate(user=platform_admin)
        r = api.get('/api/v1/register/applications/?status=pending_approval')
        assert r.status_code == 200
        assert r.data['count'] == 1
        assert r.data['results'][0]['institution_code'] == 'QUEUEU'
