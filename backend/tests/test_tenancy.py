"""
Multi-tenancy gate tests (Milestone 1, spec §6):
- Institution A users cannot reach Institution B resources.
- Platform super admins can cross institutions.
- Institution scoping is derived from credentials, not request payloads.
"""
import pytest
from rest_framework.test import APIClient
from apps.users.models import User
from apps.institutions.models import (Institution, InstitutionMembership,
                                      InstitutionSettings, Faculty, Department)
from apps.students.models import Student


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def institution_a(db):
    return Institution.objects.create(name='Institution A', code='INSTA',
                                      status='active')


@pytest.fixture
def institution_b(db):
    return Institution.objects.create(name='Institution B', code='INSTB',
                                      status='active')


@pytest.fixture
def platform_admin(db):
    return User.objects.create_user(email='platform@t.com', username='platform',
                                    password='testpass123', role='super_admin')


def make_school_admin(institution, email='sa@t.com'):
    user = User.objects.create_user(
        email=email, username=email.split('@')[0], password='testpass123',
        role='school_admin', institution=institution)
    InstitutionMembership.objects.create(
        user=user, institution=institution, role='school_admin', is_default=True)
    return user


@pytest.fixture
def school_admin_a(db, institution_a):
    return make_school_admin(institution_a, 'sa-a@t.com')


@pytest.fixture
def school_admin_b(db, institution_b):
    return make_school_admin(institution_b, 'sa-b@t.com')


@pytest.mark.django_db
class TestInstitutionIsolation:
    def test_school_admin_can_load_admin_dashboard(self, api_client, school_admin_a,
                                                   institution_a, institution_b):
        Student.objects.create(
            institution=institution_a, student_id='A-001',
            first_name='Student', last_name='A')
        Student.objects.create(
            institution=institution_b, student_id='B-001',
            first_name='Student', last_name='B')
        api_client.force_authenticate(user=school_admin_a)
        response = api_client.get('/api/v1/admin-monitor/dashboard/')

        assert response.status_code == 200
        assert response.json()['data']['total_students'] == 1

    def test_school_admin_sees_only_own_institution(self, api_client, school_admin_a):
        api_client.force_authenticate(user=school_admin_a)
        response = api_client.get('/api/v1/institutions/')
        body = response.json()
        results = body['data']['results']
        ids = [str(i['id']) for i in results]
        assert response.status_code == 200
        assert ids == [str(school_admin_a.institution_id)]

    def test_school_admin_cannot_read_other_institution(self, api_client,
                                                        school_admin_a, institution_b):
        api_client.force_authenticate(user=school_admin_a)
        response = api_client.get(f'/api/v1/institutions/{institution_b.id}/')
        assert response.status_code in (403, 404)

    def test_school_admin_cannot_reach_other_institutions_reference_data(
            self, api_client, school_admin_a, institution_b):
        # reference data listing is scoped to own institution
        Faculty.objects.create(institution=institution_b, name='B Faculty')
        api_client.force_authenticate(user=school_admin_a)
        response = api_client.get('/api/v1/institutions/faculties/')
        body = response.json()
        assert response.status_code == 200
        assert body['data']['results'] == []

    def test_platform_admin_lists_all_institutions(self, api_client, platform_admin,
                                                   institution_a, institution_b):
        api_client.force_authenticate(user=platform_admin)
        response = api_client.get('/api/v1/institutions/')
        body = response.json()
        assert response.status_code == 200
        ids = [i['id'] for i in body['data']['results']]
        assert str(institution_a.id) in ids
        assert str(institution_b.id) in ids

    def test_platform_admin_reads_any_institution(self, api_client, platform_admin,
                                                   institution_b):
        api_client.force_authenticate(user=platform_admin)
        response = api_client.get(f'/api/v1/institutions/{institution_b.id}/')
        assert response.status_code == 200

    def test_spoofed_institution_id_denied(self, api_client, school_admin_a, institution_b):
        """A client-supplied institution_id must not grant cross-tenant access."""
        api_client.force_authenticate(user=school_admin_a)
        response = api_client.get(f'/api/v1/institutions/{institution_b.id}/',
                                  {'institution': str(institution_b.id)})
        assert response.status_code in (403, 404)


@pytest.mark.django_db
class TestMembershipResolution:
    def test_role_in_resolves_membership_role(self, school_admin_a, institution_a):
        assert school_admin_a.role_in(institution_a) == 'school_admin'

    def test_role_in_other_institution_none(self, school_admin_a, institution_b):
        assert school_admin_a.role_in(institution_b) is None

    def test_settings_created_lazily(self, institution_a):
        settings = InstitutionSettings.objects.get_or_create(institution=institution_a)[0]
        assert settings.frame_sampling_interval_seconds == 2
        assert settings.media_retention_days == 7


@pytest.mark.django_db
class TestOperationalStatusGate:
    """
    Trial institutions must behave like paying tenants (the C3 onboarding
    wizard creates students/cameras during the trial), while unverified
    institutions stay locked. Guards the tenancy fix surfaced by the C5
    bulk-enrollment endpoint tests.
    """

    def _make_admin(self, institution, email):
        user = User.objects.create_user(
            email=email, username=email.split('@')[0], password='testpass123',
            role='school_admin', institution=institution)
        InstitutionMembership.objects.create(
            user=user, institution=institution,
            role='school_admin', is_default=True)
        return user

    def _post_bulk(self, api, user):
        from django.core.files.uploadedfile import SimpleUploadedFile
        csv_file = SimpleUploadedFile(
            's.csv', b'student_id,first_name,last_name\nSTU1,A,B\n',
            content_type='text/csv')
        zip_file = SimpleUploadedFile(
            'p.zip', b'PK\x05\x06' + b'\x00' * 18,
            content_type='application/zip')
        api.force_authenticate(user=user)
        return api.post('/api/v1/embeddings/bulk-enroll/',
                        {'students_csv': csv_file, 'photos_zip': zip_file},
                        format='multipart')

    def test_trial_institution_can_create_resources(self, api):
        inst = Institution.objects.create(
            name='Trial Gate Uni', code='TRIALU', status='trial')
        admin = self._make_admin(inst, 'trial@t.com')
        r = self._post_bulk(api, admin)
        assert r.status_code == 202   # reachable — not blocked by status gate

    def test_pending_verification_institution_is_locked(self, api):
        inst = Institution.objects.create(
            name='Pending Gate Uni', code='PENDU',
            status='pending_verification')
        admin = self._make_admin(inst, 'pend@t.com')
        r = self._post_bulk(api, admin)
        assert r.status_code == 403
        assert 'not operational' in str(r.data)

    def test_suspended_institution_is_locked(self, api):
        inst = Institution.objects.create(
            name='Suspended Gate Uni', code='SUSPU', status='suspended')
        admin = self._make_admin(inst, 'susp@t.com')
        r = self._post_bulk(api, admin)
        assert r.status_code == 403

    def test_platform_admin_can_operate_on_locked_institution(self, api,
                                                               platform_admin):
        inst = Institution.objects.create(
            name='Admin Override Uni', code='OVRU',
            status='pending_verification')
        api.force_authenticate(user=platform_admin)
        r = api.get(f'/api/v1/institutions/{inst.id}/')
        assert r.status_code == 200
