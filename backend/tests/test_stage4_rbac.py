"""
Stage 4 RBAC tests: permission flags, department scoping, lecturer scoping,
role matrix for the core endpoints and WebSocket session access.

These tests assert the *capability* model rather than role names: a user
passes a view when their effective flag (or role default) allows it.
"""
from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.attendance.models import AttendanceRecord
from apps.courses.models import Course
from apps.institutions.models import (Department, Faculty, Institution,
                                      InstitutionMembership)
from apps.sessions.models import AttendanceSession
from apps.students.models import Student
from apps.users.models import User


# ── fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def inst(db):
    return Institution.objects.create(name='RBAC Uni', code='RBACU', status='active')


@pytest.fixture
def other_inst(db):
    return Institution.objects.create(name='Other RBAC Uni', code='ORBAC', status='active')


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
        email=email, username=email.split('@')[0], password='testpass123',
        role=role, institution=institution, **extra)


def _member(user, institution, role=None, department=None):
    return InstitutionMembership.objects.create(
        user=user, institution=institution, role=role or user.role,
        department=department, is_default=True)


@pytest.fixture
def platform_admin(db):
    return User.objects.create_user(
        email='platform@rbac.test', username='rbacplatform',
        password='testpass123', role='super_admin')


@pytest.fixture
def school_admin(db, inst):
    u = _user('school_admin', inst, 'sa@rbacu.edu')
    _member(u, inst)
    return u


@pytest.fixture
def other_school_admin(db, other_inst):
    u = _user('school_admin', other_inst, 'sa@orbacu.edu')
    _member(u, other_inst)
    return u


@pytest.fixture
def dept_admin(db, inst, department):
    u = _user('department_admin', inst, 'da@rbacu.edu')
    _member(u, inst, department=department)
    return u


@pytest.fixture
def dept_admin_no_dept(db, inst):
    """A department_admin whose membership has no department → fails closed."""
    u = _user('department_admin', inst, 'da-nodept@rbacu.edu')
    _member(u, inst, department=None)
    return u


@pytest.fixture
def lecturer(db, inst):
    return _user('lecturer', inst, 'lec@rbacu.edu')


@pytest.fixture
def other_lecturer(db, inst):
    return _user('lecturer', inst, 'lec2@rbacu.edu')


@pytest.fixture
def tech_operator(db, inst):
    u = _user('technical_operator', inst, 'tech@rbacu.edu')
    _member(u, inst)
    return u


@pytest.fixture
def officer(db, inst):
    u = _user('attendance_officer', inst, 'officer@rbacu.edu')
    _member(u, inst)
    return u


@pytest.fixture
def student_user(db, inst):
    return _user('student', inst, 'stu@rbacu.edu')


@pytest.fixture
def cs_course(db, inst, department):
    return Course.objects.create(institution=inst, course_code='CS101',
                                 course_title='CS 101', department=department)


@pytest.fixture
def math_course(db, inst, other_department):
    return Course.objects.create(institution=inst, course_code='MA101',
                                 course_title='Math 101', department=other_department)


@pytest.fixture
def other_course(db, other_inst):
    return Course.objects.create(institution=other_inst, course_code='OTH101',
                                 course_title='Other 101')


def _session(course, lecturer, status='active'):
    now = timezone.now()
    return AttendanceSession.objects.create(
        institution=course.institution, course=course, lecturer=lecturer,
        session_date=now.date(), start_time=now,
        status=status, trigger_type='manual', total_registered=1)


@pytest.fixture
def cs_session(db, cs_course, lecturer):
    return _session(cs_course, lecturer)


@pytest.fixture
def math_session(db, math_course, other_lecturer):
    return _session(math_course, other_lecturer)


@pytest.fixture
def other_session(db, other_course, other_lecturer):
    return _session(other_course, other_lecturer)


@pytest.fixture
def cs_student(db, inst, department):
    return Student.objects.create(
        institution=inst, student_id='RBAC-001', first_name='Ada',
        last_name='Lovelace', department=department)


@pytest.fixture
def math_student(db, inst, other_department):
    return Student.objects.create(
        institution=inst, student_id='RBAC-002', first_name='Alan',
        last_name='Turing', department=other_department)


# ── permission flag model ───────────────────────────────────────────────────

@pytest.mark.django_db
class TestPermissionFlags:
    def test_role_defaults(self, school_admin, lecturer, tech_operator,
                           student_user, officer, dept_admin):
        # school admin has everything
        assert school_admin.has_flag('can_manage_staff')
        assert school_admin.has_flag('can_manage_compliance')
        assert school_admin.has_flag('can_manage_devices')
        # lecturer: sessions/verify/reports, not staff/devices/compliance
        assert lecturer.has_flag('can_start_sessions')
        assert lecturer.has_flag('can_verify_attendance')
        assert lecturer.has_flag('can_view_reports')
        assert not lecturer.has_flag('can_manage_staff')
        assert not lecturer.has_flag('can_manage_devices')
        assert not lecturer.has_flag('can_manage_compliance')
        assert not lecturer.has_flag('can_override_attendance')
        # attendance officer can override
        assert officer.has_flag('can_override_attendance')
        # technical operator: devices/integrations/compliance, no staff
        assert tech_operator.has_flag('can_manage_devices')
        assert tech_operator.has_flag('can_manage_integrations')
        assert tech_operator.has_flag('can_manage_compliance')
        assert not tech_operator.has_flag('can_manage_staff')
        assert not tech_operator.has_flag('can_start_sessions')
        # student: nothing
        assert not any(student_user.permission_map().values())
        # department admin: admin-like minus devices/integrations
        assert dept_admin.has_flag('can_manage_staff')
        assert dept_admin.has_flag('can_override_attendance')
        assert not dept_admin.has_flag('can_manage_devices')

    def test_explicit_flag_overrides_role_default(self, lecturer):
        lecturer.can_start_sessions = False
        lecturer.save(update_fields=['can_start_sessions'])
        assert lecturer.effective_can_start_sessions is False
        lecturer.can_manage_staff = True
        lecturer.save(update_fields=['can_manage_staff'])
        assert lecturer.effective_can_manage_staff is True

    def test_permission_map_returned_by_me_endpoint(self, api, lecturer):
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/users/me/')
        assert r.status_code == 200
        perms = r.json()['data']['permissions']
        assert perms['can_start_sessions'] is True
        assert perms['can_manage_staff'] is False


# ── department scoping ──────────────────────────────────────────────────────

@pytest.mark.django_db
class TestDepartmentScoping:
    def test_dept_admin_sees_only_own_department_courses(self, api, dept_admin,
                                                         cs_course, math_course):
        api.force_authenticate(user=dept_admin)
        r = api.get('/api/v1/courses/')
        assert r.status_code == 200
        codes = [c['course_code'] for c in r.json()['data']['results']]
        assert codes == ['CS101']

    def test_dept_admin_sees_only_own_department_students(self, api, dept_admin,
                                                          cs_student, math_student):
        api.force_authenticate(user=dept_admin)
        r = api.get('/api/v1/students/')
        assert r.status_code == 200
        ids = [s['student_id'] for s in r.json()['data']['results']]
        assert ids == ['RBAC-001']

    def test_dept_admin_sees_only_own_department_sessions(self, api, dept_admin,
                                                          cs_session, math_session):
        api.force_authenticate(user=dept_admin)
        r = api.get('/api/v1/sessions/')
        assert r.status_code == 200
        ids = [str(s['id']) for s in r.json()['data']['results']]
        assert ids == [str(cs_session.id)]

    def test_dept_admin_without_department_fails_closed(self, api, dept_admin_no_dept,
                                                        cs_course):
        api.force_authenticate(user=dept_admin_no_dept)
        r = api.get('/api/v1/courses/')
        assert r.status_code == 200
        assert r.json()['data']['results'] == []

    def test_school_admin_sees_whole_institution(self, api, school_admin,
                                                 cs_course, math_course):
        api.force_authenticate(user=school_admin)
        r = api.get('/api/v1/courses/')
        codes = sorted(c['course_code'] for c in r.json()['data']['results'])
        assert codes == ['CS101', 'MA101']

    def test_dept_admin_cannot_override_other_department_record(self, api, dept_admin,
                                                                math_session, math_student):
        rec = AttendanceRecord.objects.create(
            session=math_session, student=math_student, course=math_session.course,
            status='absent', attended_seconds=0, eligible_seconds=3600,
            attendance_percentage=0)
        api.force_authenticate(user=dept_admin)
        r = api.post(f'/api/v1/attendance/records/{rec.id}/override/',
                     {'new_status': 'present', 'reason': 'cross-department attempt'})
        assert r.status_code == 404


# ── lecturer assigned-course scoping ────────────────────────────────────────

@pytest.mark.django_db
class TestLecturerScoping:
    def test_lecturer_sees_only_assigned_sessions(self, api, lecturer,
                                                  cs_session, math_session):
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/sessions/')
        assert r.status_code == 200
        ids = [str(s['id']) for s in r.json()['data']['results']]
        assert ids == [str(cs_session.id)]

    def test_lecturer_cannot_start_session_on_unassigned_course(self, api, lecturer,
                                                                math_course):
        api.force_authenticate(user=lecturer)
        r = api.post('/api/v1/sessions/', {
            'course': str(math_course.id),
            'session_date': str(date.today()),
            'start_time': timezone.now().isoformat(),
            'trigger_type': 'manual',
        }, format='json')
        # The API either 403s or 404s — never succeeds for an unassigned course
        assert r.status_code in (400, 403, 404)

    def test_lecturer_sees_only_assigned_courses(self, api, lecturer,
                                                 cs_session, math_course):
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/courses/')
        assert r.status_code == 200
        codes = [c['course_code'] for c in r.json()['data']['results']]
        assert 'CS101' in codes
        assert 'MA101' not in codes

    def test_lecturer_cannot_stop_other_lecturers_session(self, api, lecturer,
                                                          math_session):
        api.force_authenticate(user=lecturer)
        r = api.post(f'/api/v1/sessions/{math_session.id}/stop/')
        assert r.status_code == 404

    def test_lecturer_cannot_override_attendance(self, api, lecturer, cs_session,
                                                 cs_student):
        rec = AttendanceRecord.objects.create(
            session=cs_session, student=cs_student, course=cs_session.course,
            status='absent', attended_seconds=0, eligible_seconds=3600,
            attendance_percentage=0)
        api.force_authenticate(user=lecturer)
        r = api.post(f'/api/v1/attendance/records/{rec.id}/override/',
                     {'new_status': 'present', 'reason': 'lecturer override attempt'})
        assert r.status_code == 403

    def test_lecturer_can_see_pending_verification_queue(self, api, lecturer, cs_session):
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/attendance/pending-verification/')
        assert r.status_code == 200


# ── role matrix: sessions ───────────────────────────────────────────────────

@pytest.mark.django_db
class TestSessionRoleMatrix:
    def test_student_cannot_list_sessions(self, api, student_user):
        api.force_authenticate(user=student_user)
        r = api.get('/api/v1/sessions/')
        assert r.status_code == 403

    def test_student_cannot_start_session(self, api, student_user, cs_course):
        api.force_authenticate(user=student_user)
        r = api.post('/api/v1/sessions/', {
            'course': str(cs_course.id),
            'session_date': str(date.today()),
            'start_time': timezone.now().isoformat(),
        }, format='json')
        assert r.status_code == 403

    def test_tech_operator_cannot_start_session(self, api, tech_operator, cs_course):
        api.force_authenticate(user=tech_operator)
        r = api.post('/api/v1/sessions/', {
            'course': str(cs_course.id),
            'session_date': str(date.today()),
            'start_time': timezone.now().isoformat(),
        }, format='json')
        assert r.status_code == 403

    def test_flag_revocation_blocks_session_start(self, api, lecturer, cs_course):
        lecturer.can_start_sessions = False
        lecturer.save(update_fields=['can_start_sessions'])
        api.force_authenticate(user=lecturer)
        r = api.post('/api/v1/sessions/', {
            'course': str(cs_course.id),
            'session_date': str(date.today()),
            'start_time': timezone.now().isoformat(),
        }, format='json')
        assert r.status_code == 403

    def test_officer_can_view_sessions_in_institution(self, api, officer, cs_session):
        api.force_authenticate(user=officer)
        r = api.get('/api/v1/sessions/')
        assert r.status_code == 200


# ── role matrix: devices / integrations / staff / compliance ───────────────

@pytest.mark.django_db
class TestDeviceIntegrationStaffCompliance:
    def test_tech_operator_can_manage_cameras(self, api, tech_operator):
        api.force_authenticate(user=tech_operator)
        r = api.get('/api/v1/cameras/')
        assert r.status_code == 200

    def test_lecturer_cannot_manage_cameras(self, api, lecturer):
        api.force_authenticate(user=lecturer)
        r = api.post('/api/v1/cameras/', {
            'name': 'Cam X', 'location': 'Room 1',
            'source_type': 'rtsp', 'stream_url': 'rtsp://x',
        }, format='json')
        assert r.status_code == 403

    def test_tech_operator_can_list_integrations(self, api, tech_operator):
        api.force_authenticate(user=tech_operator)
        r = api.get('/api/v1/integration/connections/')
        assert r.status_code == 200

    def test_lecturer_cannot_manage_integrations(self, api, lecturer):
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/integration/connections/')
        assert r.status_code == 403

    def test_lecturer_cannot_manage_staff(self, api, lecturer):
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/users/')
        assert r.status_code == 403

    def test_tech_operator_cannot_manage_staff(self, api, tech_operator):
        api.force_authenticate(user=tech_operator)
        r = api.get('/api/v1/users/')
        assert r.status_code == 403

    def test_school_admin_can_manage_staff(self, api, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.get('/api/v1/users/')
        assert r.status_code == 200

    def test_student_cannot_read_audit_logs(self, api, student_user):
        api.force_authenticate(user=student_user)
        r = api.get('/api/v1/admin-monitor/audit-logs/')
        assert r.status_code == 403

    def test_tech_operator_can_read_compliance_audit_logs(self, api, tech_operator):
        api.force_authenticate(user=tech_operator)
        r = api.get('/api/v1/admin-monitor/audit-logs/')
        assert r.status_code == 200

    def test_lecturer_cannot_read_compliance_audit_logs(self, api, lecturer):
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/admin-monitor/audit-logs/')
        assert r.status_code == 403


# ── role matrix: reports ────────────────────────────────────────────────────

@pytest.mark.django_db
class TestReportRoleMatrix:
    def test_lecturer_can_view_reports(self, api, lecturer):
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/reporting/analytics/')
        assert r.status_code == 200

    def test_tech_operator_cannot_view_reports(self, api, tech_operator):
        api.force_authenticate(user=tech_operator)
        r = api.get('/api/v1/reporting/analytics/')
        assert r.status_code == 403

    def test_student_cannot_view_reports(self, api, student_user):
        api.force_authenticate(user=student_user)
        r = api.get('/api/v1/reporting/analytics/')
        assert r.status_code == 403

    def test_revoked_report_flag_blocks_access(self, api, lecturer):
        lecturer.can_view_reports = False
        lecturer.save(update_fields=['can_view_reports'])
        api.force_authenticate(user=lecturer)
        r = api.get('/api/v1/reporting/analytics/')
        assert r.status_code == 403


# ── cross-tenant isolation with new scoping ─────────────────────────────────

@pytest.mark.django_db
class TestCrossTenantIsolation:
    def test_other_institution_admin_sees_no_sessions(self, api, other_school_admin,
                                                      cs_session):
        api.force_authenticate(user=other_school_admin)
        r = api.get('/api/v1/sessions/')
        assert r.status_code == 200
        assert r.json()['data']['results'] == []

    def test_other_institution_admin_cannot_view_course(self, api, other_school_admin,
                                                        cs_course):
        api.force_authenticate(user=other_school_admin)
        r = api.get(f'/api/v1/courses/{cs_course.id}/')
        assert r.status_code in (403, 404)

    def test_dept_admin_cannot_see_other_department_course(self, api, dept_admin,
                                                           math_course):
        api.force_authenticate(user=dept_admin)
        r = api.get(f'/api/v1/courses/{math_course.id}/')
        assert r.status_code in (403, 404)


# ── websocket session access ────────────────────────────────────────────────

@pytest.mark.django_db
class TestSessionConsumerAccess:
    """The live session dashboard consumer only admits staff who may see the
    session: super_admin, same-institution admins/officers, the session's own
    lecturer. Students, technical operators and other-tenant staff are denied.
    """

    def _consumer(self):
        from apps.sessions.consumers import AttendanceSessionConsumer
        return AttendanceSessionConsumer()

    def test_super_admin_allowed(self, platform_admin, cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), platform_admin, cs_session.id) is True

    def test_school_admin_same_institution_allowed(self, school_admin, cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), school_admin, cs_session.id) is True

    def test_other_institution_admin_denied(self, other_school_admin, cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), other_school_admin, cs_session.id) is False

    def test_session_lecturer_allowed(self, lecturer, cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), lecturer, cs_session.id) is True

    def test_other_lecturer_denied(self, other_lecturer, cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), other_lecturer, cs_session.id) is False

    def test_department_admin_own_department_allowed(self, dept_admin, cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), dept_admin, cs_session.id) is True

    def test_department_admin_other_department_denied(self, dept_admin, math_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), dept_admin, math_session.id) is False

    def test_department_admin_without_department_denied(self, dept_admin_no_dept,
                                                        cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), dept_admin_no_dept, cs_session.id) is False

    def test_attendance_officer_same_institution_allowed(self, officer, cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), officer, cs_session.id) is True

    def test_student_denied(self, student_user, cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), student_user, cs_session.id) is False

    def test_technical_operator_denied(self, tech_operator, cs_session):
        assert self._consumer()._check_session_access.__wrapped__(
            self._consumer(), tech_operator, cs_session.id) is False
