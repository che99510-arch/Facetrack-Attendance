# FaceTrack Load-Test Baseline

Read-heavy locust suite simulating the dashboard mix: school admins polling
analytics, lecturers working sessions/approvals, students checking
attendance, plus an anonymous health probe. **No writes** — safe against
staging. Never point it at production during school hours.

## Quick start (local baseline)

```bash
pip install -r loadtest/requirements.txt

# Demo data + admin/lecturer logins (password: Demo1234!)
python backend/manage.py seed_demo --reset

# Link one seeded student row to a login for the student loop:
python backend/manage.py shell -c "
from apps.users.models import User
from apps.students.models import Student
from apps.institutions.models import Institution
demo = Institution.objects.get(code='DUT')
u, _ = User.objects.get_or_create(email='student@dut.demo', defaults={
    'username': 'dutstudent', 'role': 'student', 'institution': demo,
    'first_name': 'Demo', 'last_name': 'Student', 'is_verified': True})
u.set_password('Demo1234!'); u.save()
s = Student.objects.filter(institution=demo, user__isnull=True).first()
s.user = u; s.save()
print('student login ready:', s.student_id)
"

# Serve (throttle override: all VUs share one IP; rate limits are
# covered by backend unit tests, not by this script)
THROTTLE_LOGIN=1000/min gunicorn facetrack.wsgi:application \
  --chdir backend --bind 127.0.0.1:8137 --workers 2

# Run (10 users, 60s) — numbers printed at exit, CSVs in loadtest/
locust -f loadtest/locustfile.py --host http://127.0.0.1:8137 \
  --headless -u 10 -r 2 -t 60s --csv loadtest/baseline
```

## Custom credentials / target

```bash
LOADTEST_ADMIN_EMAIL=a@school.edu LOADTEST_ADMIN_PASSWORD=... \
LOADTEST_LECTURER_EMAIL=l@school.edu LOADTEST_LECTURER_PASSWORD=... \
LOADTEST_STUDENT_EMAIL=s@school.edu LOADTEST_STUDENT_PASSWORD=... \
locust -f loadtest/locustfile.py --host https://staging.school.edu \
  --headless -u 25 -r 5 -t 5m --csv loadtest/staging
```

## Interpreting results

- **Failure rate must be 0%.** Any 4xx/5xx here is a bug or a data gap
  (e.g. student login without a linked `Student` row), not load.
- Compare `Requests/s`, `50%` and `95%` latency across runs on the same
  hardware; record the headline numbers below as the baseline.

## Baseline (local, gunicorn 2 workers, SQLite, seed_demo data)

| Date | Users / time | Req/s | p50 | p95 | Failures |
|---|---|---|---|---|---|
| 2026-12-25 | 10u / 60s | 4.7 | 15 ms | 41 ms | 0% (278 reqs) |

Slowest endpoint is `POST /auth/login/` (p50 270 ms — bcrypt by design);
all authenticated reads sit at p95 ≤ 50 ms on this setup.
