"""
FaceTrack load-test baseline (locust).

Read-heavy dashboard mix — safe to run against staging or a local server.
No writes: users log in, then only GET list/detail/analytics endpoints.

Usage (local baseline):
    pip install -r loadtest/requirements.txt
    python backend/manage.py seed_demo --reset        # demo data + logins
    THROTTLE_LOGIN=1000/min gunicorn facetrack.wsgi:application \\
        --chdir backend --bind 127.0.0.1:8137 --workers 2
    locust -f loadtest/locustfile.py --host http://127.0.0.1:8137 \\
        --headless -u 10 -r 2 -t 60s --csv loadtest/baseline

Credentials come from the environment (defaults match seed_demo):
    LOADTEST_ADMIN_EMAIL / LOADTEST_ADMIN_PASSWORD
    LOADTEST_LECTURER_EMAIL / LOADTEST_LECTURER_PASSWORD
    LOADTEST_STUDENT_EMAIL / LOADTEST_STUDENT_PASSWORD

Raise THROTTLE_LOGIN on the target server first: all virtual users share
one source IP, so the default 20/min login throttle would 429 the ramp-up.
Rate limiting itself is covered by backend unit tests, not by this script.
"""
import os

from locust import HttpUser, task, between, constant

API = '/api/v1'


def _unwrap(payload):
    """Handle both envelope ({data: ...}) and bare responses."""
    if isinstance(payload, dict) and 'data' in payload and len(payload) <= 4:
        return payload['data']
    return payload


class FaceTrackUser(HttpUser):
    abstract = True
    wait_time = between(1, 3)

    email = ''
    password = ''

    def on_start(self):
        email = os.environ.get(self.email_env, self.email)
        password = os.environ.get(self.password_env, self.password)
        with self.client.post(
            f'{API}/auth/login/',
            json={'email': email, 'password': password},
            catch_response=True,
        ) as resp:
            if resp.status_code != 200:
                resp.failure(f'login -> {resp.status_code}')
                return
            try:
                data = _unwrap(resp.json())
                token = data['access']
            except (ValueError, KeyError, TypeError):
                resp.failure('login response had no access token')
                return
        self.client.headers['Authorization'] = f'Bearer {token}'

    def get_ok(self, path, name=None):
        with self.client.get(path, name=name or path,
                             catch_response=True) as resp:
            if resp.status_code != 200:
                resp.failure(f'{path} -> {resp.status_code}')


class AdminUser(FaceTrackUser):
    """School admin dashboard loop (heaviest reader)."""
    weight = 3
    email_env = 'LOADTEST_ADMIN_EMAIL'
    password_env = 'LOADTEST_ADMIN_PASSWORD'
    email = 'admin@dut.demo'
    password = 'Demo1234!'

    @task(3)
    def dashboard(self):
        self.get_ok(f'{API}/admin-monitor/dashboard/')

    @task(2)
    def active_sessions(self):
        self.get_ok(f'{API}/sessions/active/')

    @task(2)
    def analytics(self):
        self.get_ok(f'{API}/reporting/analytics/')

    @task(2)
    def weekly_trend(self):
        self.get_ok(f'{API}/reporting/trends/weekly/?weeks=8')

    @task(1)
    def pending_approvals(self):
        self.get_ok(f'{API}/attendance/pending/')

    @task(1)
    def active_classrooms(self):
        self.get_ok(f'{API}/admin-monitor/active-classrooms/')

    @task(1)
    def me(self):
        self.get_ok(f'{API}/users/me/')


class LecturerUser(FaceTrackUser):
    """Lecturer loop: sessions + approvals + per-session records."""
    weight = 2
    email_env = 'LOADTEST_LECTURER_EMAIL'
    password_env = 'LOADTEST_LECTURER_PASSWORD'
    email = 'lecturer@dut.demo'
    password = 'Demo1234!'

    @task(3)
    def active_sessions(self):
        with self.client.get(f'{API}/sessions/active/',
                             catch_response=True) as resp:
            if resp.status_code != 200:
                resp.failure(f'sessions/active -> {resp.status_code}')
                return
            try:
                rows = _unwrap(resp.json())
                rows = rows if isinstance(rows, list) else rows.get('results', [])
                self._session_id = rows[0]['id'] if rows else None
            except (ValueError, KeyError, TypeError, IndexError):
                self._session_id = None

    @task(2)
    def pending_approvals(self):
        self.get_ok(f'{API}/attendance/pending/')

    @task(2)
    def session_records(self):
        session_id = getattr(self, '_session_id', None)
        if not session_id:
            return
        self.get_ok(f'{API}/sessions/{session_id}/records/',
                    name=f'{API}/sessions/[id]/records/')


class StudentUser(FaceTrackUser):
    """Student loop: attendance, timetable, notifications."""
    weight = 2
    email_env = 'LOADTEST_STUDENT_EMAIL'
    password_env = 'LOADTEST_STUDENT_PASSWORD'
    email = 'student@dut.demo'
    password = 'Demo1234!'

    @task(3)
    def my_attendance(self):
        self.get_ok(f'{API}/student/attendance/')

    @task(2)
    def my_timetable(self):
        self.get_ok(f'{API}/student/timetable/')

    @task(1)
    def my_notifications(self):
        self.get_ok(f'{API}/student/notifications/')


class HealthProbe(HttpUser):
    """Anonymous uptime probe (also exercises unauthenticated path)."""
    weight = 1
    wait_time = constant(5)

    @task
    def health(self):
        with self.client.get(f'{API}/health/',
                             catch_response=True) as resp:
            if resp.status_code != 200:
                resp.failure(f'health -> {resp.status_code}')
