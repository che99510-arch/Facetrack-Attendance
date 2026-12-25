# FaceTrack ↔ School System (SIS) Integration Contract

This document is the **exact REST contract** a real school management system must
implement so FaceTrack can pull academic data (roster sync) and push attendance
results back. Give this page to the school IT team.

Related code:

- `backend/apps/integration/adapter.py` — production `RESTSchoolSystemAdapter`
- `backend/apps/integration/webhooks.py` — inbound webhook receiver
- `backend/apps/integration/sync_engine.py` — canonical sync (dry-run diff, hold guards)
- `backend/apps/integration/canonical.py` — canonical DTOs + field mapping

---

## 1. Connection setup (FaceTrack side)

Each institution creates one **SMS connection**:

- API: `POST /api/v1/integration/connections/` (or Admin UI → Academics → Connectors)
- Set `adapter_type: "rest"`, `base_url: "https://sis.school.edu"`, then store the
  API key via rotation: `POST /api/v1/integration/connections/<id>/rotate-key/`
  with `{"credential": "api_key"}` (step-up auth required).
- Verify any time: `GET /api/v1/integration/connections/<id>/diagnostics/`

| Connector option      | Meaning                                                                 |
|-----------------------|-------------------------------------------------------------------------|
| `auth_scheme`         | `bearer` (default), `api_key` (custom header), `basic` (username + key) |
| `api_key_header_name` | Header name when `auth_scheme` is `api_key` (default `X-API-Key`)       |
| `auth_username`       | Username when `auth_scheme` is `basic`                                  |
| `endpoint_overrides`  | `{"students": "/v1/learners", ...}` for non-standard school APIs        |
| `verify_tls`          | Verify school TLS cert (default `true`; `false` only for self-signed)   |
| `timeout_seconds`     | Per-request timeout, 5–300s (default 30)                                |
| `field_mapping`       | Maps school field names → FaceTrack canonical fields (see §5)           |

Every FaceTrack request sends `Content-Type: application/json` and
`X-Source: FaceTrack`.

---

## 2. Authentication (school side)

Pick ONE scheme and tell the FaceTrack admin which one:

| Scheme   | What the school API must accept              | FaceTrack setting              |
|----------|----------------------------------------------|--------------------------------|
| `bearer` | `Authorization: Bearer <api_key>`            | `auth_scheme: "bearer"`        |
| `api_key`| `<header>: <api_key>` (e.g. `X-API-Key`)     | `auth_scheme: "api_key"`       |
| `basic`  | HTTP Basic with `username` / `api_key`       | `auth_scheme: "basic"`         |

Reject invalid credentials with **401**, forbidden keys with **403**.

---

## 3. Endpoints the school API must expose

Paths below are defaults; any of them can be remapped per connection with
`endpoint_overrides` (`health`, `students`, `courses`, `timetables`,
`registrations`, `classrooms`, `org_nodes`, `section_slots`, `attendance_push`).

| Method | Path (default)          | Purpose                                    |
|--------|-------------------------|--------------------------------------------|
| GET    | `/api/health/`          | Liveness probe → `200` + `{"status":"ok"}` |
| GET    | `/api/students/`        | Roster pull (paginated, §4)                |
| GET    | `/api/courses/`         | Course catalog pull (paginated)            |
| GET    | `/api/timetables/`      | Timetable pull (paginated)                 |
| GET    | `/api/registrations/`   | Enrollments pull (paginated)               |
| GET    | `/api/classrooms/`      | Classrooms/venues pull (paginated)         |
| GET    | `/api/org-nodes/`       | Faculties/departments/levels (read-only)   |
| GET    | `/api/section-slots/`   | Class sections with day/time/room          |
| POST   | `/api/attendance/`      | Attendance push from FaceTrack (§6)        |

### 3.1 Record shapes (JSON)

Field names are flexible — anything can be remapped with `field_mapping` —
but these canonical names work with **zero mapping**:

**Student** (`GET /api/students/`):

```json
{
  "id": "SIS-88231",
  "student_id": "UBa23CS0042",
  "first_name": "Amina",
  "last_name": "Nfor",
  "email": "amina.nfor@student.school.edu",
  "phone": "+237600000000",
  "department_code": "CS",
  "level_name": "200 Level",
  "is_active": true
}
```

**Course** (`GET /api/courses/`):

```json
{
  "id": "CRS-101",
  "course_code": "CS201",
  "course_title": "Data Structures",
  "credits": 3,
  "department_code": "CS",
  "level_name": "200 Level",
  "is_active": true
}
```

**Registration / enrollment** (`GET /api/registrations/`):

```json
{
  "id": "ENR-555",
  "student_id": "UBa23CS0042",
  "course_code": "CS201",
  "section_slot_code": "CS201-A",
  "semester": "Semester 1",
  "academic_year": "2026/2027",
  "status": "enrolled"
}
```

**Section slot** (`GET /api/section-slots/`):

```json
{
  "id": "SLOT-9",
  "slot_code": "CS201-A",
  "title": "Data Structures — Group A",
  "course_codes": ["CS201"],
  "section_name": "A",
  "instructor_name": "Dr. Smith",
  "room_code": "ROOM-101",
  "day_of_week": "monday",
  "start_time": "09:00",
  "end_time": "11:00",
  "semester": "Semester 1",
  "academic_year": "2026/2027"
}
```

**Org node** (`GET /api/org-nodes/`, read-only — FaceTrack never writes org data):

```json
{ "id": "DEPT-CS", "name": "Computer Science", "code": "CS", "type": "department" }
```

---

## 4. Pagination, retries, errors

- **Pagination:** list endpoints SHOULD paginate. FaceTrack follows DRF-style
  `next` URLs and reads `results` (also accepts `data` / `items` envelopes or a
  plain JSON array). Example:

  ```json
  { "count": 4200, "next": "https://sis.school.edu/api/students/?page=2",
    "previous": null, "results": [ … ] }
  ```

- **Retries:** FaceTrack automatically retries timeouts, connection errors and
  HTTP `429/502/503/504` with exponential backoff, honouring `Retry-After`
  (max 30s). Make `POST /api/attendance/` idempotent (see §6).
- **Error signalling:** use `401` (bad key), `403` (forbidden), `404` (unknown
  endpoint), `409` (duplicate), `429` (rate limited), `5xx` (server error).
  FaceTrack surfaces these verbatim in connector diagnostics.

---

## 5. Field mapping (non-standard school APIs)

If the school API uses different names (e.g. `matric_no` instead of
`student_id`), the FaceTrack admin configures `field_mapping` on the
connection — no school-side changes needed:

```json
{ "matric_no": "student_id", "given_name": "first_name", "surname": "last_name" }
```

Preview the effect without touching data:
`POST /api/v1/integration/connections/<id>/dry-run/` → zero-mutation diff +
enrollment hold-guard evaluation.

---

## 6. Attendance push (FaceTrack → school)

When a session finalizes, FaceTrack POSTs one record per student:

```http
POST /api/attendance/ HTTP/1.1
Idempotency-Key: <institution>:<student_external_id>:<session_id>
Content-Type: application/json
```

```json
{
  "institution_id": "…",
  "external_student_id": "UBa23CS0042",
  "external_course_id": "CS201",
  "session_id": "…",
  "session_date": "2026-12-24",
  "attendance_status": "present",
  "attendance_percentage": 96.5,
  "attended_seconds": 3480,
  "eligible_seconds": 3600,
  "is_overridden": false,
  "facetrack_record_id": "…",
  "idempotency_key": "…"
}
```

School-side rules:

1. **Deduplicate on `Idempotency-Key`** (header or body field) — FaceTrack
   retries failed pushes; duplicates must not double-count attendance.
2. Return `2xx` on success; return **`409` if the record already exists**
   (FaceTrack treats `409` as success).
3. Failed pushes are retried by Celery (5 attempts, exponential backoff to 1h),
   tracked per record (`GET /api/v1/integration/sync-logs/?status=failed`), and
   escalated to the dead-letter monitor + admin notifications after 3 attempts.

---

## 7. Inbound webhooks (school → FaceTrack, optional but recommended)

Instead of waiting for the next pull sync, the school system can push changes
instantly:

```http
POST /api/v1/integration/connections/<connection-uuid>/inbound-webhook/
X-FaceTrack-Timestamp: 1766600000
X-FaceTrack-Signature: sha256=<hex>
Content-Type: application/json

{ "event": "student.upserted", "data": { "student_id": "UBa23CS0042", … } }
```

- `signature = hex(HMAC_SHA256(webhook_secret, "<timestamp>.<raw_body>"))`
- Timestamp must be within ±5 minutes.
- The webhook secret is generated in FaceTrack:
  `POST /connections/<id>/rotate-key/` with `{"credential": "webhook_secret"}`.
- Events: `student.upserted`, `student.deactivated`, `course.upserted`,
  `enrollment.upserted`. Unknown events are ACKed as `ignored`.
- Malformed events return `400` and land in the dead-letter monitor;
  transient failures return `500` (safe to retry — handlers are idempotent).

---

## 8. Sync safety (FaceTrack side, automatic)

- **Dry-run first:** every sync can be previewed with zero DB writes.
- **Enrollment hold guard:** if incoming enrollments drop by more than
  `max_enrollment_drop_pct` (default 25%) — e.g. the school API returns an
  accidental empty page — the sync is **HELD** (`409`), nothing is deleted,
  and admins are notified. Override requires an explicit
  `force_override_hold: true`.
- **Audit trail:** every sync run, hold, override, credential rotation and
  webhook application is written to the audit log.
- **Secrets:** API keys and webhook secrets are Fernet-encrypted in the DB,
  never appear in logs, diagnostics, exports or error messages (only a
  last-4 hint `…abcd` is shown in the UI).

---

## 9. Render environment (global/legacy REST config)

Per-institution connections (above) are preferred. The legacy global config:

```bash
SCHOOL_SYSTEM_ADAPTER=rest
SCHOOL_SYSTEM_BASE_URL=https://sis.school.edu
SCHOOL_SYSTEM_API_KEY=<key from the school IT team>
SCHOOL_SYSTEM_AUTH_SCHEME=bearer        # bearer | api_key | basic
SCHOOL_SYSTEM_API_KEY_HEADER=X-API-Key  # only for api_key scheme
SCHOOL_SYSTEM_USERNAME=                 # only for basic scheme
SCHOOL_SYSTEM_VERIFY_TLS=True
SCHOOL_SYSTEM_TIMEOUT=30
```

Production startup validates this block fail-fast when `DJANGO_DEBUG=False`.
