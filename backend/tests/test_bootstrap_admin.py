"""Tests for bootstrap_platform_admin (free-tier super_admin bootstrap)."""
import pytest
from django.core.management import call_command
from io import StringIO


def _call():
    out, err = StringIO(), StringIO()
    call_command('bootstrap_platform_admin', stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


@pytest.mark.django_db
class TestBootstrapPlatformAdmin:
    def test_no_env_is_silent_noop(self, monkeypatch):
        monkeypatch.delenv('FACETRACK_BOOTSTRAP_ADMIN_EMAIL', raising=False)
        monkeypatch.delenv('FACETRACK_BOOTSTRAP_ADMIN_PASSWORD', raising=False)
        out, _ = _call()
        assert 'not configured' in out
        from apps.users.models import User
        assert not User.objects.filter(role='super_admin').exists()

    def test_creates_super_admin(self, monkeypatch):
        monkeypatch.setenv('FACETRACK_BOOTSTRAP_ADMIN_EMAIL', 'boss@facetrack.app')
        monkeypatch.setenv('FACETRACK_BOOTSTRAP_ADMIN_PASSWORD', 'Sup3r!StrongPassword')
        out, err = _call()
        assert err == ''
        assert 'created' in out
        from apps.users.models import User
        admin = User.objects.get(email='boss@facetrack.app')
        assert admin.role == 'super_admin'
        assert admin.is_superuser and admin.is_staff
        assert admin.check_password('Sup3r!StrongPassword')

    def test_second_run_is_noop(self, monkeypatch):
        from apps.users.models import User
        User.objects.create_superuser(
            email='first@facetrack.app', username='first',
            password='Sup3r!StrongPassword')
        monkeypatch.setenv('FACETRACK_BOOTSTRAP_ADMIN_EMAIL', 'second@facetrack.app')
        monkeypatch.setenv('FACETRACK_BOOTSTRAP_ADMIN_PASSWORD', 'Sup3r!StrongPassword')
        out, _ = _call()
        assert 'already exists' in out
        assert User.objects.filter(role='super_admin').count() == 1

    def test_partial_env_is_rejected_without_crash(self, monkeypatch):
        monkeypatch.setenv('FACETRACK_BOOTSTRAP_ADMIN_EMAIL', 'x@facetrack.app')
        monkeypatch.delenv('FACETRACK_BOOTSTRAP_ADMIN_PASSWORD', raising=False)
        _, err = _call()  # exits 0 (no exception) so boot never breaks
        assert 'both' in err
        from apps.users.models import User
        assert not User.objects.exists()

    def test_weak_password_rejected(self, monkeypatch):
        monkeypatch.setenv('FACETRACK_BOOTSTRAP_ADMIN_EMAIL', 'x@facetrack.app')
        monkeypatch.setenv('FACETRACK_BOOTSTRAP_ADMIN_PASSWORD', 'password')
        _, err = _call()
        assert 'rejected' in err
        from apps.users.models import User
        assert not User.objects.exists()

    def test_refuses_to_escalate_existing_user(self, monkeypatch):
        from apps.users.models import User
        User.objects.create_user(email='lect@facetrack.app', username='lect',
                                 password='Sup3r!StrongPassword', role='lecturer')
        monkeypatch.setenv('FACETRACK_BOOTSTRAP_ADMIN_EMAIL', 'lect@facetrack.app')
        monkeypatch.setenv('FACETRACK_BOOTSTRAP_ADMIN_PASSWORD', 'Sup3r!StrongPassword')
        _, err = _call()
        assert 'refusing to escalate' in err
        assert User.objects.get(email='lect@facetrack.app').role == 'lecturer'
