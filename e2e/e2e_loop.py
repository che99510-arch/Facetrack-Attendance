#!/usr/bin/env python3
"""FaceTrack autonomous E2E loop (API-driven, track 1 of the E2E plan).

Walks the full platform loop against the live dev servers and logs every
failure to e2e/E2E_BUGLOG.md with response evidence so the agent can fix
and re-run:

  G1 register (Track 1 + Track 2) -> verify -> approve -> trial
  G2 staff invite -> accept -> lecturer login
  G3 academics: dept/level/course/classroom/timetable/student
  G4 consent -> photo upload -> embedding training
  G5 camera + API key -> session create/start -> submit-frame ->
      pause/resume -> stop -> finalize -> approve-all
  G6 reporting overview / weekly trend / CSV export
  G7 student self-service: create-account -> attendance -> photo -> export
  G8 approvals/corrections queue + audit trail + dead-letter + health
  G9 session receipts + recognition logs + notifications

Usage:
  backend/.venv/bin/python e2e/e2e_loop.py [--base http://127.0.0.1:8000]

Requires: dev API on :8000, dev DB migrated. Creates a platform super_admin
fixture + timestamped institutions; safe to re-run (unique suffix per run).
"""
import base64
import io
import json
import os
import subprocess
import sys
import time
import uuid

import requests

BASE = sys.argv[sys.argv.index('--base') + 1] if '--base' in sys.argv \
    else 'http://127.0.0.1:8000'
API = BASE + '/api/v1'
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUGLOG = os.path.join(REPO, 'e2e', 'E2E_BUGLOG.md')
RUN_ID = time.strftime('%Y%m%d-%H%M%S')
TS = RUN_ID.replace('-', '')

results = []  # (gate, step, ok, detail)
failures = []  # (gate, step, method, url, want, got, body)


def sh(code):
    """Run read-only-ish Django shell snippet, return stdout."""
    out = subprocess.run(
        [os.path.join(REPO, 'backend', '.venv', 'bin', 'python'),
         os.path.join(REPO, 'backend', 'manage.py'), 'shell', '-c', code],
        capture_output=True, text=True, cwd=REPO)
    return out.stdout.strip(), out.stderr.strip()


def check(gate, step, cond, detail=''):
    results.append((gate, step, bool(cond), detail))
    mark = 'PASS' if cond else 'FAIL'
    print(f'[{mark}] {gate} :: {step}' + (f' — {detail}' if detail else ''),
          flush=True)
    return bool(cond)


def req(gate, step, method, url, want=(200,), **kw):
    try:
        r = requests.request(method, url, timeout=60, **kw)
    except Exception as exc:  # connection error etc.
        failures.append((gate, step, method, url, want, 'EXC', str(exc)))
        return check(gate, step, False, f'{method} {url} raised {exc!r}'), None
    ok = r.status_code in want
    body = r.text[:800]
    if not ok:
        failures.append((gate, step, method, url, want, r.status_code, body))
    detail = f'{method} {url.replace(API, "")} -> {r.status_code}'
    try:
        payload = r.json() if r.content else None
        # API wraps success as {"status":"success","data":{...}} — unwrap.
        if isinstance(payload, dict) and 'data' in payload and (
                'status' in payload or 'error' not in payload):
            payload = payload['data']
    except Exception:
        payload = None
    check(gate, step, ok, detail if ok else f'{detail} :: {body[:200]}')
    return ok, payload


def auth_post(path, email, password):
    r = requests.post(API + path, json={'email': email, 'password': password},
                      timeout=30)
    r.raise_for_status()
    body = r.json()
    inner = body.get('data', body) if isinstance(body, dict) else {}
    tok = inner.get('access') or inner.get('token')
    return {'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'}


def synth_jpeg(seed=7):
    import cv2
    import numpy as np
    rng = np.random.RandomState(seed)
    img = np.full((240, 320, 3), 128, np.uint8)
    cv2.ellipse(img, (160, 120), (70, 90), 0, 0, 360, (210, 180, 150), -1)
    cv2.circle(img, (135, 105), 10, (30, 30, 30), -1)
    cv2.circle(img, (185, 105), 10, (30, 30, 30), -1)
    cv2.ellipse(img, (160, 155), (28, 14), 0, 0, 180, (60, 30, 30), 3)
    img = cv2.GaussianBlur(img, (3, 3), 0)
    img = np.clip(img.astype(int) + rng.randint(-8, 8, img.shape), 0, 255
                  ).astype(np.uint8)
    ok, buf = cv2.imencode('.jpg', img)
    assert ok
    return buf.tobytes()


# ── G0 fixture: platform super_admin ──────────────────────────────────────────
print(f'=== FaceTrack E2E run {RUN_ID} against {BASE} ===', flush=True)
out, err = sh(
    "from apps.users.models import User;"
    "u,_=User.objects.get_or_create(email='platform-e2e@facetrack.local',"
    "defaults={'username':'platform-e2e','role':'super_admin','is_staff':True,"
    "'is_superuser':True});"
    "u.set_password('X9#platform-e2e');u.role='super_admin';u.is_staff=True;"
    "u.is_superuser=True;u.save();print('fixture-ok')")
check('G0', 'platform fixture', 'fixture-ok' in out, out or err)
try:
    H_PLAT = auth_post('/auth/login/', 'platform-e2e@facetrack.local',
                       'X9#platform-e2e')
    check('G0', 'platform login', True)
except Exception as exc:
    check('G0', 'platform login', False, repr(exc)); H_PLAT = {}

# ── G1 registration ───────────────────────────────────────────────────────────
G = 'G1-register'
ok, pc = req(G, 'proof-code create', 'POST', API + '/register/proof-codes/',
             want=(201,), headers=H_PLAT,
             json={'label': f'e2e-{TS}', 'activation_target': 'trial'})
CODE = (pc or {}).get('code', '')
check(G, 'proof-code raw returned', bool(CODE))

reg2 = {'institution_name': f'E2E Academy {TS}', 'institution_code': f'E2E{TS}',
        'email': f'admin2-{TS}@e2e.local', 'password': 'Str0ng!Passw0rd',
        'first_name': 'Ada', 'last_name': 'Admin', 'invite_code': CODE}
ok, b2 = req(G, 'track2 register', 'POST', API + '/register/', want=(200, 201),
             json=reg2)
H_ADM = {}
try:
    H_ADM = auth_post('/auth/login/', reg2['email'], reg2['password'])
    check(G, 'track2 admin login', True)
except Exception as exc:
    check(G, 'track2 admin login', False, repr(exc))
ok, me = req(G, 'track2 /users/me', 'GET', API + '/users/me/', headers=H_ADM)
INST2 = (me or {}).get('institution') or (me or {}).get('institution_id')

reg1 = {'institution_name': f'E2E College {TS}', 'institution_code': f'E2C{TS}',
        'email': f'admin1-{TS}@e2e.local', 'password': 'Str0ng!Passw0rd',
        'first_name': 'Bob', 'last_name': 'Boss'}
ok, b1 = req(G, 'track1 register', 'POST', API + '/register/', want=(200, 201),
             json=reg1)
tok, _ = sh(
    "from apps.institutions.models import Institution;"
    f"i=Institution.objects.filter(code='E2C{TS}').first();"
    "print(getattr(i,'verification_token','') or 'MISSING')")
check(G, 'track1 token in db', tok not in ('', 'MISSING'), tok[:12] + '…')
ok, vb = req(G, 'track1 verify', 'GET', API + f'/register/verify/{tok}/',
             want=(200,))
ok, apps = req(G, 'platform list applications', 'GET',
               API + '/register/applications/', headers=H_PLAT)
APP = next((a for a in (apps or {}).get('results', [])
            if f'E2E College {TS}' in str(a)), None)
APP_ID = (APP or {}).get('id')
check(G, 'track1 application visible', bool(APP_ID))
if APP_ID:
    req(G, 'track1 approve', 'POST',
        API + f'/register/applications/{APP_ID}/approve/', want=(200,),
        headers=H_PLAT, json={})
    req(G, 'track1 activate-trial', 'POST',
        API + f'/register/applications/{APP_ID}/activate-trial/', want=(200,),
        headers=H_PLAT, json={'days': 30})
try:
    auth_post('/auth/login/', reg1['email'], reg1['password'])
    check(G, 'track1 admin login after trial', True)
except Exception as exc:
    check(G, 'track1 admin login after trial', False, repr(exc))

# ── G2 staff invite ───────────────────────────────────────────────────────────
G = 'G2-invite'
LEC_EMAIL = f'lect-{TS}@e2e.local'
ok, inv = req(G, 'invite lecturer', 'POST', API + '/register/invitations/',
              want=(201,), headers=H_ADM,
              json={'email': LEC_EMAIL, 'role': 'lecturer'})
accept_url = (inv or {}).get('accept_url', '')
LTOKEN = accept_url.rstrip('/').rsplit('/', 1)[-1] if accept_url else ''
check(G, 'invite token parsed', bool(LTOKEN), accept_url[:60])
if LTOKEN:
    req(G, 'invitation detail', 'GET',
        API + f'/register/invitations/{LTOKEN}/', want=(200,))
    ok, _ = req(G, 'invitation accept', 'POST',
                API + f'/register/invitations/{LTOKEN}/accept/', want=(200, 201),
                json={'password': 'Str0ng!Passw0rd', 'first_name': 'Lee',
                      'last_name': 'Lecturer'})
H_LEC = {}
try:
    H_LEC = auth_post('/auth/login/', LEC_EMAIL, 'Str0ng!Passw0rd')
    check(G, 'lecturer login', True)
except Exception as exc:
    check(G, 'lecturer login', False, repr(exc))

# ── G3 academics ──────────────────────────────────────────────────────────────
G = 'G3-academics'
ok, fac = req(G, 'create faculty', 'POST', API + '/institutions/faculties/',
              want=(200, 201), headers=H_ADM,
              json={'name': f'Science {TS}', 'code': f'SCI{TS}'})
FAC = (fac or {}).get('id')
ok, dep = req(G, 'create department', 'POST', API + '/institutions/departments/',
              want=(200, 201), headers=H_ADM,
              json={'name': f'Engineering {TS}', 'code': f'ENG{TS}',
                    'faculty': FAC})
DEP = (dep or {}).get('id')
ok, lvl = req(G, 'create level', 'POST', API + '/institutions/levels/',
              want=(200, 201), headers=H_ADM,
              json={'name': f'Level 200 {TS}', 'code': f'L2{TS}'})
LVL = (lvl or {}).get('id')
ok, crs = req(G, 'create course', 'POST', API + '/courses/', want=(200, 201),
              headers=H_ADM,
              json={'course_code': f'CS201-{TS}', 'course_title': 'E2E Systems',
                    'department': DEP, 'level': LVL, 'credits': 3})
CRS = (crs or {}).get('id')
ok, room = req(G, 'create classroom', 'POST', API + '/sessions/classrooms/',
               want=(200, 201), headers=H_ADM,
               json={'code': f'R{TS}', 'name': f'Room {TS}', 'capacity': 60})
ROOM = (room or {}).get('id')
LEC_ID = None
try:
    lm = requests.get(API + '/users/me/', headers=H_LEC, timeout=30).json()
    lm = lm.get('data', lm) if isinstance(lm, dict) else {}
    LEC_ID = lm.get('id')
except Exception:
    pass
check(G, 'lecturer id resolved', bool(LEC_ID))
tt = {'course': CRS, 'lecturer': LEC_ID, 'classroom': ROOM, 'day_of_week': 'monday',
      'start_time': '09:00:00', 'end_time': '11:00:00', 'semester': 'First',
      'academic_year': '2026/2027'}
ok, _ = req(G, 'create timetable', 'POST', API + '/timetables/', want=(200, 201),
            headers=H_ADM, json=tt)
STU_ID = f'STU{TS}'
ok, stu = req(G, 'create student', 'POST', API + '/students/', want=(200, 201),
              headers=H_ADM,
              json={'student_id': STU_ID, 'first_name': 'Sam',
                    'last_name': 'Student', 'department': DEP, 'level': LVL,
                    'email': f'sam-{TS}@e2e.local'})
STU = (stu or {}).get('id')
check(G, 'student pk returned', bool(STU))
if STU and CRS:
    req(G, 'register student to course', 'POST',
        API + f'/courses/{CRS}/register/', want=(200, 201),
        headers=H_ADM,
        json={'student_ids': [STU], 'semester': 'First',
              'academic_year': '2026/2027'})

# ── G4 consent + enrollment ───────────────────────────────────────────────────
G = 'G4-enroll'
if STU:
    req(G, 'grant consent', 'POST', API + f'/embeddings/consent/{STU}/',
        want=(200,), headers=H_ADM, json={'action': 'grant'})
    jpg = synth_jpeg()
    ENROLL_JPG = jpg
    try:
        r = requests.post(API + f'/students/{STU}/photos/', headers={
            'Authorization': H_ADM['Authorization']},
            files={'photos': ('face.jpg', io.BytesIO(jpg), 'image/jpeg')},
            data={'photo_source': 'manual_upload'}, timeout=120)
        ok = r.status_code in (200, 201)
        if not ok:
            failures.append((G, 'upload photo', 'POST',
                             API + f'/students/{STU}/photos/', (200, 201),
                             r.status_code, r.text[:800]))
        check(G, 'upload photo', ok, f'-> {r.status_code}')
    except Exception as exc:
        failures.append((G, 'upload photo', 'POST', 'photos', (200, 201),
                         'EXC', str(exc)))
        check(G, 'upload photo', False, repr(exc))
    ok, tr = req(G, 'train embeddings', 'POST',
                 API + f'/embeddings/train/{STU}/', want=(200, 202),
                 headers=H_ADM, json={})
    ok, es = req(G, 'embedding status', 'GET', API + '/embeddings/status/',
                 headers=H_ADM)
    if es:
        print(f'    status payload: {json.dumps(es)[:300]}', flush=True)

# ── G5 live session loop ──────────────────────────────────────────────────────
G = 'G5-session'
ok, cam = req(G, 'create camera', 'POST', API + '/cameras/', want=(200, 201),
              headers=H_ADM,
              json={'name': f'Cam {TS}', 'classroom': ROOM,
                    'source_type': 'ip_camera',
                    'connection_string': 'rtsp://e2e/0'})
CAM = (cam or {}).get('id')
CKEY = ''
if CAM:
    ok, keyb = req(G, 'issue camera key', 'POST',
                   API + f'/cameras/{CAM}/api-key/', want=(200, 201),
                   headers=H_ADM, json={})
    CKEY = (keyb or {}).get('api_key') or (keyb or {}).get('token') or ''
    check(G, 'camera key returned', bool(CKEY))
SESS = None
if CRS and ROOM:
    ok, sess = req(G, 'create session (lecturer)', 'POST', API + '/sessions/',
                   want=(200, 201), headers=H_LEC,
                   json={'course': CRS, 'classroom': ROOM,
                         'camera_source': CAM,
                         'session_date': time.strftime('%Y-%m-%d'),
                         'notes': f'e2e {TS}'})
    SESS = (sess or {}).get('id')
    check(G, 'session pk returned', bool(SESS))
ENROLL_JPG = b''
if SESS:
    req(G, 'start session', 'POST', API + f'/sessions/{SESS}/start/',
        want=(200,), headers=H_LEC, json={})
    # Positive case: byte-identical frame to the enrollment photo → must match.
    frame = base64.b64encode(ENROLL_JPG or synth_jpeg()).decode()
    fok, fb = req(G, 'submit-frame', 'POST', API + '/cameras/submit-frame/',
                  want=(200, 201, 202),
                  headers={'X-Camera-Key': CKEY,
                           'Content-Type': 'application/json'},
                  json={'camera_id': CAM, 'frame': frame})
    if fb:
        print(f'    frame payload: {json.dumps(fb)[:300]}', flush=True)
    # Negative case: a stranger's face → must land in unknown-faces.
    sframe = base64.b64encode(synth_jpeg(seed=99)).decode()
    req(G, 'submit-frame stranger', 'POST', API + '/cameras/submit-frame/',
        want=(200, 201, 202),
        headers={'X-Camera-Key': CKEY, 'Content-Type': 'application/json'},
        json={'camera_id': CAM, 'frame': sframe})
    ok, unk = req(G, 'unknown faces recorded', 'GET',
                  API + f'/sessions/{SESS}/unknown-faces/', headers=H_LEC)
    n_unk = (unk or {}).get('count',
                            len((unk or {}).get('results', []))
                            if isinstance(unk, dict) else 0)
    check(G, 'stranger face flagged unknown', (n_unk or 0) >= 1,
          f'unknown count={n_unk}')
    req(G, 'pause session', 'POST', API + f'/sessions/{SESS}/pause/',
        want=(200,), headers=H_LEC, json={})
    req(G, 'resume session', 'POST', API + f'/sessions/{SESS}/resume/',
        want=(200,), headers=H_LEC, json={})
    req(G, 'stop session', 'POST', API + f'/sessions/{SESS}/stop/',
        want=(200,), headers=H_LEC, json={})
    ok, fin = req(G, 'finalize session', 'POST',
                  API + f'/attendance/sessions/{SESS}/finalize/', want=(200,),
                  headers=H_LEC, json={})
    if fin:
        print(f'    finalize payload: {json.dumps(fin)[:300]}', flush=True)
    req(G, 'approve-all', 'POST',
        API + f'/attendance/sessions/{SESS}/approve-all/', want=(200,),
        headers=H_LEC, json={})
    ok, srecs = req(G, 'session records', 'GET',
                      API + f'/sessions/{SESS}/records/', headers=H_LEC)
    mine = None
    rows = (srecs or {}).get('results', []) if isinstance(srecs, dict) else []
    for row in rows:
        rid = str(row.get('student') or row.get('student_id') or '')
        if rid == str(STU):
            mine = row
            break
    check(G, 'enrolled student matched present', bool(
        mine and mine.get('status') in ('present', 'late')),
        f'status={mine.get("status") if mine else None}')
    req(G, 'session receipts', 'GET', API + f'/sessions/{SESS}/receipts/',
        headers=H_LEC)
    req(G, 'recognition logs', 'GET',
        API + f'/sessions/{SESS}/recognition-logs/', headers=H_LEC)

# ── G6 reporting ──────────────────────────────────────────────────────────────
G = 'G6-reporting'
req(G, 'reporting overview', 'GET', API + '/reporting/overview/',
    headers=H_ADM)
req(G, 'weekly trend', 'GET', API + '/reporting/trends/weekly/',
    headers=H_ADM)
try:
    r = requests.get(API + '/reporting/export/summary/', headers=H_ADM,
                     timeout=60)
    ok = r.status_code == 200 and len(r.content) > 0
    if not ok:
        failures.append((G, 'export summary', 'GET', 'export/summary', (200,),
                         r.status_code, r.text[:400]))
    check(G, 'export summary', ok,
          f'-> {r.status_code} {len(r.content)} bytes')
except Exception as exc:
    failures.append((G, 'export summary', 'GET', 'export/summary', (200,),
                     'EXC', str(exc)))
    check(G, 'export summary', False, repr(exc))

# ── G7 student self-service ───────────────────────────────────────────────────
G = 'G7-student'
H_STU = {}
if STU:
    ok, cab = req(G, 'student create-account', 'POST',
                  API + f'/students/{STU}/create-account/', want=(200, 201),
                  headers=H_ADM, json={'password': 'Str0ng!Passw0rd'})
    try:
        H_STU = auth_post('/auth/login/', f'sam-{TS}@e2e.local',
                          'Str0ng!Passw0rd')
        check(G, 'student login', True)
    except Exception as exc:
        check(G, 'student login', False, repr(exc))
    req(G, 'student attendance', 'GET', API + '/student/attendance/',
        headers=H_STU)
    req(G, 'student timetable', 'GET', API + '/student/timetable/',
        headers=H_STU)
    try:
        r = requests.post(API + '/student/enrollment/photo/',
                          headers={'Authorization':
                                   H_STU.get('Authorization', '')},
                          files={'photo': ('me.jpg', io.BytesIO(synth_jpeg(33)),
                                           'image/jpeg')}, timeout=120)
        ok = r.status_code in (200, 201)
        if not ok:
            failures.append((G, 'student photo', 'POST', 'enrollment/photo',
                             (200, 201), r.status_code, r.text[:400]))
        check(G, 'student photo', ok, f'-> {r.status_code}')
    except Exception as exc:
        failures.append((G, 'student photo', 'POST', 'enrollment/photo',
                         (200, 201), 'EXC', str(exc)))
        check(G, 'student photo', False, repr(exc))
    req(G, 'student data export', 'GET', API + '/student/data/export/',
        headers=H_STU)

# ── G8 approvals + audit + ops ────────────────────────────────────────────────
G = 'G8-ops'
req(G, 'attendance pending', 'GET', API + '/attendance/pending/',
    headers=H_LEC)
ok, recs = req(G, 'attendance records', 'GET', API + '/attendance/records/',
               headers=H_LEC)
REC = None
res = (recs or {}).get('results', recs if isinstance(recs, list) else [])
if res:
    REC = res[0].get('id')
if REC:
    # Override is admin-gated by design (lecturer needs an explicit flag).
    req(G, 'record override (admin)', 'POST',
        API + f'/attendance/records/{REC}/override/',
        want=(200,), headers=H_ADM, json={'new_status': 'late',
                                          'reason': f'e2e correction {TS}'})
    try:
        r = requests.post(API + f'/attendance/records/{REC}/override/',
                          headers=H_LEC,
                          json={'status': 'present', 'reason': 'e2e'},
                          timeout=30)
        clean = (r.status_code == 403 and 'bound method' not in r.text
                 and 'CanGradeAttendance' not in r.text)
        if not clean:
            failures.append((G, 'lecturer override denied cleanly', 'POST',
                             'override', (403,), r.status_code, r.text[:400]))
        check(G, 'lecturer override denied cleanly', clean,
              f'-> {r.status_code}')
    except Exception as exc:
        failures.append((G, 'lecturer override denied cleanly', 'POST',
                         'override', (403,), 'EXC', str(exc)))
        check(G, 'lecturer override denied cleanly', False, repr(exc))
    req(G, 'record approve', 'POST', API + f'/attendance/{REC}/approve/',
        want=(200,), headers=H_LEC, json={})
else:
    check(G, 'record override (admin)', False, 'no records to exercise')
    check(G, 'lecturer override denied cleanly', False, 'no records to exercise')
    check(G, 'record approve', False, 'no records to exercise')
req(G, 'audit logs', 'GET', API + '/admin-monitor/audit-logs/', headers=H_ADM)
req(G, 'queue status', 'GET', API + '/admin-monitor/queue-status/',
    headers=H_ADM)
req(G, 'system health', 'GET', API + '/admin-monitor/system-health/',
    headers=H_ADM)
req(G, 'dead-letter list', 'GET', API + '/admin-monitor/dead-letter/',
    headers=H_ADM)
req(G, 'notifications', 'GET', API + '/notifications/', headers=H_LEC)
req(G, 'platform health', 'GET', API + '/platform/health/', headers=H_PLAT)

# ── report ────────────────────────────────────────────────────────────────────
passed = sum(1 for _, _, ok, _ in results if ok)
total = len(results)
print(f'\n=== RESULT: {passed}/{total} steps passed ===', flush=True)
if failures:
    print(f'=== {len(failures)} FAILURES logged to e2e/E2E_BUGLOG.md ===',
          flush=True)
    with open(BUGLOG, 'a') as fh:
        fh.write(f'\n\n## Run {RUN_ID} — {passed}/{total} passed\n\n')
        for i, (gate, step, method, url, want, got, body) in enumerate(
                failures, 1):
            fh.write(f"### E2E-{RUN_ID}-{i:02d} [{gate}] {step}\n")
            fh.write(f'- request: `{method} {url}`\n')
            fh.write(f'- expected: {want}, got: `{got}`\n')
            fh.write(f'- evidence: `{body[:500]}`\n')
            fh.write('- status: OPEN\n')
    sys.exit(1)
print('ALL GREEN', flush=True)
