"""
Completion tests for the 9 audit partials (Phase: partials-first).

Covers: pause/resume endpoints, weekly trend + department scoping,
ESP email backend, CSV adapter + CSV file API, heartbeat telemetry,
approval notifications, platform backup visibility, record_backup.
"""
import io
import json
import urllib.error

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def dept_admin_user(db, institution, department):
    from apps.institutions.models import InstitutionMembership
    from apps.users.models import User
    user = User.objects.create_user(
        email='dept.admin@test.edu', username='dept_admin',
        password='x', role='department_admin', institution=institution)
    InstitutionMembership.objects.create(
        user=user, institution=institution, role='department_admin',
        department=department, is_default=True)
    return user


@pytest.fixture
def dept_admin_api(dept_admin_user):
    client = APIClient()
    client.force_authenticate(user=dept_admin_user)
    return client


@pytest.fixture
def school_admin_api(db, institution):
    from apps.users.models import User
    user = User.objects.create_user(
        email='school.admin@test.edu', username='school_admin',
        password='x', role='school_admin', institution=institution)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def platform_api(db):
    from apps.users.models import User
    user = User.objects.create_user(
        email='platform@test.edu', username='platform_admin',
        password='x', role='super_admin')
    client = APIClient()
    client.force_authenticate(user=user)
    return client


# ---------------------------------------------------------------------------
# #5 — Pause / resume
# ---------------------------------------------------------------------------

def _make_startable_session(institution, department, lecturer, classroom):
    from datetime import timedelta
    from apps.courses.models import Course
    from apps.sessions.models import AttendanceSession
    course = Course.objects.create(
        institution=institution, course_code='PAU101',
        course_title='Pause Test', department=department, credits=2)
    now = timezone.now()
    return AttendanceSession.objects.create(
        institution=institution, course=course, lecturer=lecturer,
        classroom=classroom, session_date=now.date(),
        start_time=now, end_time=now + timedelta(hours=1),
        status='active', trigger_type='manual')


@pytest.mark.django_db
class TestPauseResume:

    def test_pause_then_resume(self, school_admin_api, institution,
                               department, lecturer_fixture):
        from apps.sessions.models import Classroom
        classroom = Classroom.objects.create(institution=institution,
                                             code='PAU-1')
        session = _make_startable_session(institution, department,
                                          lecturer_fixture, classroom)
        r = school_admin_api.post(f'/api/v1/sessions/{session.id}/pause/')
        assert r.status_code == 200, r.content
        assert r.data['status'] == 'paused'

        r = school_admin_api.post(f'/api/v1/sessions/{session.id}/resume/')
        assert r.status_code == 200, r.content
        assert r.data['status'] == 'active'

    def test_pause_rejects_non_active(self, school_admin_api, institution,
                                      department, lecturer_fixture):
        from apps.sessions.models import Classroom
        classroom = Classroom.objects.create(institution=institution,
                                             code='PAU-2')
        session = _make_startable_session(institution, department,
                                          lecturer_fixture, classroom)
        session.status = 'closed'
        session.save()
        r = school_admin_api.post(f'/api/v1/sessions/{session.id}/pause/')
        assert r.status_code == 400

    def test_resume_rejects_non_paused(self, school_admin_api, institution,
                                       department, lecturer_fixture):
        from apps.sessions.models import Classroom
        classroom = Classroom.objects.create(institution=institution,
                                             code='PAU-3')
        session = _make_startable_session(institution, department,
                                          lecturer_fixture, classroom)
        r = school_admin_api.post(f'/api/v1/sessions/{session.id}/resume/')
        assert r.status_code == 400

    def test_pause_requires_permission(self, institution, department,
                                       lecturer_fixture):
        from apps.sessions.models import Classroom
        from apps.users.models import User
        student_user = User.objects.create_user(
            email='stud@test.edu', username='stud1', password='x',
            role='student', institution=institution)
        client = APIClient()
        client.force_authenticate(user=student_user)
        classroom = Classroom.objects.create(institution=institution,
                                             code='PAU-4')
        session = _make_startable_session(institution, department,
                                          lecturer_fixture, classroom)
        r = client.post(f'/api/v1/sessions/{session.id}/pause/')
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# #8 + #9 — Weekly trend and department scoping
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestWeeklyTrendAndScope:

    def _seed(self, institution, department, faculty, lecturer_fixture,
              course_code='TRD101', pct=80.0, offset_days=1):
        from datetime import timedelta
        from apps.courses.models import Course, CourseRegistration
        from apps.sessions.models import AttendanceSession, Classroom
        from apps.attendance.models import AttendanceRecord
        from apps.students.models import Student
        course = Course.objects.create(
            institution=institution, course_code=course_code,
            course_title='Trend', department=department, credits=2)
        student = Student.objects.create(
            institution=institution, student_id=f'{course_code}-S1',
            first_name='A', last_name='B', email=f'{course_code}@t.edu',
            department=department)
        CourseRegistration.objects.create(
            institution=institution, student=student, course=course,
            semester='S1', academic_year='2024/25')
        classroom = Classroom.objects.create(
            institution=institution, code=f'{course_code}-R')
        start = timezone.now() - timedelta(days=offset_days)
        session = AttendanceSession.objects.create(
            institution=institution, course=course, lecturer=lecturer_fixture,
            classroom=classroom, session_date=start.date(),
            start_time=start, end_time=start + timedelta(hours=1),
            status='finalized', trigger_type='manual')
        AttendanceRecord.objects.create(
            session=session, student=student, course=course,
            status='present', attended_seconds=3600.0,
            eligible_seconds=3600.0, attendance_percentage=pct)
        return course

    def test_trend_shape(self, school_admin_api, institution, department,
                         faculty, lecturer_fixture):
        self._seed(institution, department, faculty, lecturer_fixture)
        r = school_admin_api.get('/api/v1/reporting/trends/weekly/',
                                 {'weeks': 4})
        assert r.status_code == 200, r.content
        assert r.data['weeks'] == 4
        assert len(r.data['trend']) == 4
        row = r.data['trend'][0]
        assert {'week_start', 'week_label', 'sessions', 'present',
                'total', 'attendance_pct'} <= set(row)
        assert r.data['scope']['department_id'] is None

    def test_dept_admin_sees_own_scope(self, dept_admin_api, institution,
                                       department, faculty, lecturer_fixture):
        from apps.institutions.models import Department
        other = Department.objects.create(
            institution=institution, faculty=faculty, name='Other Dept')
        self._seed(institution, department, faculty, lecturer_fixture,
                   course_code='OWN101')
        self._seed(institution, other, faculty, lecturer_fixture,
                   course_code='OTH101')

        r = dept_admin_api.get('/api/v1/reporting/analytics/')
        assert r.status_code == 200, r.content
        assert r.data['total_courses'] == 1
        assert r.data['scope']['department_name'] == department.name

        r = dept_admin_api.get('/api/v1/reporting/trends/weekly/')
        assert r.status_code == 200, r.content
        assert r.data['scope']['department_id'] == str(department.id)
        totals = sum(w['total'] for w in r.data['trend'])
        assert totals == 1  # only the own-department record

    def test_users_me_exposes_department(self, dept_admin_api, department):
        r = dept_admin_api.get('/api/v1/users/me/')
        assert r.status_code == 200, r.content
        assert r.data['department_id'] == str(department.id)
        assert r.data['department_name'] == department.name


# ---------------------------------------------------------------------------
# #1 — ESP email backend
# ---------------------------------------------------------------------------

class _FakeHTTPResponse:
    status = 202

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.mark.django_db
class TestESPEmailBackend:

    def _send(self, monkeypatch, provider):
        from facetrack.email_backend import ESPEmailBackend
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured['url'] = request.full_url
            captured['headers'] = dict(request.header_items())
            captured['payload'] = json.loads(request.data.decode('utf-8'))
            captured['timeout'] = timeout
            return _FakeHTTPResponse()

        monkeypatch.setattr('urllib.request.urlopen', fake_urlopen)
        with override_settings(
                FACETRACK_EMAIL_PROVIDER=provider,
                FACETRACK_EMAIL_API_KEY='test-key-123',
                EMAIL_TIMEOUT=30,
                DEFAULT_FROM_EMAIL='noreply@test.edu'):
            message = mail.EmailMultiAlternatives(
                subject='Hello', body='plain body',
                from_email='noreply@test.edu', to=['a@test.edu'])
            message.attach_alternative('<p>plain body</p>', 'text/html')
            sent = ESPEmailBackend().send_messages([message])
        assert sent == 1
        return captured

    def test_resend_payload(self, monkeypatch):
        captured = self._send(monkeypatch, 'resend')
        assert captured['url'] == 'https://api.resend.com/emails'
        assert captured['payload']['subject'] == 'Hello'
        assert captured['payload']['to'] == ['a@test.edu']
        assert captured['payload']['html'] == '<p>plain body</p>'
        assert 'test-key-123' not in json.dumps(captured['payload'])

    def test_user_agent_identifies_facetrack(self, monkeypatch):
        # Cloudflare 403s (error 1010) urllib's default bot signature.
        for provider in ('resend', 'brevo'):
            captured = self._send(monkeypatch, provider)
            lowered = {k.lower(): v for k, v in captured['headers'].items()}
            assert lowered.get('user-agent', '').startswith('FaceTrack/'), provider
            assert 'Python-urllib' not in lowered.get('user-agent', ''), provider

    def test_brevo_payload(self, monkeypatch):
        captured = self._send(monkeypatch, 'brevo')
        assert captured['url'] == 'https://api.brevo.com/v3/smtp/email'
        assert captured['payload']['to'] == [{'email': 'a@test.edu'}]
        assert captured['payload']['htmlContent'] == '<p>plain body</p>'

    def test_missing_key_raises(self):
        from facetrack.email_backend import ESPEmailBackend
        with override_settings(FACETRACK_EMAIL_PROVIDER='resend',
                               FACETRACK_EMAIL_API_KEY=''):
            message = mail.EmailMessage(
                subject='x', body='y',
                from_email='noreply@test.edu', to=['a@test.edu'])
            with pytest.raises(ValueError):
                ESPEmailBackend(fail_silently=False).send_messages([message])

    def test_http_error_does_not_log_key(self, monkeypatch, caplog):
        import logging
        from facetrack.email_backend import ESPEmailBackend

        def boom(request, timeout=None):
            raise urllib.error.HTTPError(
                request.full_url, 401, 'Unauthorized', {}, io.BytesIO(b''))

        monkeypatch.setattr('urllib.request.urlopen', boom)
        with override_settings(
                FACETRACK_EMAIL_PROVIDER='resend',
                FACETRACK_EMAIL_API_KEY='super-secret-key',
                DEFAULT_FROM_EMAIL='noreply@test.edu'):
            message = mail.EmailMessage(
                subject='x', body='y',
                from_email='noreply@test.edu', to=['a@test.edu'])
            with caplog.at_level(logging.ERROR, logger='facetrack'):
                sent = ESPEmailBackend(fail_silently=True).send_messages([message])
        assert sent == 0
        assert 'super-secret-key' not in caplog.text

    def test_http_error_logs_redacted_body(self, monkeypatch):
        from unittest import mock
        from facetrack.email_backend import ESPEmailBackend

        def boom(request, timeout=None):
            raise urllib.error.HTTPError(
                request.full_url, 403, 'Forbidden', {},
                io.BytesIO(b'{"message":"Domain not verified",'
                           b'"key":"super-secret-key"}'))

        monkeypatch.setattr('urllib.request.urlopen', boom)
        with override_settings(
                FACETRACK_EMAIL_PROVIDER='resend',
                FACETRACK_EMAIL_API_KEY='super-secret-key',
                DEFAULT_FROM_EMAIL='noreply@test.edu'):
            message = mail.EmailMessage(
                subject='x', body='y',
                from_email='noreply@test.edu', to=['a@test.edu'])
            with mock.patch('facetrack.email_backend.logger') as log:
                sent = ESPEmailBackend(fail_silently=True).send_messages([message])
        assert sent == 0
        logged = ' '.join(str(c) for c in log.error.call_args[0])
        assert 'HTTP %s' in logged and '403' in logged
        assert 'Domain not verified' in logged
        assert 'super-secret-key' not in logged
        assert '[REDACTED]' in logged


# ---------------------------------------------------------------------------
# #2 — CSV adapter + CSV file API
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCSVAdapter:

    def _connection(self, institution):
        from apps.integration.models import SMSConnection
        return SMSConnection.objects.create(
            institution=institution, name='CSV School',
            adapter_type='csv', base_url='')

    def test_upload_validate_list_delete(self, school_admin_api, institution):
        conn = self._connection(institution)
        csv_bytes = b'student_id,first_name,last_name,email\nS1,A,B,a@t.edu\nS2,C,D,c@t.edu\n'
        upload = SimpleUploadedFile('students.csv', csv_bytes,
                                    content_type='text/csv')
        r = school_admin_api.post(
            f'/api/v1/integration/connections/{conn.id}/csv-files/',
            {'entity': 'students', 'file': upload}, format='multipart')
        assert r.status_code == 201, r.content
        assert r.data['row_count'] == 2
        assert r.data['headers'] == ['student_id', 'first_name',
                                     'last_name', 'email']
        file_id = r.data['id']

        r = school_admin_api.get(
            f'/api/v1/integration/connections/{conn.id}/csv-files/')
        assert r.status_code == 200
        assert r.data['count'] == 1

        from apps.integration.adapter import get_adapter_for_connection
        adapter = get_adapter_for_connection(conn)
        rows = adapter.fetch_students()
        assert len(rows) == 2
        assert rows[0]['student_id'] == 'S1'

        r = school_admin_api.delete(
            f'/api/v1/integration/connections/{conn.id}/csv-files/{file_id}/')
        assert r.status_code == 204

    def test_rejects_non_csv(self, school_admin_api, institution):
        conn = self._connection(institution)
        upload = SimpleUploadedFile('students.txt', b'nope',
                                    content_type='text/plain')
        r = school_admin_api.post(
            f'/api/v1/integration/connections/{conn.id}/csv-files/',
            {'entity': 'students', 'file': upload}, format='multipart')
        assert r.status_code == 400

    def test_rejects_non_csv_connection(self, school_admin_api, institution):
        from apps.integration.models import SMSConnection
        conn = SMSConnection.objects.create(
            institution=institution, name='REST School',
            adapter_type='rest', base_url='https://x')
        upload = SimpleUploadedFile('students.csv', b'a,b\n1,2',
                                    content_type='text/csv')
        r = school_admin_api.post(
            f'/api/v1/integration/connections/{conn.id}/csv-files/',
            {'entity': 'students', 'file': upload}, format='multipart')
        assert r.status_code == 400

    def test_health_check_requires_files(self, institution):
        from apps.integration.adapter import get_adapter_for_connection
        conn = self._connection(institution)
        adapter = get_adapter_for_connection(conn)
        assert adapter.health_check() is False
        assert 'No CSV files' in (adapter.last_error or '')
        assert adapter.push_attendance({})['status'] == 'skipped'


# ---------------------------------------------------------------------------
# #6 — Heartbeat telemetry
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestHeartbeatTelemetry:

    def test_heartbeat_stores_telemetry(self, institution):
        from django.test import Client
        from apps.cameras.models import CameraSource
        camera = CameraSource.objects.create(
            institution=institution, name='Tele Cam',
            source_type='webcam', connection_string='0')
        key = camera.issue_api_key()
        client = Client()
        r = client.post(
            f'/api/v1/cameras/{camera.id}/heartbeat/',
            data=json.dumps({'frames_per_minute': 28,
                             'agent_version': '1.1.0'}),
            content_type='application/json',
            HTTP_X_CAMERA_KEY=key)
        assert r.status_code == 200, r.content
        camera.refresh_from_db()
        assert camera.frames_per_minute == 28
        assert camera.agent_version == '1.1.0'

    def test_heartbeat_clamps_bad_values(self, institution):
        from django.test import Client
        from apps.cameras.models import CameraSource
        camera = CameraSource.objects.create(
            institution=institution, name='Clamp Cam',
            source_type='webcam', connection_string='0')
        key = camera.issue_api_key()
        client = Client()
        r = client.post(
            f'/api/v1/cameras/{camera.id}/heartbeat/',
            data=json.dumps({'frames_per_minute': 'not-a-number'}),
            content_type='application/json',
            HTTP_X_CAMERA_KEY=key)
        assert r.status_code == 200, r.content
        camera.refresh_from_db()
        assert camera.frames_per_minute == 0


# ---------------------------------------------------------------------------
# #3 — Approval notifications
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestApprovalNotifications:

    def _record(self, institution, department, faculty, lecturer_fixture):
        from datetime import timedelta
        from apps.attendance.models import AttendanceRecord
        from apps.courses.models import Course, CourseRegistration
        from apps.sessions.models import AttendanceSession, Classroom
        from apps.students.models import Student
        from apps.users.models import User
        course = Course.objects.create(
            institution=institution, course_code='APR101',
            course_title='Approval', department=department, credits=2)
        student_user = User.objects.create_user(
            email='aprstud@t.edu', username='aprstud', password='x',
            role='student', institution=institution)
        student = Student.objects.create(
            institution=institution, student_id='APR-S1',
            first_name='A', last_name='B', email='aprstud@t.edu',
            department=department, user=student_user)
        CourseRegistration.objects.create(
            institution=institution, student=student, course=course,
            semester='S1', academic_year='2024/25')
        classroom = Classroom.objects.create(institution=institution,
                                             code='APR-R')
        start = timezone.now() - timedelta(days=1)
        session = AttendanceSession.objects.create(
            institution=institution, course=course, lecturer=lecturer_fixture,
            classroom=classroom, session_date=start.date(),
            start_time=start, end_time=start + timedelta(hours=1),
            status='finalized', trigger_type='manual')
        return AttendanceRecord.objects.create(
            session=session, student=student, course=course,
            status='absent', attended_seconds=0.0,
            eligible_seconds=3600.0, attendance_percentage=0.0)

    def test_approve_sends_student_notification(
            self, institution, department, faculty, lecturer_fixture):
        from apps.attendance.services import AttendanceService
        from apps.notifications.models import Notification
        record = self._record(institution, department, faculty,
                              lecturer_fixture)
        AttendanceService.approve_record(record, lecturer_fixture)
        assert Notification.objects.filter(
            recipient=record.student.user,
            notification_type='attendance_approved').exists()

    def test_reject_sends_student_notification(
            self, institution, department, faculty, lecturer_fixture):
        from apps.attendance.services import AttendanceService
        from apps.notifications.models import Notification
        record = self._record(institution, department, faculty,
                              lecturer_fixture)
        AttendanceService.reject_record(record, lecturer_fixture,
                                        reason='No evidence provided')
        notif = Notification.objects.filter(
            recipient=record.student.user,
            notification_type='attendance_rejected').first()
        assert notif is not None
        assert 'No evidence provided' in (notif.message or '')


# ---------------------------------------------------------------------------
# #7 — Backup visibility + record_backup
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestBackupVisibility:

    def test_platform_health_warns_without_backups(self, platform_api):
        r = platform_api.get('/api/v1/platform/health/')
        assert r.status_code == 200, r.content
        backups = r.data['services']['backups']
        assert backups['status'] == 'warning'
        assert r.data['status'] == 'degraded'

    def test_record_backup_clears_warning(self, platform_api):
        out = io.StringIO()
        call_command('record_backup', '--scope', 'full',
                     '--location', '/backups/nightly', stdout=out)
        r = platform_api.get('/api/v1/platform/health/')
        assert r.status_code == 200, r.content
        backups = r.data['services']['backups']
        assert backups['status'] == 'ok'
        assert backups['scope'] == 'full'
        assert backups['age_hours'] < 1
