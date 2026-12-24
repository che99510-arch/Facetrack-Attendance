"""
Regression tests for the admin "create" flows exposed by the Academic and
Sessions workspaces.

Three endpoints previously rejected valid admin payloads with a 400:

- POST /api/v1/students/          — "An institution context is required."
- POST /api/v1/institutions/departments/  — "institution: This field is required."
- POST /api/v1/institutions/levels/       — "institution: This field is required."

The institution is derived from the authenticated user, never trusted from
the payload. These tests pin that behaviour so the UI forms keep working.
"""
import pytest
from rest_framework.test import APIClient


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def school_admin(db, institution):
    """Institution-scoped admin — the role the Academic/Sessions workspaces
    are used by. (The shared ``school_admin`` fixture is a platform-level
    super_admin with no institution.)"""
    from apps.users.models import User
    return User.objects.create_user(
        email='schooladmin@test.com', username='schooladmin',
        password='testpass123', role='school_admin', institution=institution,
    )


@pytest.mark.django_db
class TestStudentCreate:
    def test_admin_can_create_student_without_institution_field(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/students/', {
            'student_id': 'NEW-001',
            'first_name': 'New',
            'last_name': 'Student',
        }, format='json')
        assert r.status_code == 201, r.content
        body = r.json()['data']
        assert body['student_id'] == 'NEW-001'
        assert body['full_name'] == 'New Student'

    def test_created_student_is_scoped_to_admins_institution(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/students/', {
            'student_id': 'NEW-002',
            'first_name': 'Scoped',
            'last_name': 'Student',
        }, format='json')
        assert r.status_code == 201
        from apps.students.models import Student
        student = Student.objects.get(student_id='NEW-002')
        assert student.institution_id == school_admin.institution_id


@pytest.mark.django_db
class TestReferenceDataCreate:
    def test_admin_can_create_academic_level_without_institution_field(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/institutions/levels/', {
            'name': '400 Level',
            'order': 4,
        }, format='json')
        assert r.status_code == 201, r.content
        body = r.json()['data']
        assert body['name'] == '400 Level'
        assert str(body['institution']) == str(school_admin.institution_id)

    def test_admin_can_create_department_with_faculty(self, api, school_admin, faculty):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/institutions/departments/', {
            'name': 'Mechanical Engineering',
            'code': 'MEE',
            'faculty': str(faculty.id),
        }, format='json')
        assert r.status_code == 201, r.content
        body = r.json()['data']
        assert body['name'] == 'Mechanical Engineering'
        assert str(body['institution']) == str(school_admin.institution_id)

    def test_department_still_requires_faculty(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/institutions/departments/', {
            'name': 'No Faculty Dept',
        }, format='json')
        assert r.status_code == 400
        details = r.json()['error']['details']
        assert 'faculty' in details


@pytest.mark.django_db
class TestSessionCreate:
    def test_admin_can_create_session_from_form_payload(self, api, school_admin, course_fixture):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/sessions/', {
            'course': str(course_fixture.id),
            'session_date': '2026-12-22',
        }, format='json')
        assert r.status_code == 201, r.content
        from apps.sessions.models import AttendanceSession
        session = AttendanceSession.objects.filter(
            institution=school_admin.institution, course=course_fixture,
        ).order_by('-created_at').first()
        assert session is not None
        assert session.status == 'scheduled'
