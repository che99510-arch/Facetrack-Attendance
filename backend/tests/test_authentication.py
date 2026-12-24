"""
Authentication API tests
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from apps.users.models import User


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def admin_user(db):
    return User.objects.create_user(
        email='admin@test.com',
        username='admin',
        password='testpass123',
        role='super_admin'
    )


@pytest.fixture
def lecturer_user(db):
    return User.objects.create_user(
        email='lecturer@test.com',
        username='lecturer',
        password='testpass123',
        role='lecturer'
    )


@pytest.mark.django_db
class TestLogin:
    def test_login_success(self, api_client, admin_user):
        response = api_client.post('/api/v1/auth/login/', {
            'email': 'admin@test.com',
            'password': 'testpass123'
        })
        assert response.status_code == 200
        body = response.json()
        assert 'access' in body['data']
        assert 'refresh' in body['data']
        assert body['data']['user']['role'] == 'super_admin'

    def test_login_wrong_password(self, api_client, admin_user):
        response = api_client.post('/api/v1/auth/login/', {
            'email': 'admin@test.com',
            'password': 'wrongpassword'
        })
        assert response.status_code == 401

    def test_login_nonexistent_user(self, api_client):
        response = api_client.post('/api/v1/auth/login/', {
            'email': 'nobody@test.com',
            'password': 'testpass123'
        })
        assert response.status_code == 401


@pytest.mark.django_db
class TestRBAC:
    def test_admin_can_access_users(self, api_client, admin_user):
        api_client.force_authenticate(user=admin_user)
        response = api_client.get('/api/v1/users/')
        assert response.status_code == 200

    def test_lecturer_cannot_access_users(self, api_client, lecturer_user):
        api_client.force_authenticate(user=lecturer_user)
        response = api_client.get('/api/v1/users/')
        assert response.status_code == 403

    def test_unauthenticated_cannot_access_api(self, api_client):
        response = api_client.get('/api/v1/users/')
        assert response.status_code == 401
