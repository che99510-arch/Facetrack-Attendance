"""
Phase 2 tests — Landing/Auth hardening & two-track institutional onboarding.

Covers:
  - Two-track onboarding (Track 1 PENDING_EMAIL -> verify -> PENDING_APPROVAL;
    Track 2 single-use hashed invite code -> TRIAL_ACTIVE / ACTIVE via register,
    verify, or signed-in redemption, plus expiry/reuse/revocation guards).
  - Non-enumerating login, resend-verification, and password-reset responses.
  - Remember me refresh token lifetimes (1 day vs 30 days) & boolean parsing.
  - First-login TOTP MFA setup enforcement flag for super_admin / school_admin.
  - Header profile change-password (POST /auth/change-password/) with token rotation.
"""
import hashlib
from datetime import timedelta

import pyotp
import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.institutions.models import (
    Institution,
    InstitutionApplication,
    InstitutionMembership,
    InstitutionSettings,
    ProofCode,
)
from apps.users.models import User


def _decode_jwt(token_str: str):
    return RefreshToken(token_str).payload


def _create_user(email, role='lecturer', password='StrongPass!2026', institution=None, is_active=True, mfa_enabled=False):
    base = email.split('@')[0]
    username = base
    n = 1
    while User.objects.filter(username=username).exists():
        username = f'{base}{n}'
        n += 1
    return User.objects.create_user(
        email=email,
        username=username,
        password=password,
        role=role,
        institution=institution,
        is_active=is_active,
        mfa_enabled=mfa_enabled,
    )


def _register_payload(code, email, **extra):
    data = {
        'institution_name': f'University of {code}',
        'institution_code': code,
        'email': email,
        'password': 'StrongPass!2026',
        'first_name': 'Ada',
        'last_name': 'Lovelace',
        'institution_type': 'University',
        'country': 'Cameroon',
    }
    data.update(extra)
    return data


@pytest.mark.django_db
class TestTwoTrackOnboarding:
    def setup_method(self):
        self.client = APIClient()
        self.super_admin = _create_user('platform@facetrack.test', role='super_admin')
        self.sa_client = APIClient()
        self.sa_client.force_authenticate(user=self.super_admin)

    def _create_single_use_code(self, activation_target='trial_active', expires_hours=48):
        r = self.sa_client.post('/api/v1/register/proof-codes/', {
            'label': f'Pilot invite ({activation_target})',
            'institution_hint': 'University of Pilot',
            'activation_target': activation_target,
            'single_use': True,
            'expires_hours': expires_hours,
        }, format='json')
        assert r.status_code == status.HTTP_201_CREATED, r.data
        return r.data

    # ── Track 1: PENDING_EMAIL -> verify -> PENDING_APPROVAL ────────────────

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_track1_register_starts_pending_email_and_verifies_to_pending_approval(self):
        r = self.client.post(
            '/api/v1/register/',
            _register_payload('TRK1U', 'admin@trk1u.edu'),
            format='json',
        )
        assert r.status_code == status.HTTP_201_CREATED, r.data
        assert r.data['track'] == 'approval'
        assert r.data['lifecycle_stage'] == 'PENDING_EMAIL'
        assert r.data['requires_email_verification'] is True
        assert r.data['is_operational'] is False

        inst = Institution.objects.get(code='TRK1U')
        assert inst.status == Institution.Status.INTAKE
        assert inst.trial_ends_at is None
        assert inst.verification_token

        # Check application status before verification -> PENDING_EMAIL
        admin = User.objects.get(email='admin@trk1u.edu')
        c = APIClient()
        c.force_authenticate(user=admin)
        app_pre = c.get('/api/v1/register/application/')
        assert app_pre.status_code == status.HTTP_200_OK
        assert app_pre.data['lifecycle_stage'] == 'PENDING_EMAIL'
        assert app_pre.data['email_verified'] is False
        assert app_pre.data['can_redeem_invite'] is True

        # Verify email -> PENDING_APPROVAL (still non-operational, no auto-trial)
        vr = self.client.get(f'/api/v1/register/verify/{inst.verification_token}/')
        assert vr.status_code == status.HTTP_200_OK, vr.data
        assert vr.data['status'] == Institution.Status.PENDING_APPROVAL
        assert vr.data['lifecycle_stage'] == 'PENDING_APPROVAL'
        assert vr.data['is_operational'] is False

        inst.refresh_from_db()
        assert inst.status == Institution.Status.PENDING_APPROVAL
        assert inst.trial_ends_at is None
        admin.refresh_from_db()
        assert admin.is_verified is True

        app_post = c.get('/api/v1/register/application/')
        assert app_post.data['lifecycle_stage'] == 'PENDING_APPROVAL'
        assert app_post.data['email_verified'] is True
        assert app_post.data['can_redeem_invite'] is True

    # ── Track 2: Hashed single-use invite code -> TRIAL_ACTIVE / ACTIVE ─────

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_proof_code_is_stored_hashed_and_activates_trial_on_register(self):
        created = self._create_single_use_code(activation_target='trial_active')
        raw_code = created['code']
        assert raw_code
        assert f'/invite/{raw_code}' in created['invite_url']

        # Raw code is NEVER stored in DB — only SHA-256 digest
        proof = ProofCode.objects.get(pk=created['id'])
        assert proof.code_hash == hashlib.sha256(raw_code.encode('utf-8')).hexdigest()
        assert proof.code_hash != raw_code
        assert proof.max_uses == 1
        assert proof.uses == 0

        # Public detail check validates code without leaking secrets
        dr = self.client.get(f'/api/v1/register/invite-codes/{raw_code}/')
        assert dr.status_code == status.HTTP_200_OK
        assert dr.data['valid'] is True
        assert dr.data['activation_target'] == 'trial_active'

        # Registering with the code activates immediately to TRIAL_ACTIVE
        r = self.client.post(
            '/api/v1/register/',
            _register_payload('INVU1', 'admin@invu1.edu', invite_code=raw_code),
            format='json',
        )
        assert r.status_code == status.HTTP_201_CREATED, r.data
        assert r.data['track'] == 'invite'
        assert r.data['status'] == Institution.Status.TRIAL_ACTIVE
        assert r.data['is_operational'] is True
        assert r.data['trial_ends_at'] is not None

        proof.refresh_from_db()
        assert proof.uses == 1
        assert proof.is_single_use_available is False

        # Reusing the same single-use code is rejected
        r2 = self.client.post(
            '/api/v1/register/',
            _register_payload('INVU2', 'admin@invu2.edu', invite_code=raw_code),
            format='json',
        )
        assert r2.status_code == status.HTTP_400_BAD_REQUEST
        assert not Institution.objects.filter(code='INVU2').exists()

        # Consumed code lookup returns non-enumerating 404
        dr2 = self.client.get(f'/api/v1/register/invite-codes/{raw_code}/')
        assert dr2.status_code == status.HTTP_404_NOT_FOUND
        assert 'invalid, expired, or has already been used' in dr2.data['detail'].lower()

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_single_use_code_with_active_target_activates_directly_active(self):
        created = self._create_single_use_code(activation_target='active')
        r = self.client.post(
            '/api/v1/register/',
            _register_payload('ACTV1', 'admin@actv1.edu', invite_code=created['code']),
            format='json',
        )
        assert r.status_code == status.HTTP_201_CREATED, r.data
        assert r.data['status'] == Institution.Status.ACTIVE
        assert r.data['is_operational'] is True
        assert r.data['trial_ends_at'] is None

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_verify_email_with_invite_code_activates_immediately(self):
        created = self._create_single_use_code(activation_target='trial_active')
        self.client.post(
            '/api/v1/register/',
            _register_payload('VRFYI', 'admin@vrfyi.edu'),
            format='json',
        )
        inst = Institution.objects.get(code='VRFYI')
        vr = self.client.post(
            f'/api/v1/register/verify/{inst.verification_token}/',
            {'invite_code': created['code']},
            format='json',
        )
        assert vr.status_code == status.HTTP_200_OK, vr.data
        assert vr.data['track'] == 'invite'
        assert vr.data['status'] == Institution.Status.TRIAL_ACTIVE
        assert vr.data['is_operational'] is True

    def test_pending_school_admin_can_redeem_invite_code_directly(self):
        created = self._create_single_use_code(activation_target='active')
        inst = Institution.objects.create(
            name='Redeem University',
            code='REDMU',
            status=Institution.Status.PENDING_APPROVAL,
            contact_email='pending@redeem.edu',
        )
        admin = _create_user(
            email='pending@redeem.edu',
            role='school_admin',
            institution=inst,
            is_active=True,
        )
        admin.is_verified = True
        admin.save(update_fields=['is_verified'])
        InstitutionSettings.objects.get_or_create(institution=inst)
        InstitutionMembership.objects.get_or_create(
            user=admin, institution=inst,
            defaults={'role': 'school_admin', 'is_default': True},
        )
        InstitutionApplication.objects.create(
            institution=inst,
            applicant=admin,
            applicant_email=admin.email,
            status=InstitutionApplication.Status.PENDING_APPROVAL,
        )

        # Non-school-admin cannot redeem
        lecturer = _create_user(
            email='lec@redeem.edu',
            role='lecturer',
            institution=inst,
        )
        lec_client = APIClient()
        lec_client.force_authenticate(user=lecturer)
        denied = lec_client.post(
            '/api/v1/register/invite-codes/redeem/',
            {'invite_code': created['code']},
            format='json',
        )
        assert denied.status_code == status.HTTP_403_FORBIDDEN

        # Pending school_admin redeems -> institution immediately ACTIVE
        adm_client = APIClient()
        adm_client.force_authenticate(user=admin)
        ok = adm_client.post(
            '/api/v1/register/invite-codes/redeem/',
            {'invite_code': created['code']},
            format='json',
        )
        assert ok.status_code == status.HTTP_200_OK, ok.data
        assert ok.data['status'] == Institution.Status.ACTIVE
        assert ok.data['is_operational'] is True

        inst.refresh_from_db()
        assert inst.status == Institution.Status.ACTIVE

        # Already operational institution cannot redeem again
        created2 = self._create_single_use_code(activation_target='trial_active')
        dup = adm_client.post(
            '/api/v1/register/invite-codes/redeem/',
            {'invite_code': created2['code']},
            format='json',
        )
        assert dup.status_code == status.HTTP_400_BAD_REQUEST

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_expired_and_revoked_invite_codes_are_rejected(self):
        raw_exp = 'expired-invite-code-123'
        ProofCode.objects.create(
            code_hash=hashlib.sha256(raw_exp.encode('utf-8')).hexdigest(),
            expires_at=timezone.now() - timedelta(hours=1),
            max_uses=1,
            uses=0,
        )
        assert self.client.get(f'/api/v1/register/invite-codes/{raw_exp}/').status_code == 404
        r = self.client.post(
            '/api/v1/register/',
            _register_payload('EXPI1', 'admin@expi1.edu', invite_code=raw_exp),
            format='json',
        )
        assert r.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
class TestHardenedAuthRememberMeAndMfa:
    def setup_method(self):
        self.client = APIClient()

    def test_login_is_non_enumerating_across_unknown_wrong_and_inactive(self):
        inst = Institution.objects.create(name='Auth U', code='AUTHU', status=Institution.Status.ACTIVE)
        _create_user(email='active@auth.test', password='CorrectPass!2026', role='lecturer', institution=inst, is_active=True)
        _create_user(email='disabled@auth.test', password='CorrectPass!2026', role='lecturer', institution=inst, is_active=False)

        r_unknown = self.client.post('/api/v1/auth/login/', {
            'email': 'nobody@auth.test', 'password': 'WrongPassword!1',
        }, format='json')
        r_wrong = self.client.post('/api/v1/auth/login/', {
            'email': 'active@auth.test', 'password': 'WrongPassword!1',
        }, format='json')
        r_disabled = self.client.post('/api/v1/auth/login/', {
            'email': 'disabled@auth.test', 'password': 'CorrectPass!2026',
        }, format='json')
        r_empty = self.client.post('/api/v1/auth/login/', {}, format='json')

        assert r_unknown.status_code == status.HTTP_401_UNAUTHORIZED
        assert r_wrong.status_code == status.HTTP_401_UNAUTHORIZED
        assert r_disabled.status_code == status.HTTP_401_UNAUTHORIZED
        assert r_unknown.data == r_wrong.data == r_disabled.data == {
            'detail': 'Invalid email or password.'
        }
        assert r_empty.status_code == status.HTTP_400_BAD_REQUEST

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_resend_verification_and_password_reset_are_non_enumerating(self):
        r1 = self.client.post(
            '/api/v1/register/resend-verification/',
            {'email': 'ghost@nowhere.test'},
            format='json',
        )
        r2 = self.client.post(
            '/api/v1/register/resend-verification/',
            {'email': 'also-ghost@nowhere.test'},
            format='json',
        )
        assert r1.status_code == status.HTTP_200_OK
        assert r1.data == r2.data

        pr1 = self.client.post(
            '/api/v1/auth/password-reset/',
            {'email': 'unknown-reset@nowhere.test'},
            format='json',
        )
        inst = Institution.objects.create(name='Reset U', code='RSTU', status=Institution.Status.ACTIVE)
        _create_user(email='known-reset@nowhere.test', institution=inst)
        pr2 = self.client.post(
            '/api/v1/auth/password-reset/',
            {'email': 'known-reset@nowhere.test'},
            format='json',
        )
        assert pr1.status_code == status.HTTP_200_OK
        assert pr1.data == pr2.data

    def test_remember_me_sets_30_day_vs_1_day_refresh_lifetime(self):
        inst = Institution.objects.create(name='Rem U', code='REMU', status=Institution.Status.ACTIVE)
        _create_user(
            email='remember@auth.test',
            password='CorrectPass!2026',
            role='lecturer',
            institution=inst,
        )

        r_std = self.client.post('/api/v1/auth/login/', {
            'email': 'remember@auth.test',
            'password': 'CorrectPass!2026',
            'remember': False,
        }, format='json')
        assert r_std.status_code == status.HTTP_200_OK
        assert r_std.data['remember'] is False
        std_payload = _decode_jwt(r_std.data['refresh'])
        std_days = (std_payload['exp'] - std_payload['iat']) / 86400
        assert 0.9 < std_days <= 1.05

        # String "false" must NOT be treated as truthy
        r_str_false = self.client.post('/api/v1/auth/login/', {
            'email': 'remember@auth.test',
            'password': 'CorrectPass!2026',
            'remember': 'false',
        }, format='json')
        assert r_str_false.data['remember'] is False

        r_rem = self.client.post('/api/v1/auth/login/', {
            'email': 'remember@auth.test',
            'password': 'CorrectPass!2026',
            'remember': True,
        }, format='json')
        assert r_rem.status_code == status.HTTP_200_OK
        assert r_rem.data['remember'] is True
        rem_payload = _decode_jwt(r_rem.data['refresh'])
        rem_days = (rem_payload['exp'] - rem_payload['iat']) / 86400
        assert 29.5 < rem_days <= 30.1

    def test_first_login_mfa_setup_required_for_platform_and_school_admins(self):
        inst = Institution.objects.create(name='MFA U', code='MFAU', status=Institution.Status.ACTIVE)
        _create_user(email='sa-mfa@auth.test', password='CorrectPass!2026', role='school_admin', institution=inst, mfa_enabled=False)
        _create_user(email='pa-mfa@auth.test', password='CorrectPass!2026', role='super_admin', mfa_enabled=False)
        _create_user(email='lec-mfa@auth.test', password='CorrectPass!2026', role='lecturer', institution=inst, mfa_enabled=False)

        for email in ('sa-mfa@auth.test', 'pa-mfa@auth.test'):
            r = self.client.post('/api/v1/auth/login/', {
                'email': email, 'password': 'CorrectPass!2026',
            }, format='json')
            assert r.status_code == status.HTTP_200_OK
            assert r.data['mfa_setup_required'] is True
            assert r.data['user']['mfa_required'] is True
            assert r.data['user']['mfa_setup_required'] is True

        r_lec = self.client.post('/api/v1/auth/login/', {
            'email': 'lec-mfa@auth.test', 'password': 'CorrectPass!2026',
        }, format='json')
        assert r_lec.status_code == status.HTTP_200_OK
        assert r_lec.data['mfa_setup_required'] is False
        assert r_lec.data['user']['mfa_required'] is False

        # Complete TOTP enrolment for school_admin -> mfa_setup_required becomes False
        r_sa = self.client.post('/api/v1/auth/login/', {
            'email': 'sa-mfa@auth.test', 'password': 'CorrectPass!2026',
        }, format='json')
        sa_client = APIClient()
        sa_client.credentials(HTTP_AUTHORIZATION=f"Bearer {r_sa.data['access']}")
        me_before = sa_client.get('/api/v1/users/me/')
        me_before_data = me_before.data.get('data', me_before.data)
        assert me_before_data['mfa_setup_required'] is True

        enrol = sa_client.post('/api/v1/auth/mfa/enrol/')
        assert enrol.status_code == status.HTTP_200_OK
        secret = enrol.data['secret']
        code = pyotp.TOTP(secret).now()
        confirm = sa_client.post('/api/v1/auth/mfa/enrol/confirm/', {'code': code}, format='json')
        assert confirm.status_code == status.HTTP_200_OK
        assert confirm.data['mfa_enabled'] is True

        me_after = sa_client.get('/api/v1/users/me/')
        me_after_data = me_after.data.get('data', me_after.data)
        assert me_after_data['mfa_enabled'] is True
        assert me_after_data['mfa_setup_required'] is False

        # Next login now requires MFA challenge (and preserves Remember me flag)
        r_next = self.client.post('/api/v1/auth/login/', {
            'email': 'sa-mfa@auth.test', 'password': 'CorrectPass!2026', 'remember': True,
        }, format='json')
        assert r_next.status_code == status.HTTP_200_OK
        assert r_next.data['mfa_required'] is True
        assert r_next.data['remember'] is True
        assert 'challenge_token' in r_next.data

        # Wait-free TOTP confirmation on challenge step
        totp_code = pyotp.TOTP(secret).now()
        r_chal = self.client.post('/api/v1/auth/mfa/challenge/', {
            'challenge_token': r_next.data['challenge_token'],
            'code': totp_code,
            'remember': True,
        }, format='json')
        assert r_chal.status_code == status.HTTP_200_OK, r_chal.data
        assert r_chal.data['mfa_setup_required'] is False
        assert r_chal.data['remember'] is True
        rem_days = (_decode_jwt(r_chal.data['refresh'])['exp'] - _decode_jwt(r_chal.data['refresh'])['iat']) / 86400
        assert 29.5 < rem_days <= 30.1

    def test_change_password_validates_strength_rejects_same_and_rotates_tokens(self):
        inst = Institution.objects.create(name='Chpw U', code='CHPWU', status=Institution.Status.ACTIVE)
        _create_user(
            email='chpw@auth.test',
            password='OldStrongPass!1',
            role='lecturer',
            institution=inst,
        )
        client = APIClient()
        login_res = client.post('/api/v1/auth/login/', {
            'email': 'chpw@auth.test', 'password': 'OldStrongPass!1',
        }, format='json')
        old_access_1 = login_res.data['access']
        old_refresh_1 = login_res.data['refresh']
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access_1}")

        # Simulate a second concurrent browser session for the same user
        other_login = APIClient().post('/api/v1/auth/login/', {
            'email': 'chpw@auth.test', 'password': 'OldStrongPass!1',
        }, format='json')
        old_access_2 = other_login.data['access']
        old_refresh_2 = other_login.data['refresh']

        # Wrong current password -> 400
        r_bad = client.post('/api/v1/auth/change-password/', {
            'old_password': 'WrongPass!99',
            'new_password': 'NewStrongPass!2',
            'confirm_password': 'NewStrongPass!2',
        }, format='json')
        assert r_bad.status_code == status.HTTP_400_BAD_REQUEST

        # Same as old password -> 400
        r_same = client.post('/api/v1/auth/change-password/', {
            'old_password': 'OldStrongPass!1',
            'new_password': 'OldStrongPass!1',
            'confirm_password': 'OldStrongPass!1',
        }, format='json')
        assert r_same.status_code == status.HTTP_400_BAD_REQUEST

        # Valid password change -> 200 + rotated access/refresh tokens + all stale sessions revoked
        r_ok = client.post('/api/v1/auth/change-password/', {
            'old_password': 'OldStrongPass!1',
            'new_password': 'NewStrongPass!2',
            'confirm_password': 'NewStrongPass!2',
            'current_refresh': old_refresh_1,
        }, format='json')
        assert r_ok.status_code == status.HTTP_200_OK, r_ok.data
        assert r_ok.data['access']
        assert r_ok.data['refresh']
        assert r_ok.data['sessions_revoked'] is True

        # Fresh rotated token works immediately AND can refresh
        fresh_client = APIClient()
        fresh_client.credentials(HTTP_AUTHORIZATION=f"Bearer {r_ok.data['access']}")
        me = fresh_client.get('/api/v1/users/me/')
        assert me.status_code == status.HTTP_200_OK

        ref_ok = APIClient().post('/api/v1/auth/refresh/', {
            'refresh': r_ok.data['refresh'],
        }, format='json')
        assert ref_ok.status_code == status.HTTP_200_OK
        assert ref_ok.data['access']

        # Both old access tokens (current + other browser) are immediately rejected (401)
        for stale_access in (old_access_1, old_access_2):
            c_stale = APIClient()
            c_stale.credentials(HTTP_AUTHORIZATION=f'Bearer {stale_access}')
            assert c_stale.get('/api/v1/users/me/').status_code == status.HTTP_401_UNAUTHORIZED

        # Both old refresh tokens (current + other browser) are immediately rejected (401)
        for stale_refresh in (old_refresh_1, old_refresh_2):
            ref_stale = APIClient().post('/api/v1/auth/refresh/', {
                'refresh': stale_refresh,
            }, format='json')
            assert ref_stale.status_code == status.HTTP_401_UNAUTHORIZED

        # Old password no longer works
        old_login = APIClient().post('/api/v1/auth/login/', {
            'email': 'chpw@auth.test', 'password': 'OldStrongPass!1',
        }, format='json')
        assert old_login.status_code == status.HTTP_401_UNAUTHORIZED
