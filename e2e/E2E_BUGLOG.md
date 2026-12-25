

## Run 20261225-212821 — 21/38 passed

### E2E-20261225-212821-01 [G3-academics] create department
- request: `POST http://127.0.0.1:8000/api/v1/institutions/departments/`
- expected: (200, 201), got: `400`
- evidence: `{"status":"error","error":{"code":"VALIDATION_ERROR","message":"Validation failed","details":{"faculty":["This field is required."]}},"timestamp":"2026-12-25T21:28:24.186024+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212821-02 [G3-academics] create course
- request: `POST http://127.0.0.1:8000/api/v1/courses/`
- expected: (200, 201), got: `403`
- evidence: `{"status":"error","error":{"code":"PERMISSION_DENIED","message":"Institution is not operational (awaiting approval, suspended, rejected, or expired).","details":{"detail":"Institution is not operational (awaiting approval, suspended, rejected, or expired)."}},"timestamp":"2026-12-25T21:28:24.204738+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212821-03 [G3-academics] create classroom
- request: `POST http://127.0.0.1:8000/api/v1/sessions/classrooms/`
- expected: (200, 201), got: `403`
- evidence: `{"status":"error","error":{"code":"PERMISSION_DENIED","message":"Institution is not operational (awaiting approval, suspended, rejected, or expired).","details":{"detail":"Institution is not operational (awaiting approval, suspended, rejected, or expired)."}},"timestamp":"2026-12-25T21:28:24.212658+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212821-04 [G3-academics] create timetable
- request: `POST http://127.0.0.1:8000/api/v1/timetables/`
- expected: (200, 201), got: `400`
- evidence: `{"status":"error","error":{"code":"VALIDATION_ERROR","message":"Validation failed","details":{"course":["This field may not be null."],"lecturer":["This field may not be null."],"day_of_week":["\"1\" is not a valid choice."]}},"timestamp":"2026-12-25T21:28:24.220656+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212821-05 [G3-academics] create student
- request: `POST http://127.0.0.1:8000/api/v1/students/`
- expected: (200, 201), got: `403`
- evidence: `{"status":"error","error":{"code":"PERMISSION_DENIED","message":"Institution is not operational (awaiting approval, suspended, rejected, or expired).","details":{"detail":"Institution is not operational (awaiting approval, suspended, rejected, or expired)."}},"timestamp":"2026-12-25T21:28:24.230199+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212821-06 [G5-session] create camera
- request: `POST http://127.0.0.1:8000/api/v1/cameras/`
- expected: (200, 201), got: `400`
- evidence: `{"status":"error","error":{"code":"VALIDATION_ERROR","message":"Validation failed","details":{"source_type":["\"ip\" is not a valid choice."]}},"timestamp":"2026-12-25T21:28:24.241001+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212821-07 [G8-ops] attendance pending
- request: `GET http://127.0.0.1:8000/api/v1/attendance/pending/`
- expected: (200,), got: `401`
- evidence: `{"status":"error","error":{"code":"AUTHENTICATION_FAILED","message":"Authentication credentials were not provided.","details":{"detail":"Authentication credentials were not provided."}},"timestamp":"2026-12-25T21:28:24.290980+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212821-08 [G8-ops] attendance records
- request: `GET http://127.0.0.1:8000/api/v1/attendance/records/`
- expected: (200,), got: `401`
- evidence: `{"status":"error","error":{"code":"AUTHENTICATION_FAILED","message":"Authentication credentials were not provided.","details":{"detail":"Authentication credentials were not provided."}},"timestamp":"2026-12-25T21:28:24.293582+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212821-09 [G8-ops] notifications
- request: `GET http://127.0.0.1:8000/api/v1/notifications/`
- expected: (200,), got: `401`
- evidence: `{"status":"error","error":{"code":"AUTHENTICATION_FAILED","message":"Authentication credentials were not provided.","details":{"detail":"Authentication credentials were not provided."}},"timestamp":"2026-12-25T21:28:24.332294+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)


## Run 20261225-212844 — 49/57 passed

### E2E-20261225-212844-01 [G3-academics] create timetable
- request: `POST http://127.0.0.1:8000/api/v1/timetables/`
- expected: (200, 201), got: `400`
- evidence: `{"status":"error","error":{"code":"VALIDATION_ERROR","message":"Validation failed","details":{"lecturer":["This field may not be null."]}},"timestamp":"2026-12-25T21:28:47.510005+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212844-02 [G4-enroll] upload photo
- request: `POST http://127.0.0.1:8000/api/v1/students/95af3775-9c0c-4fe6-9181-66074ebfb37e/photos/`
- expected: (200, 201), got: `400`
- evidence: `{"status":"error","error":{"code":"VALIDATION_ERROR","message":"Validation failed","details":{"photo_source":["\"upload\" is not a valid choice."]}},"timestamp":"2026-12-25T21:28:47.678926+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212844-03 [G5-session] create session (lecturer)
- request: `POST http://127.0.0.1:8000/api/v1/sessions/`
- expected: (200, 201), got: `400`
- evidence: `{"status":"error","error":{"code":"VALIDATION_ERROR","message":"Validation failed","details":{"course":["You are not allowed to start sessions for this course."]}},"timestamp":"2026-12-25T21:28:47.860880+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)
### E2E-20261225-212844-04 [G7-student] student photo
- request: `POST enrollment/photo`
- expected: (200, 201), got: `400`
- evidence: `{"detail":"Photo rejected: no_face_detected","reason":"no_face_detected"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)


## Run 20261225-213117 — 71/72 passed

### E2E-20261225-213117-01 [G8-ops] record override
- request: `POST http://127.0.0.1:8000/api/v1/attendance/records/1e7a4ab2-1d13-4f30-ab79-e0e4d0ccde46/override/`
- expected: (200,), got: `403`
- evidence: `{"status":"error","error":{"code":"PERMISSION_DENIED","message":"<bound method CanGradeAttendance.message of <facetrack.permissions.CanGradeAttendance object at 0x7fa0c25365d0>>","details":{"detail":"<bound method CanGradeAttendance.message of <facetrack.permissions.CanGradeAttendance object at 0x7fa0c25365d0>>"}},"timestamp":"2026-12-25T21:31:21.960918+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)


## Run 20261225-213150 — 71/73 passed

### E2E-20261225-213150-01 [G8-ops] record override (admin)
- request: `POST http://127.0.0.1:8000/api/v1/attendance/records/ae950194-b6f0-42ae-8c3d-343fb50f1872/override/`
- expected: (200,), got: `400`
- evidence: `{"status":"error","error":{"code":"VALIDATION_ERROR","message":"Validation failed","details":{"new_status":["This field is required."]}},"timestamp":"2026-12-25T21:31:54.730111+00:00"}`
- status: RESOLVED (see run 20261225-213205, 73/73 ALL GREEN)

## Run 20261225-213205 — 73/73 ALL GREEN

All 15 findings from runs 1–4 resolved. Classification:

**Product bugs fixed (2):**
- E2E-01 `CanGradeAttendance.message`/`HasPermission.message` were bound methods
  → leaked `<bound method ...>` repr into 403 bodies. Fixed in
  `backend/facetrack/permissions.py` (string attributes + per-branch message);
  regression tests in `backend/tests/test_e2e_fixes.py`.
- E2E-02 Sandbox cannot download the buffalo_l model pack (egress allowlist).
  Added fail-closed `FACE_ENGINE_BACKEND=stub` test double
  (`backend/apps/embeddings/engine.py`, refuses to run with DEBUG=False) so the
  full match pipeline is provable in E2E/CI. Production unchanged (default
  `insightface`, downloads from GitHub on first use).

**Harness/script fixes (no product change):** success-envelope unwrap,
faculty-first creation, `source_type=ip_camera`, `day_of_week='monday'`,
`photo_source=manual_upload`, course registration before sessions, override as
school_admin with `new_status` (+ lecturer-denial regression step).

**Verified end-to-end:** Track-1 + Track-2 registration, email verify, platform
approve → trial, staff invite → accept, faculty/dept/level/course/classroom/
timetable/student, consent → photo → train (100% coverage), camera key issue,
session create/start, frame → MATCH (student present), stranger frame →
unknown-faces, pause/resume/stop, finalize → signed receipt, approve-all,
override + audit, weekly trend + CSV export, student self-service
(attendance/timetable/photo/data-export), pending/approve queue, audit logs,
dead-letter, queue/system/platform health, session-summary email
(1 registered / 1 present / 100%).
