"""
Stage 6 tests: integration + camera polish.

Integration:
  - SMS connector CRUD (create/update/delete) with tenant isolation
  - adapter selection + validation (base URL required for URL adapters,
    http(s) scheme, timeout bounds, per-institution unique name)
  - field mapping: validation + applied during sync
  - diagnostics endpoint: checks, failure reason, recent runs/failures
  - health endpoint returns an error reason when unreachable
  - per-record sync logs endpoint with filters
  - sync runs filterable by connection / status
  - disabled connection cannot be synced
  - audit entries for create/update/delete
  - run_full_sync marks partial + error reason on adapter failure

Cameras:
  - health summary endpoint
  - test updates health_status / last_heartbeat_at
  - key issue vs. rotation (rotation requires recent auth step-up)
  - duplicate name → field-level 400
  - classroom from another institution rejected
  - list filters (health_status, search)
  - audit entries
"""
from unittest.mock import MagicMock, patch

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import SystemAuditLog
from apps.cameras.models import CameraSource
from apps.integration.models import SMSConnection, SyncRun, SynchronizationLog
from apps.institutions.models import (Department, Faculty, Institution,
                                      InstitutionMembership)
from apps.sessions.models import Classroom
from apps.users.models import User


# ── fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def inst(db):
    return Institution.objects.create(name='Stage6 Uni', code='S6U', status='active')


@pytest.fixture
def other_inst(db):
    return Institution.objects.create(name='Other Stage6 Uni', code='S6O', status='active')


def _user(role, institution, email, **extra):
    return User.objects.create_user(
        email=email, username=email.split('@')[0], password='testpass123',
        role=role, institution=institution, **extra)


def _member(user, institution, department=None):
    return InstitutionMembership.objects.create(
        user=user, institution=institution, role=user.role,
        department=department, is_default=True)


@pytest.fixture
def school_admin(db, inst):
    u = _user('school_admin', inst, 'sa@s6u.edu')
    _member(u, inst)
    return u


@pytest.fixture
def other_admin(db, other_inst):
    u = _user('school_admin', other_inst, 'sa@s6o.edu')
    _member(u, other_inst)
    return u


@pytest.fixture
def tech_operator(db, inst):
    u = _user('technical_operator', inst, 'tech@s6u.edu')
    _member(u, inst)
    return u


@pytest.fixture
def lecturer(db, inst):
    return _user('lecturer', inst, 'lec@s6u.edu')


@pytest.fixture
def classroom(db, inst):
    return Classroom.objects.create(institution=inst, code='S6-R1', name='Room 1')


@pytest.fixture
def other_classroom(db, other_inst):
    return Classroom.objects.create(institution=other_inst, code='S6-OR1', name='Other')


def _conn(institution, **extra):
    defaults = dict(institution=institution, name='Primary SMS',
                    adapter_type='simulated', base_url='http://localhost:8001',
                    is_active=True)
    defaults.update(extra)
    return SMSConnection.objects.create(**defaults)


def _camera(institution, **extra):
    defaults = dict(institution=institution, name='Cam A', source_type='webcam',
                    connection_string='0')
    defaults.update(extra)
    return CameraSource.objects.create(**defaults)


# ── integration: connector CRUD ─────────────────────────────────────────────

@pytest.mark.django_db
class TestConnectorCRUD:

    def test_create_connector(self, api, school_admin, inst):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/integration/connections/', {
            'name': 'SIS REST', 'adapter_type': 'rest',
            'base_url': 'https://sis.example.edu', 'timeout_seconds': 20,
            'field_mapping': {'student_id': 'matric_no'},
        }, format='json')
        assert r.status_code == 201, r.data
        data = r.json()['data']
        assert data['name'] == 'SIS REST'
        assert data['adapter_type'] == 'rest'
        assert data['field_mapping'] == {'student_id': 'matric_no'}
        conn = SMSConnection.objects.get(name='SIS REST')
        assert conn.institution_id == inst.id

    def test_create_requires_base_url_for_rest(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/integration/connections/', {
            'name': 'No URL', 'adapter_type': 'rest',
        }, format='json')
        assert r.status_code == 400

    def test_create_rejects_non_http_base_url(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/integration/connections/', {
            'name': 'Bad URL', 'adapter_type': 'rest', 'base_url': 'ftp://x',
        }, format='json')
        assert r.status_code == 400

    def test_create_rejects_bad_timeout(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/integration/connections/', {
            'name': 'Slow', 'adapter_type': 'mock', 'timeout_seconds': 2,
        }, format='json')
        assert r.status_code == 400

    def test_create_rejects_bad_mapping(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/integration/connections/', {
            'name': 'Map', 'adapter_type': 'mock', 'field_mapping': ['a', 'b'],
        }, format='json')
        assert r.status_code == 400

    def test_create_rejects_duplicate_name(self, api, school_admin, inst):
        _conn(inst, name='Dup')
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/integration/connections/', {
            'name': 'Dup', 'adapter_type': 'mock',
        }, format='json')
        assert r.status_code == 400

    def test_update_connector_and_mapping(self, api, school_admin, inst):
        conn = _conn(inst, name='Old')
        api.force_authenticate(user=school_admin)
        r = api.patch(f'/api/v1/integration/connections/{conn.id}/', {
            'name': 'New', 'field_mapping': {'code': 'course_code'},
        }, format='json')
        assert r.status_code == 200, r.data
        conn.refresh_from_db()
        assert conn.name == 'New'
        assert conn.field_mapping == {'code': 'course_code'}

    def test_delete_connector(self, api, school_admin, inst):
        conn = _conn(inst, name='Gone')
        api.force_authenticate(user=school_admin)
        r = api.delete(f'/api/v1/integration/connections/{conn.id}/')
        assert r.status_code == 204
        assert not SMSConnection.objects.filter(pk=conn.pk).exists()

    def test_other_institution_cannot_touch_connector(self, api, other_admin, inst):
        conn = _conn(inst, name='Private')
        api.force_authenticate(user=other_admin)
        assert api.get(f'/api/v1/integration/connections/{conn.id}/').status_code == 404
        assert api.patch(f'/api/v1/integration/connections/{conn.id}/',
                         {'name': 'Hack'}, format='json').status_code == 404
        assert api.delete(f'/api/v1/integration/connections/{conn.id}/').status_code == 404

    def test_lecturer_cannot_create_connector(self, api, lecturer):
        api.force_authenticate(user=lecturer)
        r = api.post('/api/v1/integration/connections/', {
            'name': 'Nope', 'adapter_type': 'mock'}, format='json')
        assert r.status_code == 403

    def test_create_update_delete_are_audited(self, api, school_admin, inst):
        api.force_authenticate(user=school_admin)
        r = api.post('/api/v1/integration/connections/',
                     {'name': 'Audited', 'adapter_type': 'mock'}, format='json')
        conn_id = r.json()['data']['id']
        api.patch(f'/api/v1/integration/connections/{conn_id}/',
                  {'name': 'Audited 2'}, format='json')
        api.delete(f'/api/v1/integration/connections/{conn_id}/')
        actions = set(SystemAuditLog.objects.values_list('action', flat=True))
        assert {'SMS_CONNECTION_CREATED', 'SMS_CONNECTION_UPDATED',
                'SMS_CONNECTION_DELETED'} <= actions


# ── integration: health + diagnostics ───────────────────────────────────────

@pytest.mark.django_db
class TestDiagnostics:

    def test_health_returns_error_reason_when_unreachable(self, api, school_admin, inst):
        conn = _conn(inst, name='Down', adapter_type='rest',
                     base_url='http://sms.invalid')
        api.force_authenticate(user=school_admin)
        with patch('apps.integration.adapter.RESTSchoolSystemAdapter.health_check',
                   return_value=False):
            r = api.get(f'/api/v1/integration/connections/{conn.id}/health/')
        assert r.status_code == 200
        data = r.json()['data']
        assert data['connected'] is False
        assert data['connection_status'] == 'error'
        assert 'error' in data

    def test_diagnostics_shape(self, api, school_admin, inst):
        conn = _conn(inst, name='Diag')
        api.force_authenticate(user=school_admin)
        with patch('apps.integration.adapter.SimulatedSMSAdapter.health_check',
                   return_value=True):
            r = api.get(f'/api/v1/integration/connections/{conn.id}/diagnostics/')
        assert r.status_code == 200
        data = r.json()['data']
        assert data['healthy'] is True
        assert data['connection']['name'] == 'Diag'
        keys = {c['key'] for c in data['checks']}
        assert {'reachable', 'adapter_configured', 'api_key_present',
                'base_url_present', 'active'} <= keys
        assert data['recent_runs'] == []
        assert data['recent_failures'] == []

    def test_diagnostics_reports_unhealthy_reason(self, api, school_admin, inst):
        conn = _conn(inst, name='Broken')
        api.force_authenticate(user=school_admin)

        class _Adapter:
            last_error = 'Could not connect — check the base URL.'

            def health_check(self):
                return False

        with patch('apps.integration.views.get_adapter_for_connection',
                   return_value=_Adapter()):
            r = api.get(f'/api/v1/integration/connections/{conn.id}/diagnostics/')
        data = r.json()['data']
        assert data['healthy'] is False
        assert 'Could not connect' in data['error']
        reachable = next(c for c in data['checks'] if c['key'] == 'reachable')
        assert reachable['ok'] is False

    def test_diagnostics_scoped_to_institution(self, api, other_admin, inst):
        conn = _conn(inst, name='Secret')
        api.force_authenticate(user=other_admin)
        r = api.get(f'/api/v1/integration/connections/{conn.id}/diagnostics/')
        assert r.status_code == 404


# ── integration: sync runs, logs, sync guard ────────────────────────────────

@pytest.mark.django_db
class TestSyncRunsAndLogs:

    def test_sync_runs_filter_by_connection_and_status(self, api, school_admin, inst):
        c1 = _conn(inst, name='C1')
        c2 = _conn(inst, name='C2')
        SyncRun.objects.create(connection=c1, run_type='full', status='success')
        SyncRun.objects.create(connection=c2, run_type='full', status='failed',
                               error_detail='boom')
        api.force_authenticate(user=school_admin)
        r = api.get(f'/api/v1/integration/sync-runs/?connection={c1.id}')
        assert r.status_code == 200
        results = r.json()['data']['results']
        assert len(results) == 1
        assert results[0]['connection_name'] == 'C1'
        r = api.get('/api/v1/integration/sync-runs/?status=failed')
        assert len(r.json()['data']['results']) == 1
        assert r.json()['data']['results'][0]['status'] == 'failed'

    def test_disabled_connection_cannot_sync(self, api, school_admin, inst):
        conn = _conn(inst, name='Disabled', is_active=False)
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/integration/connections/{conn.id}/sync/')
        assert r.status_code == 400

    def test_sync_queues_task_when_active(self, api, school_admin, inst):
        conn = _conn(inst, name='Active')
        api.force_authenticate(user=school_admin)
        task = MagicMock(id='task-123')
        with patch('apps.integration.tasks.run_full_sync.delay', return_value=task):
            r = api.post(f'/api/v1/integration/connections/{conn.id}/sync/')
        assert r.status_code == 202
        assert r.json()['data']['status'] == 'queued'

    def test_sync_logs_endpoint_filters(self, api, school_admin, inst, classroom):
        from apps.attendance.models import AttendanceRecord
        from apps.courses.models import Course
        from apps.sessions.models import AttendanceSession
        from apps.students.models import Student

        faculty = Faculty.objects.create(institution=inst, name='F')
        dept = Department.objects.create(institution=inst, faculty=faculty, name='D')
        student = Student.objects.create(institution=inst, department=dept,
                                         student_id='S601', first_name='A',
                                         last_name='B', email='a@s6u.edu')
        course = Course.objects.create(institution=inst, department=dept,
                                       course_code='CS601', course_title='X', credits=3)
        session = AttendanceSession.objects.create(
            institution=inst, course=course, lecturer=school_admin,
            classroom=classroom, session_date=timezone.localdate(),
            start_time=timezone.now(), status='finalized', trigger_type='manual')
        rec = AttendanceRecord.objects.create(session=session, student=student,
                                              course=course, status='present')
        SynchronizationLog.objects.create(attendance_record=rec, sync_status='failed',
                                          error_message='HTTP 401', attempt_count=2)
        api.force_authenticate(user=school_admin)
        r = api.get('/api/v1/integration/sync-logs/?status=failed&search=S601')
        assert r.status_code == 200
        results = r.json()['data']['results']
        assert len(results) == 1
        assert results[0]['student_id'] == 'S601'
        assert results[0]['error_message'] == 'HTTP 401'
        r = api.get('/api/v1/integration/sync-logs/?status=success')
        assert r.json()['data']['results'] == []

    def test_sync_logs_requires_integrations_permission(self, api, lecturer):
        api.force_authenticate(user=lecturer)
        assert api.get('/api/v1/integration/sync-logs/').status_code == 403


# ── integration: field mapping applied during sync ──────────────────────────

@pytest.mark.django_db
class TestFieldMappingSync:

    def test_mapping_normalises_student_fields(self, inst):
        from apps.integration.tasks import _sync_students

        class _Adapter:
            def fetch_students(self, params=None):
                return [{'id': 'EXT-1', 'matric_no': 'MAT-001',
                         'given_name': 'Ada', 'family_name': 'Lovelace',
                         'mail': 'ada@s6u.edu'}]

        created, updated = _sync_students(
            _Adapter(), inst,
            {'matric_no': 'student_id', 'given_name': 'first_name',
             'family_name': 'last_name', 'mail': 'email'})
        assert created == 1
        from apps.students.models import Student
        s = Student.objects.get(institution=inst, external_id='EXT-1')
        assert s.student_id == 'MAT-001'
        assert s.first_name == 'Ada'
        assert s.last_name == 'Lovelace'
        assert s.email == 'ada@s6u.edu'

    def test_without_mapping_keeps_original_names(self, inst):
        from apps.integration.tasks import _sync_students

        class _Adapter:
            def fetch_students(self, params=None):
                return [{'id': 'EXT-2', 'student_id': 'MAT-002',
                         'first_name': 'Grace', 'last_name': 'Hopper',
                         'email': 'grace@s6u.edu'}]

        _sync_students(_Adapter(), inst)
        from apps.students.models import Student
        s = Student.objects.get(institution=inst, external_id='EXT-2')
        assert s.student_id == 'MAT-002'

    def test_full_sync_marks_partial_on_adapter_error(self, inst):
        from apps.integration.tasks import run_full_sync

        conn = _conn(inst, name='Partial')

        class _Adapter:
            last_error = 'HTTP 401 — the API key was rejected.'

            def fetch_students(self, params=None): return []
            def fetch_courses(self, params=None): return []
            def fetch_course_registrations(self, params=None): return []
            def fetch_classrooms(self, params=None): return []

        with patch('apps.integration.tasks.get_adapter_for_connection',
                   return_value=_Adapter()):
            result = run_full_sync(str(conn.id))
        assert result['status'] == 'partial'
        conn.refresh_from_db()
        assert conn.connection_status == 'error'
        run = SyncRun.objects.filter(connection=conn).latest('started_at')
        assert run.status == 'partial'
        assert 'API key' in run.error_detail


# ── cameras ─────────────────────────────────────────────────────────────────

@pytest.mark.django_db
class TestCameraHealthAndKeys:

    def test_health_summary(self, api, tech_operator, inst):
        _camera(inst, name='A', health_status='online')
        _camera(inst, name='B', health_status='online')
        _camera(inst, name='C', health_status='offline')
        c = _camera(inst, name='D')
        c.issue_api_key()
        api.force_authenticate(user=tech_operator)
        r = api.get('/api/v1/cameras/health/')
        assert r.status_code == 200
        data = r.json()['data']
        assert data['total'] == 4
        assert data['online'] == 2
        assert data['connecting'] == 1
        assert data['processing'] == 0
        assert data['degraded'] == 0
        assert data['offline'] == 1
        assert data['unknown'] == 0
        assert data['with_key'] == 1

    def test_test_endpoint_updates_health(self, api, tech_operator, inst):
        cam = _camera(inst, name='Tested')
        api.force_authenticate(user=tech_operator)
        with patch('apps.cameras.views.CameraTestService.test_connection',
                   return_value={'status': 'ok', 'message': 'Camera accessible'}):
            r = api.post(f'/api/v1/cameras/{cam.id}/test/')
        assert r.status_code == 200
        data = r.json()['data']
        assert data['status'] == 'ok'
        assert data['health_status'] == 'online'
        cam.refresh_from_db()
        assert cam.health_status == 'online'
        assert cam.last_heartbeat_at is not None

    def test_test_endpoint_marks_offline_on_failure(self, api, tech_operator, inst):
        cam = _camera(inst, name='Failing', health_status='online')
        api.force_authenticate(user=tech_operator)
        with patch('apps.cameras.views.CameraTestService.test_connection',
                   return_value={'status': 'error', 'message': 'Cannot open'}):
            r = api.post(f'/api/v1/cameras/{cam.id}/test/')
        cam.refresh_from_db()
        assert cam.health_status == 'offline'
        assert r.json()['data']['health_status'] == 'offline'

    def test_first_key_issue_does_not_need_step_up(self, api, tech_operator, inst):
        cam = _camera(inst, name='Fresh')
        api.force_authenticate(user=tech_operator)
        r = api.post(f'/api/v1/cameras/{cam.id}/api-key/')
        assert r.status_code == 200
        data = r.json()['data']
        assert data['rotated'] is False
        assert data['api_key'].startswith('ftcam_')
        cam.refresh_from_db()
        assert cam.api_key_hint == data['api_key_hint']
        assert SystemAuditLog.objects.filter(action='CAMERA_KEY_ISSUED').exists()

    def test_key_rotation_requires_recent_auth(self, api, school_admin, inst):
        cam = _camera(inst, name='HasKey')
        cam.issue_api_key()
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/cameras/{cam.id}/api-key/')
        assert r.status_code == 403

    def test_key_rotation_with_fresh_jwt(self, api, school_admin, inst):
        cam = _camera(inst, name='Rotate')
        old = cam.issue_api_key()
        login = api.post('/api/v1/auth/login/', {
            'email': school_admin.email, 'password': 'testpass123'}, format='json')
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {login.json()['data']['access']}")
        r = api.post(f'/api/v1/cameras/{cam.id}/api-key/')
        assert r.status_code == 200
        data = r.json()['data']
        assert data['rotated'] is True
        assert data['api_key'] != old
        cam.refresh_from_db()
        assert cam.verify_api_key(data['api_key'])
        assert not cam.verify_api_key(old)
        assert SystemAuditLog.objects.filter(action='CAMERA_KEY_ROTATED').exists()
        api.credentials()

    def test_duplicate_camera_name_rejected(self, api, tech_operator, inst):
        _camera(inst, name='DupCam')
        api.force_authenticate(user=tech_operator)
        r = api.post('/api/v1/cameras/', {
            'name': 'DupCam', 'source_type': 'webcam'}, format='json')
        assert r.status_code == 400

    def test_classroom_from_other_institution_rejected(self, api, tech_operator,
                                                       other_classroom):
        api.force_authenticate(user=tech_operator)
        r = api.post('/api/v1/cameras/', {
            'name': 'CrossCam', 'source_type': 'webcam',
            'classroom': str(other_classroom.id)}, format='json')
        assert r.status_code == 400

    def test_list_filters_and_classroom_name(self, api, tech_operator, inst,
                                             classroom):
        _camera(inst, name='Online Cam', health_status='online',
                classroom=classroom)
        _camera(inst, name='Offline Cam', health_status='offline')
        api.force_authenticate(user=tech_operator)
        r = api.get('/api/v1/cameras/?health_status=online')
        results = r.json()['data']['results']
        assert len(results) == 1
        assert results[0]['name'] == 'Online Cam'
        assert results[0]['classroom_name'] == 'Room 1'
        assert results[0]['has_api_key'] is False
        r = api.get('/api/v1/cameras/?search=Offline')
        assert [c['name'] for c in r.json()['data']['results']] == ['Offline Cam']

    def test_camera_crud_is_audited(self, api, tech_operator, inst):
        api.force_authenticate(user=tech_operator)
        r = api.post('/api/v1/cameras/', {'name': 'AuditCam',
                                          'source_type': 'webcam'}, format='json')
        assert r.status_code == 201
        cam_id = r.json()['data']['id']
        api.patch(f'/api/v1/cameras/{cam_id}/', {'name': 'AuditCam2'}, format='json')
        api.delete(f'/api/v1/cameras/{cam_id}/')
        actions = set(SystemAuditLog.objects.values_list('action', flat=True))
        assert {'CAMERA_CREATED', 'CAMERA_UPDATED', 'CAMERA_DELETED'} <= actions
