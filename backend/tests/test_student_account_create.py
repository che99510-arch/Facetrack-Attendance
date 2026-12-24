"""Student login provisioning (POST /api/v1/students/<pk>/create-account/)."""
import pytest
from rest_framework.test import APIClient
from django.contrib.auth import get_user_model

from apps.students.models import Student

User = get_user_model()
pytestmark = pytest.mark.django_db

CREATE_URL = '/api/v1/students/{pk}/create-account/'


@pytest.fixture
def school_admin(institution):
    return User.objects.create_user(
        email='schooladmin@test.com', username='schooladmin',
        role='school_admin', institution=institution)


@pytest.fixture
def admin_client(school_admin):
    client = APIClient()
    client.force_authenticate(school_admin)
    return client


def _student(institution, **kwargs):
    defaults = dict(
        institution=institution, student_id='STU-9001',
        first_name='Ada', last_name='Lovelace', email='ada@test.com')
    defaults.update(kwargs)
    return Student.objects.create(**defaults)


def test_create_account_returns_temp_password(admin_client, institution):
    student = _student(institution)
    res = admin_client.post(CREATE_URL.format(pk=student.id), {}, format='json')
    assert res.status_code == 201, res.data
    data = res.json()['data']
    assert data['created'] is True
    assert data['email'] == 'ada@test.com'
    assert data['temporary_password']

    student.refresh_from_db()
    assert student.user_id is not None
    assert student.user.role == 'student'
    assert student.user.institution_id == institution.id
    assert student.user.check_password(data['temporary_password'])
    assert student.user.is_verified is True


def test_create_account_requires_email(admin_client, institution):
    student = _student(institution, email='')
    res = admin_client.post(CREATE_URL.format(pk=student.id), {}, format='json')
    assert res.status_code == 400
    assert 'email' in res.data['detail'].lower()
    student.refresh_from_db()
    assert student.user_id is None


def test_create_account_rerun_resets_password(admin_client, institution):
    student = _student(institution)
    first = admin_client.post(CREATE_URL.format(pk=student.id), {}, format='json')
    assert first.status_code == 201
    old_password = first.json()['data']['temporary_password']

    second = admin_client.post(CREATE_URL.format(pk=student.id), {}, format='json')
    assert second.status_code == 200
    assert second.json()['data']['created'] is False
    new_password = second.json()['data']['temporary_password']
    assert new_password and new_password != old_password

    student.refresh_from_db()
    assert student.user.check_password(new_password)
    assert not student.user.check_password(old_password)


def test_create_account_custom_password_not_echoed(admin_client, institution):
    student = _student(institution, email='grace@test.com', student_id='STU-9002')
    res = admin_client.post(
        CREATE_URL.format(pk=student.id), {'password': 'longenoughpw'}, format='json')
    assert res.status_code == 201
    assert res.json()['data']['temporary_password'] is None
    student.refresh_from_db()
    assert student.user.check_password('longenoughpw')


def test_create_account_rejects_short_password(admin_client, institution):
    student = _student(institution, student_id='STU-9003')
    res = admin_client.post(
        CREATE_URL.format(pk=student.id), {'password': 'short'}, format='json')
    assert res.status_code == 400


def test_create_account_rejects_existing_email(admin_client, institution):
    User.objects.create_user(
        email='taken@test.com', username='taken', role='student', institution=institution)
    student = _student(institution, student_id='STU-9004', email='taken@test.com')
    res = admin_client.post(CREATE_URL.format(pk=student.id), {}, format='json')
    assert res.status_code == 400
    assert 'already exists' in res.data['detail'].lower()


def test_create_account_handles_username_collision(admin_client, institution):
    User.objects.create_user(
        email='other@test.com', username='ada', role='student', institution=institution)
    student = _student(institution, student_id='STU-9005', email='ada@test.com')
    res = admin_client.post(CREATE_URL.format(pk=student.id), {}, format='json')
    assert res.status_code == 201, res.data
    student.refresh_from_db()
    assert student.user.username != 'ada'
    assert student.user.username.startswith('ada')


def test_create_account_forbidden_for_lecturer(lecturer_fixture, institution):
    student = _student(institution, student_id='STU-9006')
    client = APIClient()
    client.force_authenticate(lecturer_fixture)
    res = client.post(CREATE_URL.format(pk=student.id), {}, format='json')
    assert res.status_code == 403
    student.refresh_from_db()
    assert student.user_id is None


def test_create_account_unknown_student_404(admin_client):
    res = admin_client.post(
        CREATE_URL.format(pk='00000000-0000-0000-0000-000000000000'), {}, format='json')
    assert res.status_code == 404
