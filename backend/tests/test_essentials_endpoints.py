"""
Tests for the 2 documented-but-missing endpoints (essentials batch):
POST /api/v1/integration/sync-timetables/ and
GET /api/v1/admin-monitor/active-classrooms/.
"""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient


@pytest.fixture
def school_admin_api(db, institution):
    from apps.users.models import User
    user = User.objects.create_user(
        email='ess.admin@test.edu', username='ess_admin',
        password='x', role='school_admin', institution=institution)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class _StubAdapter:
    def __init__(self, rows):
        self._rows = rows

    def fetch_timetables(self, params=None):
        return self._rows


@pytest.mark.django_db
class TestSyncTimetables:

    def test_endpoint_queues_and_returns_202(self, school_admin_api):
        r = school_admin_api.post('/api/v1/integration/sync-timetables/')
        assert r.status_code == 202, r.content
        assert r.data['status'] == 'queued'
        assert r.data['task_id']

    def test_endpoint_requires_permission(self, institution):
        from apps.users.models import User
        student_user = User.objects.create_user(
            email='ess.stud@test.edu', username='ess_stud', password='x',
            role='student', institution=institution)
        client = APIClient()
        client.force_authenticate(user=student_user)
        r = client.post('/api/v1/integration/sync-timetables/')
        assert r.status_code == 403

    def test_task_creates_updates_and_skips(self, monkeypatch, institution,
                                            department, lecturer_fixture):
        from apps.courses.models import Course
        from apps.integration.tasks import sync_timetables_from_school
        from apps.sessions.models import Classroom
        from apps.timetables.models import Timetable

        course = Course.objects.create(
            institution=institution, course_code='ESS101',
            course_title='Essentials', department=department, credits=2,
            external_id='ext-course-1')
        Classroom.objects.create(institution=institution, code='ESS-R1')
        lecturer_fixture.email = 'ess.lect@test.edu'
        lecturer_fixture.save()

        rows = [
            {'id': 'ext-tt-1', 'course_id': 'ext-course-1',
             'lecturer_email': 'ess.lect@test.edu',
             'classroom_code': 'ESS-R1', 'day_of_week': 'monday',
             'start_time': '09:00', 'end_time': '11:00',
             'semester': 'S1', 'academic_year': '2024/25'},
            # Unresolvable course → skipped, never garbage-created.
            {'id': 'ext-tt-2', 'course_id': 'no-such-course',
             'lecturer_email': 'ess.lect@test.edu',
             'day_of_week': 'tuesday', 'start_time': '09:00',
             'end_time': '11:00', 'semester': 'S1',
             'academic_year': '2024/25'},
            # Bad time range → skipped.
            {'id': 'ext-tt-3', 'course_id': 'ext-course-1',
             'lecturer_email': 'ess.lect@test.edu',
             'day_of_week': 'wednesday', 'start_time': '11:00',
             'end_time': '09:00', 'semester': 'S1',
             'academic_year': '2024/25'},
        ]
        # tasks.py imports get_school_adapter lazily inside the task body,
        # so the adapter module attribute is the correct patch target.
        monkeypatch.setattr(
            'apps.integration.adapter.get_school_adapter',
            lambda: _StubAdapter(rows))

        result = sync_timetables_from_school.run()
        assert result == {'created': 1, 'updated': 0, 'skipped': 2}
        tt = Timetable.objects.get(external_id='ext-tt-1')
        assert tt.course == course
        assert tt.lecturer == lecturer_fixture
        assert tt.classroom.code == 'ESS-R1'

        # Second run is idempotent (update, not duplicate).
        result = sync_timetables_from_school.run()
        assert result == {'created': 0, 'updated': 1, 'skipped': 2}
        assert Timetable.objects.filter(external_id='ext-tt-1').count() == 1

    def test_task_matches_natural_key_without_external_id(
            self, monkeypatch, institution, department, lecturer_fixture):
        from apps.courses.models import Course
        from apps.integration.tasks import sync_timetables_from_school
        from apps.timetables.models import Timetable

        Course.objects.create(
            institution=institution, course_code='ESS102',
            course_title='Natural Key', department=department, credits=2)
        lecturer_fixture.email = 'ess.lect2@test.edu'
        lecturer_fixture.save()
        row = {'course_code': 'ESS102',
               'lecturer_email': 'ess.lect2@test.edu',
               'day_of_week': 'thursday', 'start_time': '10:00',
               'end_time': '12:00', 'semester': 'S2',
               'academic_year': '2024/25'}
        monkeypatch.setattr(
            'apps.integration.adapter.get_school_adapter',
            lambda: _StubAdapter([row]))

        assert sync_timetables_from_school.run()['created'] == 1
        assert sync_timetables_from_school.run()['updated'] == 1
        assert Timetable.objects.filter(course__course_code='ESS102').count() == 1


@pytest.mark.django_db
class TestActiveClassrooms:

    def _live_session(self, institution, department, lecturer, code,
                      status='active'):
        from datetime import timedelta
        from apps.courses.models import Course
        from apps.sessions.models import AttendanceSession, Classroom
        course = Course.objects.create(
            institution=institution, course_code=f'{code}-C',
            course_title='Live', department=department, credits=2)
        room = Classroom.objects.create(institution=institution, code=code)
        now = timezone.now()
        return AttendanceSession.objects.create(
            institution=institution, course=course, lecturer=lecturer,
            classroom=room, session_date=now.date(),
            start_time=now - timedelta(minutes=10),
            end_time=now + timedelta(hours=1),
            status=status, trigger_type='manual')

    def test_lists_live_sessions_with_rooms(self, school_admin_api,
                                            institution, department,
                                            lecturer_fixture):
        from apps.sessions.models import Classroom
        self._live_session(institution, department, lecturer_fixture,
                           'LIVE-1', status='active')
        self._live_session(institution, department, lecturer_fixture,
                           'LIVE-2', status='paused')
        self._live_session(institution, department, lecturer_fixture,
                           'DEAD-1', status='closed')
        Classroom.objects.create(institution=institution, code='EMPTY-1')

        r = school_admin_api.get('/api/v1/admin-monitor/active-classrooms/')
        assert r.status_code == 200, r.content
        assert r.data['count'] == 2
        codes = {row['classroom_code'] for row in r.data['results']}
        assert codes == {'LIVE-1', 'LIVE-2'}
        row = r.data['results'][0]
        assert {'session_id', 'session_status', 'course_code',
                'lecturer_name', 'started_at'} <= set(row)

    def test_dept_admin_scoped(self, institution, department, faculty,
                               lecturer_fixture):
        from apps.institutions.models import Department, InstitutionMembership
        from apps.users.models import User
        other = Department.objects.create(
            institution=institution, faculty=faculty, name='Other')
        self._live_session(institution, department, lecturer_fixture,
                           'OWN-1')
        self._live_session(institution, other, lecturer_fixture, 'OTH-1')

        dept_user = User.objects.create_user(
            email='ess.dept@test.edu', username='ess_dept', password='x',
            role='department_admin', institution=institution)
        InstitutionMembership.objects.create(
            user=dept_user, institution=institution,
            role='department_admin', department=department, is_default=True)
        client = APIClient()
        client.force_authenticate(user=dept_user)
        r = client.get('/api/v1/admin-monitor/active-classrooms/')
        assert r.status_code == 200, r.content
        assert r.data['count'] == 1
        assert r.data['results'][0]['classroom_code'] == 'OWN-1'

    def test_anonymous_rejected(self):
        client = APIClient()
        r = client.get('/api/v1/admin-monitor/active-classrooms/')
        assert r.status_code == 401
