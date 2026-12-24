import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.authentication.models import PasswordResetToken
from apps.audit.models import SystemAuditLog
from apps.users.models import User


@pytest.fixture(autouse=True)
def locmem_email(settings):
    from django.core.cache import cache
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.FRONTEND_URL = 'http://localhost:3000'
    settings.PASSWORD_RESET_COOLDOWN_SECONDS = 0
    mail.outbox.clear()
    cache.clear()          # DRF throttles use the default cache; reset per test
    yield
    mail.outbox.clear()
    cache.clear()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email='reset@test.com', username='resetuser',
        password='OldPassw0rd!', first_name='Reset', last_name='User')


def _token_from_mail():
    assert len(mail.outbox) == 1
    body = mail.outbox[0].body
    # plain-text body contains the reset URL
    marker = '/reset-password/'
    idx = body.index(marker) + len(marker)
    raw = body[idx:].split()[0].strip()
    return raw.strip('.')


@pytest.mark.django_db
class TestPasswordResetRequest:

    def test_known_email_sends_email_and_stores_hash_only(self, api, user):
        r = api.post('/api/v1/auth/password-reset/', {'email': 'reset@test.com'})
        assert r.status_code == 200
        assert len(mail.outbox) == 1
        assert mail.outbox[0].to == ['reset@test.com']
        raw = _token_from_mail()
        tok = PasswordResetToken.objects.get(user=user)
        assert tok.token_hash != raw
        assert len(tok.token_hash) == 64
        assert tok.used_at is None

    def test_unknown_email_same_response_no_email(self, api):
        r = api.post('/api/v1/auth/password-reset/', {'email': 'nobody@test.com'})
        assert r.status_code == 200
        assert len(mail.outbox) == 0

    def test_identical_message_for_known_and_unknown(self, api, user):
        a = api.post('/api/v1/auth/password-reset/', {'email': 'reset@test.com'}).json()
        b = api.post('/api/v1/auth/password-reset/', {'email': 'nobody@test.com'}).json()
        assert a['data']['message'] == b['data']['message']

    def test_cooldown_prevents_mail_bombing(self, api, user, settings):
        settings.PASSWORD_RESET_COOLDOWN_SECONDS = 60
        api.post('/api/v1/auth/password-reset/', {'email': 'reset@test.com'})
        api.post('/api/v1/auth/password-reset/', {'email': 'reset@test.com'})
        assert len(mail.outbox) == 1

    def test_new_request_invalidates_previous_token(self, api, user):
        api.post('/api/v1/auth/password-reset/', {'email': 'reset@test.com'})
        first = _token_from_mail()
        mail.outbox.clear()
        api.post('/api/v1/auth/password-reset/', {'email': 'reset@test.com'})
        second = _token_from_mail()
        assert first != second
        r = api.post('/api/v1/auth/password-reset/confirm/', {
            'token': first, 'new_password': 'N3wPassw0rd!', 'confirm_password': 'N3wPassw0rd!'})
        assert r.status_code == 400
        r = api.post('/api/v1/auth/password-reset/confirm/', {
            'token': second, 'new_password': 'N3wPassw0rd!', 'confirm_password': 'N3wPassw0rd!'})
        assert r.status_code == 200


@pytest.mark.django_db
class TestPasswordResetConfirm:

    def _request(self, api):
        api.post('/api/v1/auth/password-reset/', {'email': 'reset@test.com'})
        return _token_from_mail()

    def test_valid_token_resets_password(self, api, user):
        raw = self._request(api)
        r = api.post('/api/v1/auth/password-reset/confirm/', {
            'token': raw, 'new_password': 'N3wPassw0rd!', 'confirm_password': 'N3wPassw0rd!'})
        assert r.status_code == 200
        user.refresh_from_db()
        assert user.check_password('N3wPassw0rd!')
        tok = PasswordResetToken.objects.get(user=user)
        assert tok.used_at is not None

    def test_token_is_single_use(self, api, user):
        raw = self._request(api)
        payload = {'token': raw, 'new_password': 'N3wPassw0rd!', 'confirm_password': 'N3wPassw0rd!'}
        assert api.post('/api/v1/auth/password-reset/confirm/', payload).status_code == 200
        payload['new_password'] = 'An0therPassw0rd!'
        payload['confirm_password'] = 'An0therPassw0rd!'
        assert api.post('/api/v1/auth/password-reset/confirm/', payload).status_code == 400

    def test_expired_token_rejected(self, api, user, settings):
        from datetime import timedelta
        from django.utils import timezone
        raw = self._request(api)
        PasswordResetToken.objects.filter(user=user).update(
            expires_at=timezone.now() - timedelta(minutes=1))
        r = api.post('/api/v1/auth/password-reset/confirm/', {
            'token': raw, 'new_password': 'N3wPassw0rd!', 'confirm_password': 'N3wPassw0rd!'})
        assert r.status_code == 400

    def test_invalid_token_rejected(self, api):
        r = api.post('/api/v1/auth/password-reset/confirm/', {
            'token': 'not-a-token', 'new_password': 'N3wPassw0rd!', 'confirm_password': 'N3wPassw0rd!'})
        assert r.status_code == 400

    def test_mismatched_passwords_rejected(self, api, user):
        raw = self._request(api)
        r = api.post('/api/v1/auth/password-reset/confirm/', {
            'token': raw, 'new_password': 'N3wPassw0rd!', 'confirm_password': 'different!'})
        assert r.status_code == 400

    def test_weak_password_rejected_by_validators(self, api, user):
        raw = self._request(api)
        r = api.post('/api/v1/auth/password-reset/confirm/', {
            'token': raw, 'new_password': '12345678', 'confirm_password': '12345678'})
        assert r.status_code == 400
        user.refresh_from_db()
        assert user.check_password('OldPassw0rd!')

    def test_new_password_can_login(self, api, user):
        raw = self._request(api)
        api.post('/api/v1/auth/password-reset/confirm/', {
            'token': raw, 'new_password': 'N3wPassw0rd!', 'confirm_password': 'N3wPassw0rd!'})
        r = api.post('/api/v1/auth/login/', {'email': 'reset@test.com', 'password': 'N3wPassw0rd!'})
        assert r.status_code == 200

    def test_reset_events_are_audited(self, api, user):
        raw = self._request(api)
        api.post('/api/v1/auth/password-reset/confirm/', {
            'token': raw, 'new_password': 'N3wPassw0rd!', 'confirm_password': 'N3wPassw0rd!'})
        actions = set(SystemAuditLog.objects.filter(user=user).values_list('action', flat=True))
        assert 'PASSWORD_RESET_REQUESTED' in actions
        assert 'PASSWORD_RESET_COMPLETED' in actions
