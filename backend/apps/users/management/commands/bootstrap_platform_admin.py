"""Create the first platform super_admin from env vars (one-time bootstrap).

Render's free tier has no Shell, so ``createsuperuser`` cannot be run
interactively after deploy. Instead the operator sets two secret env vars::

    FACETRACK_BOOTSTRAP_ADMIN_EMAIL=user@example.com
    FACETRACK_BOOTSTRAP_ADMIN_PASSWORD=<strong password>
    # optional: FACETRACK_BOOTSTRAP_ADMIN_USERNAME=platform-admin

and this command — wired into the Render ``startCommand`` — creates the
account exactly once:

* no env vars set            → silent no-op (normal steady state);
* a super_admin already exists → no-op, even if the vars are still set
  (so a stale password in the environment can never recreate/hijack);
* otherwise                  → validates email + Django password policy,
  creates ``role=super_admin`` (staff + superuser), writes an audit entry.

After the first login the operator changes the password in the UI and
removes the env vars. The command always exits 0: a bootstrap problem must
be loud in the logs but must never prevent the service from starting.
"""
import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.management.base import BaseCommand
from django.core.validators import validate_email


class Command(BaseCommand):
    help = 'One-time platform super_admin bootstrap from env vars.'

    def handle(self, *args, **options):
        try:
            self._run()
        except _BootstrapError as exc:
            # Loud in deploy logs, exit 0 — never block service start.
            self.stderr.write(self.style.ERROR(f'bootstrap_platform_admin: {exc}'))

    def _run(self):
        from apps.users.models import User

        email = (os.environ.get('FACETRACK_BOOTSTRAP_ADMIN_EMAIL') or '').strip()
        password = os.environ.get('FACETRACK_BOOTSTRAP_ADMIN_PASSWORD') or ''
        username = ((os.environ.get('FACETRACK_BOOTSTRAP_ADMIN_USERNAME') or '')
                    .strip() or 'platform-admin')

        if not email and not password:
            self.stdout.write('bootstrap_platform_admin: not configured; skipping.')
            return
        if not email or not password:
            raise _BootstrapError(
                'both FACETRACK_BOOTSTRAP_ADMIN_EMAIL and '
                'FACETRACK_BOOTSTRAP_ADMIN_PASSWORD must be set.')
        if User.objects.filter(role='super_admin').exists():
            self.stdout.write('bootstrap_platform_admin: a platform super_admin '
                              'already exists; skipping.')
            return
        try:
            validate_email(email)
        except DjangoValidationError:
            raise _BootstrapError('invalid bootstrap admin email.')
        if User.objects.filter(email__iexact=email).exists():
            raise _BootstrapError(
                'a user with that email already exists (and is not a '
                'super_admin); refusing to escalate it.')
        try:
            validate_password(password)
        except DjangoValidationError as exc:
            raise _BootstrapError(
                'password rejected: ' + '; '.join(exc.messages))

        base = username
        n = 1
        while User.objects.filter(username=username).exists():
            n += 1
            username = f'{base}-{n}'
        admin = User.objects.create_superuser(
            email=email, username=username, password=password)

        from apps.audit.services import AuditService
        AuditService.log(
            user=admin, action='PLATFORM_ADMIN_BOOTSTRAPPED',
            resource_type='user', resource_id=str(admin.id),
            extra_data={'email': email, 'source': 'env-bootstrap'})
        self.stdout.write(self.style.SUCCESS(
            f'bootstrap_platform_admin: platform super_admin created ({email}). '
            'Change the password on first login, then remove the env vars.'))


class _BootstrapError(Exception):
    """Bootstrap misconfiguration — reported, never fatal to boot."""
