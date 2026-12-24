"""
Bootstrap the platform: create the first platform super admin and (optionally)
a demo institution with its school admin.

Usage:
    python manage.py bootstrap_platform --email admin@platform.local \
        --username platformadmin --password <pw> [--demo]
"""
from django.core.management.base import BaseCommand
from django.db import transaction
from apps.users.models import User
from apps.institutions.models import Institution, InstitutionMembership


class Command(BaseCommand):
    help = 'Create the platform super admin and optionally a demo institution.'

    def add_arguments(self, parser):
        parser.add_argument('--email', required=True)
        parser.add_argument('--username', required=True)
        parser.add_argument('--password', required=True)
        parser.add_argument('--demo', action='store_true',
                            help='Also create a demo institution + school admin')

    @transaction.atomic
    def handle(self, *args, **options):
        admin, created = User.objects.get_or_create(
            email=options['email'],
            defaults={'username': options['username'], 'role': 'super_admin',
                      'is_staff': True, 'is_verified': True},
        )
        if not created:
            self.stdout.write(self.style.WARNING(
                f'User {admin.email} already exists — left unchanged.'))
        else:
            admin.set_password(options['password'])
            admin.save()
            self.stdout.write(self.style.SUCCESS(f'Platform admin created: {admin.email}'))

        if options['demo']:
            demo, _ = Institution.objects.get_or_create(
                code='DEMO',
                defaults={'name': 'Demo University',
                          'contact_email': 'admin@demo.university'},
            )
            school_admin, created = User.objects.get_or_create(
                email='schooladmin@demo.university',
                defaults={'username': 'demoschooladmin', 'role': 'school_admin',
                          'first_name': 'Demo', 'last_name': 'School Admin',
                          'is_verified': True, 'institution': demo},
            )
            if created:
                school_admin.set_password(options['password'])
                school_admin.save()
            InstitutionMembership.objects.get_or_create(
                user=school_admin, institution=demo,
                defaults={'role': 'school_admin', 'is_default': True})
            self.stdout.write(self.style.SUCCESS(
                f'Demo institution ready: {demo.code} (school admin: '
                f'{school_admin.email} / password as given)'))
