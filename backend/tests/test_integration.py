"""
Integration & simulated SMS tests (Milestone 5 gate, spec §7, §15, §17).

Split into three sections:
1. TestSimulatedSMSEndpoints  — Django test client hits in-process /sms/ views
2. TestAttendancePushIdempotency — in-process /sms/attendance/ views
3. TestAcademicDataSync — DB tests that call adapter helper functions
   directly against the in-process simulated SMS (no HTTP; we bypass the
   SimulatedSMSAdapter class and use the in-memory data module directly).
4. TestAttendancePayloadSpec — verifies spec §15 field presence.
"""
import pytest
import json
from django.test import Client
from unittest.mock import patch, MagicMock

from simulated_sms import data as sms_data


# ---------------------------------------------------------------------------
# 1. Simulated SMS in-process endpoint tests
# ---------------------------------------------------------------------------

class TestSimulatedSMSEndpoints:

    def test_health_endpoint(self):
        c = Client()
        r = c.get('/sms/health/')
        assert r.status_code == 200
        assert r.json()['status'] == 'ok'

    def test_students_endpoint_returns_30(self):
        r = Client().get('/sms/students/')
        assert r.status_code == 200
        assert r.json()['count'] == 30

    def test_courses_endpoint(self):
        r = Client().get('/sms/courses/')
        assert r.json()['count'] == len(sms_data.COURSES)

    def test_registrations_endpoint(self):
        r = Client().get('/sms/registrations/')
        # 30 students × 4 CS courses = 120
        assert r.json()['count'] == 120

    def test_classrooms_endpoint(self):
        assert Client().get('/sms/classrooms/').json()['count'] == 3

    def test_timetables_endpoint(self):
        assert Client().get('/sms/timetables/').json()['count'] == 4

    def test_institution_endpoint(self):
        r = Client().get('/sms/institution/')
        assert r.json()['code'] == 'DUT'


# ---------------------------------------------------------------------------
# 2. Attendance push idempotency (in-process)
# ---------------------------------------------------------------------------

class TestAttendancePushIdempotency:

    def setup_method(self):
        sms_data._attendance_log.clear()

    def test_first_push_returns_reference(self):
        payload = {'idempotency_key': 'INST:STU001:SESSION001',
                   'external_student_id': 'STU001',
                   'attendance_status': 'present'}
        r = Client().post('/sms/attendance/', data=json.dumps(payload),
                          content_type='application/json')
        assert r.status_code == 201
        body = r.json()
        assert 'reference_id' in body
        assert not body['duplicate']

    def test_second_push_same_key_is_duplicate(self):
        payload = {'idempotency_key': 'INST:STU001:SESSION001',
                   'external_student_id': 'STU001'}
        Client().post('/sms/attendance/', data=json.dumps(payload),
                      content_type='application/json')
        r = Client().post('/sms/attendance/', data=json.dumps(payload),
                          content_type='application/json')
        assert r.status_code == 200
        assert r.json()['duplicate'] is True

    def test_different_keys_are_independent(self):
        for i in range(3):
            payload = {'idempotency_key': f'INST:STU{i:03d}:SESSION001',
                       'external_student_id': f'STU{i:03d}'}
            r = Client().post('/sms/attendance/', data=json.dumps(payload),
                              content_type='application/json')
            assert not r.json()['duplicate']
        assert len(sms_data._attendance_log) == 3

    def test_attendance_log_endpoint(self):
        payload = {'idempotency_key': 'INST:STU999:SESSION001',
                   'external_student_id': 'STU999', 'attendance_status': 'late'}
        Client().post('/sms/attendance/', data=json.dumps(payload),
                      content_type='application/json')
        r = Client().get('/sms/attendance/log/')
        assert r.json()['count'] >= 1


# ---------------------------------------------------------------------------
# 3. Academic data sync (uses in-memory data via a patched adapter)
# ---------------------------------------------------------------------------

@pytest.fixture
def demo_institution(db):
    from apps.institutions.models import Institution
    return Institution.objects.create(
        name='Demo University of Technology', code='DUT-TEST')


@pytest.fixture
def demo_dept(demo_institution):
    from apps.institutions.models import Faculty, Department
    fac = Faculty.objects.create(institution=demo_institution,
                                  name='Faculty of Engineering')
    return Department.objects.create(
        institution=demo_institution, faculty=fac, name='Computer Science')


class _InMemoryAdapter:
    """Adapter that reads directly from sms_data — no HTTP."""
    def fetch_students(self, params=None): return sms_data.STUDENTS
    def fetch_courses(self, params=None): return sms_data.COURSES
    def fetch_course_registrations(self, params=None): return sms_data.REGISTRATIONS
    def fetch_classrooms(self, params=None): return sms_data.CLASSROOMS
    def fetch_timetables(self, params=None): return sms_data.TIMETABLES
    def health_check(self): return True
    def push_attendance(self, d): return {'status': 'success', 'code': 201,
                                           'response': {'reference_id': 'T-001'}}


@pytest.mark.django_db
class TestAcademicDataSync:

    def test_sync_students_creates_records(self, demo_institution):
        from apps.integration.tasks import _sync_students
        created, updated = _sync_students(_InMemoryAdapter(), demo_institution)
        assert created == 30
        assert updated == 0

    def test_sync_students_idempotent(self, demo_institution):
        from apps.integration.tasks import _sync_students
        _sync_students(_InMemoryAdapter(), demo_institution)
        created, updated = _sync_students(_InMemoryAdapter(), demo_institution)
        assert created == 0
        assert updated == 30

    def test_sync_courses_creates_records(self, demo_institution):
        from apps.integration.tasks import _sync_courses
        created, updated = _sync_courses(_InMemoryAdapter(), demo_institution)
        assert created == len(sms_data.COURSES)
        assert updated == 0

    def test_sync_courses_idempotent(self, demo_institution):
        from apps.integration.tasks import _sync_courses
        _sync_courses(_InMemoryAdapter(), demo_institution)
        created, updated = _sync_courses(_InMemoryAdapter(), demo_institution)
        assert created == 0
        assert updated == len(sms_data.COURSES)

    def test_sync_registrations_links_students_to_courses(self, demo_institution):
        from apps.integration.tasks import (
            _sync_students, _sync_courses, _sync_registrations)
        _sync_students(_InMemoryAdapter(), demo_institution)
        _sync_courses(_InMemoryAdapter(), demo_institution)
        created, updated = _sync_registrations(_InMemoryAdapter(), demo_institution)
        # 30 students × 4 CS courses = 120
        assert created == 120

    def test_sync_registrations_idempotent(self, demo_institution):
        from apps.integration.tasks import (
            _sync_students, _sync_courses, _sync_registrations)
        _sync_students(_InMemoryAdapter(), demo_institution)
        _sync_courses(_InMemoryAdapter(), demo_institution)
        _sync_registrations(_InMemoryAdapter(), demo_institution)
        created, updated = _sync_registrations(_InMemoryAdapter(), demo_institution)
        assert created == 0


# ---------------------------------------------------------------------------
# 4. Attendance payload — spec §15 required fields
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestAttendancePayloadSpec:

    def test_payload_contains_spec_fields(self, session_fixture, student_fixture,
                                           course_fixture, institution):
        from apps.attendance.models import AttendanceRecord
        from apps.integration.tasks import sync_attendance_record
        from apps.integration.models import SMSConnection

        record = AttendanceRecord.objects.create(
            session=session_fixture,
            student=student_fixture,
            course=course_fixture,
            status='present',
            attended_seconds=3200.0,
            eligible_seconds=3600.0,
            attendance_percentage=88.9,
        )

        SMSConnection.objects.create(
            institution=institution,
            adapter_type='mock',
            name='Test Mock',
        )

        captured = {}

        def fake_push(payload):
            captured.update(payload)
            return {'status': 'success', 'code': 201,
                    'response': {'reference_id': 'MOCK-001'}}

        with patch('apps.integration.tasks.get_adapter_for_connection',
                   return_value=MagicMock(push_attendance=fake_push)):
            sync_attendance_record(str(record.id))

        required = ('institution_id', 'external_student_id', 'external_course_id',
                    'session_id', 'session_date', 'attendance_status',
                    'attendance_percentage', 'attended_seconds',
                    'eligible_seconds', 'facetrack_record_id', 'idempotency_key')
        for field in required:
            assert field in captured, f'Missing spec §15 field: {field}'

    def test_second_sync_same_record_idempotent(self, session_fixture,
                                                 student_fixture, course_fixture,
                                                 institution):
        """Calling sync twice for the same record should not create two log rows."""
        from apps.attendance.models import AttendanceRecord
        from apps.integration.tasks import sync_attendance_record
        from apps.integration.models import SMSConnection, SynchronizationLog

        record = AttendanceRecord.objects.create(
            session=session_fixture,
            student=student_fixture,
            course=course_fixture,
            status='present',
            attended_seconds=3200.0,
            eligible_seconds=3600.0,
            attendance_percentage=88.9,
        )
        SMSConnection.objects.create(
            institution=institution, adapter_type='mock', name='Test Mock 2')

        with patch('apps.integration.tasks.get_adapter_for_connection') as mf:
            mf.return_value.push_attendance.return_value = {
                'status': 'success', 'code': 201,
                'response': {'reference_id': 'MOCK-002'}}
            sync_attendance_record(str(record.id))
            sync_attendance_record(str(record.id))

        # get_or_create ensures only ONE SynchronizationLog row per record
        assert SynchronizationLog.objects.filter(
            attendance_record=record).count() == 1
