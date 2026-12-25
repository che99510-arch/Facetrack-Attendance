"""
Stage 7 — regression and security testing.

Cross-cutting sweeps that exercise *every* API v1 route rather than individual
features:

  1. Anonymous access matrix — every route must reject unauthenticated
     requests with 401, except the explicitly public allow-list (registration
     intake, public policy documents, login/refresh/password-reset, health)
     and the two camera edge-agent endpoints which authenticate with the
     ``X-Camera-Key`` header instead of a JWT (403 without a key).
  2. Cross-institution (tenant) isolation sweep — an admin of another
     institution must not be able to read or mutate resources owned by the
     first institution (404 / empty list), including across list filters.
  3. Client-supplied institution IDs must never widen access.
  4. Secret exposure — API keys, webhook secrets and encrypted credentials
     never appear in serialized responses.
  5. Authentication-token hygiene — malformed/forged JWTs, MFA challenge
     tokens used as access tokens, and inactive accounts are rejected.
  6. Step-up (recent authentication) enforcement on credential rotation.
  7. Rate limiting on the login scope.
  8. Error envelope shape — errors are ``{status: error, error: {...}}`` and
     never leak internals.
  9. Input validation / privilege escalation guards.
 10. Role matrix across the main endpoint groups.

The route list is built from the live URL resolver so new endpoints are
automatically covered by the anonymous-access sweep.
"""
import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.attendance.models import AttendanceRecord
from apps.cameras.models import CameraSource
from apps.courses.models import Course, CourseRegistration
from apps.integration.models import SMSConnection, SynchronizationLog
from apps.institutions.models import (Department, Faculty, Institution,
                                      InstitutionMembership)
from apps.sessions.models import AttendanceSession
from apps.students.models import Student
from apps.users.models import User


# ── shared fixtures ─────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def inst(db):
    return Institution.objects.create(name='Stage7 Uni', code='S7U', status='active')


@pytest.fixture
def other_inst(db):
    return Institution.objects.create(name='Stage7 Other', code='S7O', status='active')


@pytest.fixture
def faculty(db, inst):
    return Faculty.objects.create(institution=inst, name='Science')


@pytest.fixture
def department(db, inst, faculty):
    return Department.objects.create(institution=inst, faculty=faculty, name='CS')


@pytest.fixture
def other_department(db, inst, faculty):
    return Department.objects.create(institution=inst, faculty=faculty, name='Math')


def _user(role, institution, email, **extra):
    return User.objects.create_user(
        email=email, username=email.replace('@', '_at_').replace('.', '_'), password='testpass123',
        role=role, institution=institution, **extra)


def _member(user, institution, role=None, department=None):
    return InstitutionMembership.objects.create(
        user=user, institution=institution, role=role or user.role,
        department=department, is_default=True)


@pytest.fixture
def platform_admin(db):
    return User.objects.create_user(
        email='platform@s7.test', username='s7platform',
        password='testpass123', role='super_admin')


@pytest.fixture
def school_admin(db, inst):
    u = _user('school_admin', inst, 'sa@s7u.edu')
    _member(u, inst)
    return u


@pytest.fixture
def other_school_admin(db, other_inst):
    u = _user('school_admin', other_inst, 'sa@s7o.edu')
    _member(u, other_inst)
    return u


@pytest.fixture
def dept_admin(db, inst, department):
    u = _user('department_admin', inst, 'da@s7u.edu')
    _member(u, inst, department=department)
    return u


@pytest.fixture
def lecturer(db, inst):
    return _user('lecturer', inst, 'lec@s7u.edu')


@pytest.fixture
def other_lecturer(db, inst):
    return _user('lecturer', inst, 'lec2@s7u.edu')


@pytest.fixture
def officer(db, inst):
    u = _user('attendance_officer', inst, 'officer@s7u.edu')
    _member(u, inst)
    return u


@pytest.fixture
def tech_operator(db, inst):
    u = _user('technical_operator', inst, 'tech@s7u.edu')
    _member(u, inst)
    return u


@pytest.fixture
def student_user(db, inst):
    return _user('student', inst, 'stu@s7u.edu')


@pytest.fixture
def other_student_user(db, other_inst):
    return _user('student', other_inst, 'stu@s7o.edu')


@pytest.fixture
def cs_course(db, inst, department):
    return Course.objects.create(institution=inst, course_code='S7-101',
                                 course_title='Stage 7 Course',
                                 department=department)


@pytest.fixture
def other_course(db, other_inst):
    return Course.objects.create(institution=other_inst, course_code='S7-901',
                                 course_title='Other Course')


@pytest.fixture
def cs_student(db, inst, department):
    return Student.objects.create(
        institution=inst, student_id='S7-001', first_name='Ada',
        last_name='Lovelace', department=department)


@pytest.fixture
def other_student(db, other_inst):
    return Student.objects.create(
        institution=other_inst, student_id='S7-901', first_name='Alan',
        last_name='Turing')


@pytest.fixture
def linked_student(db, inst, department, student_user):
    return Student.objects.create(
        institution=inst, student_id='S7-002', first_name='Grace',
        last_name='Hopper', department=department, user=student_user)


def _session(course, lecturer, status='active'):
    now = timezone.now()
    return AttendanceSession.objects.create(
        institution=course.institution, course=course, lecturer=lecturer,
        session_date=now.date(), start_time=now, status=status,
        trigger_type='manual', total_registered=1)


@pytest.fixture
def cs_session(db, cs_course, lecturer):
    return _session(cs_course, lecturer)


@pytest.fixture
def other_session(db, other_course, other_lecturer):
    return _session(other_course, other_lecturer)


@pytest.fixture
def other_inst_session(db, other_course):
    """Session in the OTHER institution, owned by another lecturer."""
    from apps.users.models import User as U
    lec = U.objects.create_user(
        email='lec@s7o.edu', username='lec_s7o', password='testpass123',
        role='lecturer', institution=other_course.institution)
    return _session(other_course, lec)


@pytest.fixture
def cs_record(db, cs_session, cs_student, cs_course):
    return AttendanceRecord.objects.create(
        session=cs_session, student=cs_student, course=cs_course,
        status='approved', recognition_method='face')


@pytest.fixture
def other_inst_record(db, other_inst_session, other_student, other_course):
    return AttendanceRecord.objects.create(
        session=other_inst_session, student=other_student,
        course=other_course, status='approved', recognition_method='face')


@pytest.fixture
def cs_camera(db, inst):
    return CameraSource.objects.create(
        institution=inst, name='S7 Camera', source_type='webcam',
        connection_string='0')


@pytest.fixture
def other_camera(db, other_inst):
    return CameraSource.objects.create(
        institution=other_inst, name='Other S7 Camera', source_type='webcam',
        connection_string='1')


@pytest.fixture
def cs_connection(db, inst):
    return SMSConnection.objects.create(
        institution=inst, name='S7 SMS', adapter_type='simulated',
        is_active=True)


@pytest.fixture
def other_connection(db, other_inst):
    return SMSConnection.objects.create(
        institution=other_inst, name='Other S7 SMS', adapter_type='simulated',
        is_active=True)


# ── route discovery ─────────────────────────────────────────────────────────

#: Routes that intentionally accept anonymous requests (public documents,
#: registration intake, authentication primitives, health probe).
PUBLIC_ROUTES = {
    'api/v1/register/',
    'api/v1/register/verify/<str:token>/',
    'api/v1/register/resend-verification/',
    'api/v1/register/invite-codes/<str:code>/',
    'api/v1/register/proof/',
    'api/v1/register/invitations/<str:token>/',
    'api/v1/register/invitations/<str:token>/accept/',
    'api/v1/auth/login/',
    'api/v1/auth/refresh/',
    'api/v1/auth/password-reset/',
    'api/v1/auth/password-reset/confirm/',
    'api/v1/auth/mfa/challenge/',
    'api/v1/public/consent-policy/',
    'api/v1/public/dpa/',
    'api/v1/health/',
}

#: Camera edge-agent endpoints: no JWT, authenticated by X-Camera-Key header
#: (a missing/invalid key must yield a clean 403, never a 401 or 200).
CAMERA_KEY_ROUTES = {
    'api/v1/cameras/submit-frame/': 'post',
    'api/v1/cameras/<uuid:pk>/heartbeat/': 'post',
}

#: HMAC-signed inbound SMS webhook: no JWT — authenticated by the
#: X-FaceTrack-Signature header instead (unknown connection UUIDs 404 without
#: revealing anything; known connections without a valid signature 401).
SIGNATURE_ROUTES = {
    'api/v1/integration/connections/<uuid:pk>/inbound-webhook/': 'post',
}


def _fill(path):
    """Replace URL converters with concrete sample values."""
    path = path.replace('<uuid:pk>', str(uuid.uuid4()))
    path = path.replace('<uuid:student_id>', str(uuid.uuid4()))
    path = path.replace('<uuid:session_pk>', str(uuid.uuid4()))
    path = path.replace('<uuid:course_id>', str(uuid.uuid4()))
    path = path.replace('<uuid:dept_id>', str(uuid.uuid4()))
    path = path.replace('<uuid:job_id>', str(uuid.uuid4()))
    path = path.replace('<uuid:session_id>', str(uuid.uuid4()))
    path = path.replace('<uuid:file_id>', str(uuid.uuid4()))
    path = path.replace('<str:token>', 'not-a-real-token')
    path = path.replace('<str:code>', 'not-a-real-code')
    path = path.replace('<str:receipt_number>', 'RCPT-NOPE')
    return '/' + path


def _api_v1_routes():
    """All API v1 URL patterns from the live resolver, with methods."""
    from django.urls import get_resolver
    resolver = get_resolver()
    out = []

    def walk(res, prefix=''):
        for p in res.url_patterns:
            if hasattr(p, 'url_patterns'):
                walk(p, prefix + str(p.pattern))
            else:
                out.append((prefix + str(p.pattern), p))

    walk(resolver)
    routes = []
    for path, p in out:
        if not path.startswith('api/v1/'):
            continue
        cb = p.callback
        view_cls = getattr(cb, 'view_class', None)
        actions = getattr(cb, 'actions', None)
        if actions:
            methods = sorted({m.upper() for m in actions})
        elif view_cls is not None:
            methods = [m for m in ('get', 'post', 'put', 'patch', 'delete')
                       if hasattr(view_cls, m)]
        else:
            methods = ['get']
        routes.append((path, view_cls, methods))
    return routes


# ── 1. anonymous access matrix ──────────────────────────────────────────────

@pytest.mark.django_db
class TestAnonymousAccessMatrix:
    def test_every_non_public_route_rejects_anonymous(self, api):
        """Every route outside the public allow-list must answer 401."""
        failures = []
        routes = _api_v1_routes()
        assert len(routes) >= 130, 'route discovery returned too few routes'

        for path, _view_cls, methods in routes:
            if path in PUBLIC_ROUTES:
                continue
            if path in CAMERA_KEY_ROUTES:
                continue
            if path in SIGNATURE_ROUTES:
                continue
            for method in methods:
                if method in ('get', 'head', 'options'):
                    r = api.get(_fill(path))
                else:
                    r = api.generic(method.upper(), _fill(path), {}, format='json')
                if r.status_code != 401:
                    failures.append((path, method.upper(), r.status_code))
        assert not failures, (
            'Non-public routes answered anonymously without 401: '
            + repr(failures[:20]))

    def test_public_routes_are_reachable_anonymously(self, api):
        """Allow-listed routes do not answer 401 for an anonymous caller."""
        probes = [
            ('get', '/api/v1/health/'),
            ('get', '/api/v1/public/consent-policy/'),
            ('get', '/api/v1/public/dpa/'),
            ('post', '/api/v1/register/'),
            ('post', '/api/v1/auth/login/'),
            ('post', '/api/v1/auth/refresh/'),
            ('post', '/api/v1/auth/password-reset/'),
            ('post', '/api/v1/auth/mfa/challenge/'),
        ]
        for method, url in probes:
            if method == 'get':
                r = api.get(url)
            else:
                r = api.post(url, {}, format='json')
            assert r.status_code != 401, f'{method.upper()} {url} -> 401'
            assert r.status_code != 500, f'{method.upper()} {url} -> 500'

    def test_sms_webhook_route_requires_hmac_signature_not_jwt(self, api):
        """Inbound SMS webhook reveals nothing to anonymous callers."""
        for path, method in SIGNATURE_ROUTES.items():
            url = _fill(path)
            assert method == 'post'
            r = api.post(url, {'event': 'student.upserted', 'data': {}},
                         format='json')
            # Unknown connection UUID -> 404 (never 200/500, and no JWT 401
            # because HMAC — not JWT — is this route's credential).
            assert r.status_code == 404, f'{path} -> {r.status_code}'

    def test_camera_edge_routes_require_camera_key_not_jwt(self, api):
        """Edge-agent routes reject anonymous calls with 403 (not 401)."""
        for path, method in CAMERA_KEY_ROUTES.items():
            url = _fill(path)
            if method == 'post':
                # submit-frame validates its body before the key check, so
                # supply the required fields to reach the 403 key rejection.
                r = api.post(url, {'camera_id': str(uuid.uuid4()),
                                   'frame': 'x'}, format='json')
            else:
                r = api.get(url)
            assert r.status_code == 403, f'{path} -> {r.status_code}'
            body = r.json()
            # Edge-agent routes return a plain DRF error body (no envelope)
            # because they are consumed by the camera agent, not the browser.
            if 'status' in body:
                assert body['status'] == 'error'
            else:
                assert 'detail' in body

    def test_camera_edge_route_rejects_garbage_key(self, api, cs_camera):
        r = api.post(
            f'/api/v1/cameras/{cs_camera.id}/heartbeat/',
            {}, format='json', HTTP_X_CAMERA_KEY='ftcam_not-a-real-key')
        assert r.status_code == 403

    def test_camera_edge_route_accepts_valid_key(self, api, cs_camera):
        token = cs_camera.issue_api_key()
        r = api.post(
            f'/api/v1/cameras/{cs_camera.id}/heartbeat/',
            {}, format='json', HTTP_X_CAMERA_KEY=token)
        assert r.status_code == 200
        assert r.json()['data']['status'] == 'online'

    def test_anonymous_error_envelope_shape(self, api):
        r = api.get('/api/v1/students/')
        assert r.status_code == 401
        body = r.json()
        assert body['status'] == 'error'
        assert 'error' in body and 'code' in body['error']
        assert 'timestamp' in body


# ── 2. cross-institution isolation sweep ────────────────────────────────────

@pytest.mark.django_db
class TestCrossInstitutionIsolation:
    """An admin of another institution must never reach the first tenant's
    resources — list endpoints return an empty page, detail endpoints 404."""

    def _get(self, api, user, url):
        api.force_authenticate(user=user)
        return api.get(url)

    def test_other_admin_sees_empty_lists(self, api, other_school_admin, inst,
                                          cs_course, cs_student, cs_session,
                                          cs_record, cs_camera, cs_connection):
        endpoints = [
            '/api/v1/students/',
            '/api/v1/courses/',
            '/api/v1/sessions/',
            '/api/v1/cameras/',
            '/api/v1/attendance/records/',
            '/api/v1/integration/connections/',
            '/api/v1/users/',
        ]
        for url in endpoints:
            r = self._get(api, other_school_admin, url)
            assert r.status_code == 200, f'{url} -> {r.status_code}'
            body = r.json()['data']
            results = body['results'] if isinstance(body, dict) else body
            # Nothing from the first institution may be visible.
            ids = {str(item.get('id')) for item in results if isinstance(item, dict)}
            for leaked in (cs_course.id, cs_student.id, cs_session.id,
                           cs_record.id, cs_camera.id, cs_connection.id):
                assert str(leaked) not in ids, f'{url} leaked {leaked}'

    def test_other_admin_gets_404_on_detail_endpoints(self, api, other_school_admin,
                                                      cs_course, cs_student,
                                                      cs_session, cs_record,
                                                      cs_camera, cs_connection):
        urls = [
            f'/api/v1/students/{cs_student.id}/',
            f'/api/v1/courses/{cs_course.id}/',
            f'/api/v1/sessions/{cs_session.id}/',
            f'/api/v1/cameras/{cs_camera.id}/',
            f'/api/v1/integration/connections/{cs_connection.id}/',
            f'/api/v1/integration/connections/{cs_connection.id}/diagnostics/',
            f'/api/v1/integration/connections/{cs_connection.id}/health/',
            f'/api/v1/students/{cs_student.id}/attendance/',
            f'/api/v1/courses/{cs_course.id}/registrations/',
        ]
        for url in urls:
            r = self._get(api, other_school_admin, url)
            assert r.status_code == 404, f'{url} -> {r.status_code}'

    def test_other_admin_cannot_mutate_first_tenant_resources(
            self, api, other_school_admin, cs_course, cs_student, cs_session,
            cs_camera, cs_connection, cs_record):
        api.force_authenticate(user=other_school_admin)
        mutations = [
            ('patch', f'/api/v1/students/{cs_student.id}/', {'first_name': 'Hacked'}),
            ('delete', f'/api/v1/students/{cs_student.id}/', None),
            ('patch', f'/api/v1/courses/{cs_course.id}/', {'course_title': 'Hacked'}),
            ('patch', f'/api/v1/cameras/{cs_camera.id}/', {'name': 'Hacked'}),
            ('delete', f'/api/v1/cameras/{cs_camera.id}/', None),
            ('patch', f'/api/v1/integration/connections/{cs_connection.id}/',
             {'name': 'Hacked'}),
            ('delete', f'/api/v1/integration/connections/{cs_connection.id}/', None),
            ('post', f'/api/v1/sessions/{cs_session.id}/stop/', {}),
            ('post', f'/api/v1/sessions/{cs_session.id}/start/', {}),
            ('post', f'/api/v1/cameras/{cs_camera.id}/api-key/', {}),
            ('post', f'/api/v1/integration/connections/{cs_connection.id}/rotate-key/',
             {'credential': 'api_key'}),
            ('post', f'/api/v1/integration/connections/{cs_connection.id}/sync/', {}),
            ('post', f'/api/v1/attendance/records/{cs_record.id}/override/',
             {'new_status': 'absent', 'reason': 'cross tenant attempt'}),
        ]
        for method, url, payload in mutations:
            fn = getattr(api, method)
            if payload is None:
                r = fn(url)
            else:
                r = fn(url, payload, format='json')
            assert r.status_code == 404, (
                f'{method.upper()} {url} -> {r.status_code}')

        # Verify nothing actually changed.
        cs_student.refresh_from_db()
        cs_course.refresh_from_db()
        cs_camera.refresh_from_db()
        cs_connection.refresh_from_db()
        assert cs_student.first_name == 'Ada'
        assert cs_course.course_title == 'Stage 7 Course'
        assert cs_camera.name == 'S7 Camera'
        assert cs_connection.name == 'S7 SMS'

    def test_other_admin_cannot_verify_first_tenant_attendance(
            self, api, other_school_admin, cs_record):
        """Cross-tenant approval/verification must 404, not mutate."""
        cs_record.status = 'pending_verification'
        cs_record.save(update_fields=['status'])
        api.force_authenticate(user=other_school_admin)
        for url in (
                f'/api/v1/attendance/{cs_record.id}/approve/',
                f'/api/v1/attendance/{cs_record.id}/reject/',
                f'/api/v1/attendance/sessions/{cs_record.session_id}/approve-all/',
                f'/api/v1/attendance/sessions/{cs_record.session_id}/reject-all/'):
            r = api.post(url, {'reason': 'cross tenant'}, format='json')
            assert r.status_code == 404, f'{url} -> {r.status_code}'
        cs_record.refresh_from_db()
        assert cs_record.status == 'pending_verification'
        # And the first tenant's pending queue must not list it either.
        r = api.get('/api/v1/attendance/pending/')
        assert r.status_code == 200
        rows = r.json()['data']
        rows = rows['results'] if isinstance(rows, dict) else rows
        assert str(cs_record.id) not in {str(row['id']) for row in rows}

    def test_other_admin_cannot_read_attendance_records(self, api,
                                                        other_school_admin,
                                                        cs_record,
                                                        other_inst_record):
        r = self._get(api, other_school_admin, '/api/v1/attendance/records/')
        assert r.status_code == 200
        ids = [row['id'] for row in r.json()['data']['results']]
        # The first tenant's record must never leak across institutions ...
        assert str(cs_record.id) not in ids
        # ... while the other institution's own record stays visible to it.
        assert str(other_inst_record.id) in ids

    def test_other_admin_cannot_see_first_tenant_integration_logs(
            self, api, other_school_admin, cs_record, other_inst_record):
        SynchronizationLog.objects.create(
            attendance_record=cs_record, sync_status='failed',
            error_message='first tenant failure')
        SynchronizationLog.objects.create(
            attendance_record=other_inst_record, sync_status='failed',
            error_message='other tenant failure')
        r = self._get(api, other_school_admin, '/api/v1/integration/sync-logs/')
        assert r.status_code == 200
        body = r.json()['data']
        rows = body['results'] if isinstance(body, dict) else body
        messages = [row.get('error_message') for row in rows]
        assert 'first tenant failure' not in messages

    def test_other_admin_cannot_read_first_tenant_audit_logs(
            self, api, other_school_admin, school_admin):
        from apps.audit.services import AuditService
        from apps.audit.models import SystemAuditLog
        AuditService.log(user=school_admin, action='S7_TEST_EVENT',
                         resource_type='test')
        assert SystemAuditLog.objects.filter(action='S7_TEST_EVENT').exists()
        r = self._get(api, other_school_admin, '/api/v1/admin-monitor/audit-logs/')
        assert r.status_code == 200
        body = r.json()['data']
        rows = body['results'] if isinstance(body, dict) else body
        assert not any(row.get('action') == 'S7_TEST_EVENT' for row in rows)

    def test_client_supplied_institution_id_is_not_trusted(
            self, api, other_school_admin, cs_student):
        """A foreign institution ID in the query string must not widen scope."""
        r = self._get(
            api, other_school_admin,
            f'/api/v1/students/?institution={cs_student.institution_id}')
        assert r.status_code == 200
        rows = r.json()['data']['results']
        assert all(row['id'] != str(cs_student.id) for row in rows)

    def test_client_supplied_institution_id_on_create_is_ignored(
            self, api, other_school_admin, cs_student):
        api.force_authenticate(user=other_school_admin)
        r = api.post('/api/v1/students/', {
            'student_id': 'S7-777', 'first_name': 'New', 'last_name': 'Person',
            'department': str(cs_student.department_id),
            'institution': str(cs_student.institution_id),
        }, format='json')
        assert r.status_code in (201, 400)
        if r.status_code == 201:
            created = r.json()['data']
            assert created['institution'] != str(cs_student.institution_id)

    def test_other_institution_lecturer_cannot_read_sessions(
            self, api, other_lecturer, cs_session):
        r = self._get(api, other_lecturer, f'/api/v1/sessions/{cs_session.id}/')
        assert r.status_code == 404


# ── 3. secret exposure ──────────────────────────────────────────────────────

@pytest.mark.django_db
class TestSecretExposure:
    def test_camera_serializer_never_returns_api_key_on_reads(
            self, api, school_admin, cs_camera):
        token = cs_camera.issue_api_key()
        api.force_authenticate(user=school_admin)
        for url in ('/api/v1/cameras/', f'/api/v1/cameras/{cs_camera.id}/'):
            r = api.get(url)
            assert r.status_code == 200
            raw = r.content.decode()
            assert token not in raw
            assert 'ftcam_' not in raw
        # Hash is not exposed either.
        r = api.get(f'/api/v1/cameras/{cs_camera.id}/')
        body = r.json()['data']
        assert 'api_key_hash' not in body

    def test_sms_connection_serializer_never_returns_credentials(
            self, api, school_admin, cs_connection):
        cs_connection.set_api_key('sk-live-super-secret-value-123456')
        cs_connection.set_webhook_secret('whsec-super-secret-value')
        cs_connection.save()
        api.force_authenticate(user=school_admin)
        r = api.get('/api/v1/integration/connections/')
        assert r.status_code == 200
        raw = r.content.decode()
        assert 'sk-live-super-secret-value-123456' not in raw
        assert 'whsec-super-secret-value' not in raw
        assert '_api_key_encrypted' not in raw
        assert '_webhook_secret_encrypted' not in raw
        body = r.json()['data']
        rows = body['results'] if isinstance(body, dict) else body
        row = next(x for x in rows if x['id'] == str(cs_connection.id))
        assert row['has_api_key'] is True
        assert row['has_webhook_secret'] is True
        assert row['api_key_hint'] == '…3456'

    def test_rotate_key_returns_plaintext_exactly_once(
            self, api, school_admin, cs_connection):
        cs_connection.set_api_key('old-key-value-1111')
        cs_connection.save()
        # Rotation is a step-up action: use a real login token.
        login = api.post('/api/v1/auth/login/',
                         {'email': 'sa@s7u.edu', 'password': 'testpass123'},
                         format='json')
        api.credentials(
            HTTP_AUTHORIZATION=f"Bearer {login.json()['data']['access']}")
        r = api.post(
            f'/api/v1/integration/connections/{cs_connection.id}/rotate-key/',
            {'credential': 'api_key'}, format='json')
        assert r.status_code == 200
        new_value = r.json()['data']['value']
        assert new_value and len(new_value) > 20
        # Subsequent reads never expose it.
        r2 = api.get('/api/v1/integration/connections/')
        assert new_value not in r2.content.decode()

    def test_user_payload_never_contains_password_hash(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.get('/api/v1/users/')
        assert r.status_code == 200
        raw = r.content.decode()
        assert 'pbkdf2_' not in raw
        assert 'password' not in raw

    def test_biometric_embedding_never_serialized(self, api, school_admin,
                                                  cs_student):
        from apps.embeddings.models import FaceEmbedding
        FaceEmbedding.objects.create(
            student=cs_student, embedding_encrypted=b'ciphertext',
            is_active=True, embedding_model='buffalo_l')
        api.force_authenticate(user=school_admin)
        r = api.get(f'/api/v1/students/{cs_student.id}/')
        assert r.status_code == 200
        assert 'embedding' not in r.json()['data']


# ── 4. token hygiene ────────────────────────────────────────────────────────

@pytest.mark.django_db
class TestTokenHygiene:
    def test_forged_jwt_is_rejected(self, api, school_admin):
        api.credentials(HTTP_AUTHORIZATION='Bearer not.a.real.jwt')
        r = api.get('/api/v1/users/me/')
        assert r.status_code == 401

    def test_expired_access_token_is_rejected(self, api, school_admin):
        refresh = RefreshToken.for_user(school_admin)
        access = refresh.access_token
        access.set_exp(lifetime=timedelta(seconds=-10))
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        r = api.get('/api/v1/users/me/')
        assert r.status_code == 401

    def test_refresh_token_cannot_be_used_as_access_token(self, api, school_admin):
        refresh = RefreshToken.for_user(school_admin)
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh}')
        r = api.get('/api/v1/users/me/')
        assert r.status_code == 401

    def test_inactive_user_token_is_rejected(self, api, school_admin):
        refresh = RefreshToken.for_user(school_admin)
        school_admin.is_active = False
        school_admin.save(update_fields=['is_active'])
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
        r = api.get('/api/v1/users/me/')
        assert r.status_code == 401

    def test_login_returns_working_access_token(self, api, school_admin):
        r = api.post('/api/v1/auth/login/',
                     {'email': 'sa@s7u.edu', 'password': 'testpass123'},
                     format='json')
        assert r.status_code == 200
        data = r.json()['data']
        assert data['access'] and data['refresh']
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
        me = api.get('/api/v1/users/me/')
        assert me.status_code == 200
        assert me.json()['data']['email'] == 'sa@s7u.edu'

    def test_wrong_password_returns_401(self, api, school_admin):
        r = api.post('/api/v1/auth/login/',
                     {'email': 'sa@s7u.edu', 'password': 'wrong-password'},
                     format='json')
        assert r.status_code == 401

    def test_mfa_challenge_token_cannot_be_used_as_access_token(
            self, api, school_admin):
        from apps.authentication import mfa as mfa_mod
        from apps.authentication.views import MFA_CHALLENGE_CLAIM
        school_admin.mfa_enabled = True
        school_admin.mfa_secret = mfa_mod.generate_secret()
        school_admin.save()
        r = api.post('/api/v1/auth/login/',
                     {'email': 'sa@s7u.edu', 'password': 'testpass123'},
                     format='json')
        assert r.status_code == 200
        challenge = r.json()['data']['challenge_token']
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {challenge}')
        me = api.get('/api/v1/users/me/')
        assert me.status_code == 401
        assert MFA_CHALLENGE_CLAIM


# ── 5. step-up enforcement ──────────────────────────────────────────────────

@pytest.mark.django_db
class TestStepUpEnforcement:
    def test_sms_rotate_requires_recent_auth(self, api, school_admin, cs_connection):
        """A token whose auth_time is stale must be blocked from rotation."""
        cs_connection.set_api_key('existing-key')
        cs_connection.save()
        refresh = RefreshToken.for_user(school_admin)
        refresh['auth_time'] = int(timezone.now().timestamp()) - 3600
        refresh.access_token['auth_time'] = refresh['auth_time']
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
        r = api.post(
            f'/api/v1/integration/connections/{cs_connection.id}/rotate-key/',
            {'credential': 'api_key'}, format='json')
        assert r.status_code == 403
        assert r.json()['error']['code'] == 'step_up_required'

    def test_sms_rotate_succeeds_with_fresh_auth(self, api, school_admin,
                                                 cs_connection):
        cs_connection.set_api_key('existing-key')
        cs_connection.save()
        r = api.post('/api/v1/auth/login/',
                     {'email': 'sa@s7u.edu', 'password': 'testpass123'},
                     format='json')
        access = r.json()['data']['access']
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        r2 = api.post(
            f'/api/v1/integration/connections/{cs_connection.id}/rotate-key/',
            {'credential': 'api_key'}, format='json')
        assert r2.status_code == 200

    def test_camera_first_key_issue_needs_no_step_up(self, api, school_admin,
                                                    cs_camera):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/cameras/{cs_camera.id}/api-key/')
        assert r.status_code == 200
        assert r.json()['data']['rotated'] is False

    def test_camera_key_rotation_requires_recent_auth(self, api, school_admin,
                                                      cs_camera):
        cs_camera.issue_api_key()
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/cameras/{cs_camera.id}/api-key/')
        assert r.status_code == 403
        assert r.json()['error']['code'] == 'step_up_required'


# ── 6. rate limiting ────────────────────────────────────────────────────────

@pytest.mark.django_db
class TestRateLimiting:
    def test_login_scope_throttles(self, api, school_admin):
        cache.clear()
        last = None
        for _ in range(30):
            last = api.post('/api/v1/auth/login/',
                            {'email': 'sa@s7u.edu', 'password': 'wrong'},
                            format='json')
            if last.status_code == 429:
                break
        assert last is not None and last.status_code == 429
        assert last.json()['error']['code'] == 'RATE_LIMIT_EXCEEDED'


# ── 7. error envelope and input validation ──────────────────────────────────

@pytest.mark.django_db
class TestErrorEnvelopeAndValidation:
    def test_404_envelope_shape(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.get(f'/api/v1/students/{uuid.uuid4()}/')
        assert r.status_code == 404
        body = r.json()
        assert body['status'] == 'error'
        assert body['error']['code'] == 'NOT_FOUND'

    def test_validation_error_envelope_shape(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/students/', {}, format='json')
        assert r.status_code == 400
        body = r.json()
        assert body['status'] == 'error'
        assert body['error']['code'] == 'VALIDATION_ERROR'
        assert 'details' in body['error']

    def test_errors_do_not_leak_tracebacks(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/students/', {}, format='json')
        raw = r.content.decode().lower()
        assert 'traceback' not in raw
        assert 'django' not in raw

    def test_unknown_route_does_not_500(self, api):
        r = api.get('/api/v1/this-route-does-not-exist/')
        assert r.status_code == 404

    def test_school_admin_cannot_escalate_to_super_admin(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/users/', {
            'email': 'evil@s7u.edu', 'username': 'evil',
            'first_name': 'E', 'last_name': 'V',
            'role': 'super_admin', 'password': 'testpass123',
            'confirm_password': 'testpass123',
        }, format='json')
        assert r.status_code == 400
        assert not User.objects.filter(email='evil@s7u.edu').exists()

    def test_cross_institution_camera_classroom_rejected(self, api, school_admin,
                                                         cs_camera, other_inst):
        from apps.sessions.models import Classroom
        foreign_classroom = Classroom.objects.create(
            institution=other_inst, name='Foreign Room', code='FR1')
        api.force_authenticate(user=school_admin)
        r = api.patch(f'/api/v1/cameras/{cs_camera.id}/',
                      {'classroom': str(foreign_classroom.id)}, format='json')
        assert r.status_code == 400


# ── 8. role matrix over main endpoint groups ────────────────────────────────

@pytest.mark.django_db
class TestRoleMatrix:
    """A compact matrix: which roles may reach which endpoint group.

    Expectations follow the permission-flag model (Stage 4): the role that
    holds the flag gets 200, the role that does not gets 403.
    """

    def _status(self, api, user, url):
        api.force_authenticate(user=user)
        return api.get(url).status_code

    def test_staff_management(self, api, school_admin, lecturer, tech_operator,
                              officer, student_user, dept_admin):
        url = '/api/v1/users/'
        assert self._status(api, school_admin, url) == 200
        assert self._status(api, dept_admin, url) == 200
        assert self._status(api, lecturer, url) == 403
        assert self._status(api, tech_operator, url) == 403
        assert self._status(api, officer, url) == 403
        assert self._status(api, student_user, url) == 403

    def test_devices(self, api, school_admin, lecturer, tech_operator,
                     officer, student_user, dept_admin):
        url = '/api/v1/cameras/'
        assert self._status(api, school_admin, url) == 200
        assert self._status(api, tech_operator, url) == 200
        assert self._status(api, lecturer, url) == 200   # read allowed
        assert self._status(api, officer, url) == 200
        # department_admin is in ADMIN_ROLES, so IsAdminOrLecturer grants
        # read; they still cannot *manage* devices (no can_manage_devices).
        assert self._status(api, dept_admin, url) == 200
        assert self._status(api, student_user, url) == 403

    def test_integrations(self, api, school_admin, lecturer, tech_operator,
                          officer, student_user, dept_admin):
        url = '/api/v1/integration/connections/'
        assert self._status(api, school_admin, url) == 200
        assert self._status(api, tech_operator, url) == 200
        assert self._status(api, lecturer, url) == 403
        assert self._status(api, officer, url) == 403
        assert self._status(api, dept_admin, url) == 403
        assert self._status(api, student_user, url) == 403

    def test_reports(self, api, school_admin, lecturer, tech_operator,
                     officer, student_user, dept_admin):
        url = '/api/v1/reporting/analytics/'
        assert self._status(api, school_admin, url) == 200
        assert self._status(api, lecturer, url) == 200
        assert self._status(api, dept_admin, url) == 200
        assert self._status(api, tech_operator, url) == 403
        assert self._status(api, student_user, url) == 403

    def test_audit_logs(self, api, school_admin, lecturer, tech_operator,
                        officer, student_user):
        url = '/api/v1/admin-monitor/audit-logs/'
        assert self._status(api, school_admin, url) == 200
        assert self._status(api, tech_operator, url) == 200
        assert self._status(api, lecturer, url) == 403
        assert self._status(api, officer, url) == 403
        assert self._status(api, student_user, url) == 403

    def test_compliance_endpoints(self, api, school_admin, lecturer,
                                  tech_operator, officer, student_user):
        url = '/api/v1/embeddings/status/'
        assert self._status(api, school_admin, url) == 200
        assert self._status(api, lecturer, url) == 200
        # Embedding status is admin/lecturer-scoped (IsAdminOrLecturer);
        # technical_operator is a device manager, not an academic viewer.
        assert self._status(api, tech_operator, url) == 403
        assert self._status(api, student_user, url) == 403

        url = '/api/v1/embeddings/dpa/'
        assert self._status(api, school_admin, url) == 200
        assert self._status(api, tech_operator, url) == 200
        assert self._status(api, lecturer, url) == 403
        assert self._status(api, student_user, url) == 403

    def test_student_portal_is_student_only(self, api, student_user,
                                            linked_student, school_admin,
                                            lecturer):
        for url in ('/api/v1/student/attendance/',
                    '/api/v1/student/timetable/',
                    '/api/v1/student/active-sessions/',
                    '/api/v1/student/enrollment/',
                    '/api/v1/student/data/export/'):
            assert self._status(api, student_user, url) == 200, url
            assert self._status(api, school_admin, url) == 403, url
            assert self._status(api, lecturer, url) == 403, url

    def test_session_lifecycle_requires_can_start_sessions(
            self, api, lecturer, officer, tech_operator, student_user,
            cs_session):
        url = f'/api/v1/sessions/{cs_session.id}/stop/'
        api.force_authenticate(user=lecturer)
        assert api.post(url).status_code in (200, 400)
        # attendance_officer has can_start_sessions by default, so the
        # lifecycle endpoint is open to them (may still 400 on state).
        api.force_authenticate(user=officer)
        assert api.post(url).status_code in (200, 400)
        api.force_authenticate(user=tech_operator)
        assert api.post(url).status_code == 403
        api.force_authenticate(user=student_user)
        assert api.post(url).status_code == 403

    def test_override_requires_can_override_attendance(
            self, api, lecturer, officer, school_admin, cs_record):
        url = f'/api/v1/attendance/records/{cs_record.id}/override/'
        payload = {'new_status': 'absent', 'reason': 'Stage 7 override check'}
        api.force_authenticate(user=lecturer)
        assert api.post(url, payload, format='json').status_code == 403
        api.force_authenticate(user=officer)
        assert api.post(url, payload, format='json').status_code == 200
        api.force_authenticate(user=school_admin)
        assert api.post(url, payload, format='json').status_code == 200

    def test_platform_admin_can_reach_platform_only_endpoints(
            self, api, platform_admin, school_admin):
        url = '/api/v1/register/applications/'
        assert self._status(api, platform_admin, url) == 200
        assert self._status(api, school_admin, url) == 403

    def test_notification_endpoints_are_recipient_scoped(self, api,
                                                         school_admin, lecturer):
        from apps.notifications.models import Notification
        mine = Notification.objects.create(
            recipient=school_admin, title='Mine', message='m',
            notification_type='system')
        theirs = Notification.objects.create(
            recipient=lecturer, title='Theirs', message='t',
            notification_type='system')
        api.force_authenticate(user=school_admin)
        r = api.get('/api/v1/notifications/')
        assert r.status_code == 200
        body = r.json()['data']
        rows = body['results'] if isinstance(body, dict) else body
        ids = {row['id'] for row in rows}
        assert str(mine.id) in ids
        assert str(theirs.id) not in ids
        # Cannot mark someone else's notification read.
        r2 = api.patch(f'/api/v1/notifications/{theirs.id}/read/')
        assert r2.status_code == 404


# ── 9. regression: core flows still work after the security sweep ───────────

@pytest.mark.django_db
class TestRegressionSmoke:
    def test_health_endpoint(self, api):
        r = api.get('/api/v1/health/')
        assert r.status_code == 200

    def test_me_endpoint_returns_permissions(self, api, lecturer):
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/users/me/')
        assert r.status_code == 200
        body = r.json()['data']
        assert body['email'] == 'lec@s7u.edu'
        assert 'can_start_sessions' in body['permissions']

    def test_student_can_read_own_attendance(self, api, student_user,
                                             linked_student, cs_session,
                                             cs_record):
        api.force_authenticate(user=student_user)
        r = api.get('/api/v1/student/attendance/')
        assert r.status_code == 200

    def test_success_envelope_shape(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.get('/api/v1/students/')
        assert r.status_code == 200
        body = r.json()
        assert body['status'] == 'success'
        assert 'data' in body and 'timestamp' in body

    def test_pagination_shape(self, api, school_admin, cs_student):
        api.force_authenticate(user=school_admin)
        r = api.get('/api/v1/students/')
        data = r.json()['data']
        for key in ('count', 'next', 'previous', 'total_pages',
                    'current_page', 'results'):
            assert key in data, key
