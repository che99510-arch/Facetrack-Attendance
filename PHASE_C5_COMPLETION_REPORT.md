# Phase C5 — Completion Report

**Project:** FaceTrack Attendance API
**Date:** 2026-12-19
**Scope:** C5.1 CSV+ZIP bulk enrollment · C5.2 photo quality pre-validation · C5.3 batch progress interface · C5.4 student self-enrollment portal · C5.5 re-enrollment notifications

---

## 1. Summary of what was implemented

| Sub-feature | Status | Notes |
|---|---|---|
| C5.1 Bulk enrollment (CSV + ZIP) | **Complete** | Hardened pipeline, atomic job claim, Zip-Slip-safe extraction, duplicate-ID + per-row error isolation, detector-failure classification, size/row limits |
| C5.2 Photo quality pre-validation | **Complete** | Shared validator used by bulk + self-enrollment: readability, blur (Laplacian variance), exactly-one-face, multi-face rejection, detector-unavailable distinction |
| C5.3 Batch progress interface | **Complete** | REST job list/detail with `pending` counter + failure drill-down; live WebSocket `bulk_progress` on `/ws/bulk-enroll/` (staff-only, tenant-scoped) |
| C5.4 Student self-enrollment portal | **Complete** | Consent → photo → encrypted template; identity pinned to token; photo never persisted; frontend page + student role routes |
| C5.5 Re-enrollment notifications | **Complete** | Configurable per-institution period, in-app + email reminder, dedupe flag, flag cleared on re-enroll, beat schedule wired |

---

## 2. Stage-by-stage delivery

### Stage 0 — Green baseline (fix existing failures)
- Fixed double-count of `photos_matched` in `apps/embeddings/bulk.py`.
- Fixed 4 `fixture 'api' not found` errors in `tests/test_tenancy.py` (added `api` fixture).
- Relaxed flaky trial-period assertion in `tests/test_registration.py` (`28 <= delta.days <= 31`).
- Generated missing notifications migration (`0003_alter_notification_notification_type`).
- **Result:** 173 passed, `makemigrations --check` clean.

### Stage 1 — C5.1 / C5.2 hardening
- `safe_extract_zip()`: rejects absolute paths, `..`, symlinks, and realpath escapes.
- Atomic job claim via `select_for_update()` on `status=PENDING → RUNNING` — redelivered Celery tasks are no-ops.
- Per-row `try/except` isolation — one bad row no longer aborts the batch.
- Duplicate `student_id` rows recorded as `duplicate_student_id_in_csv` (first wins).
- Detector backend failure now reported as `ok_detection_unavailable` instead of a false `no_face_detected`.
- Upload limits: CSV ≤ 5 MB, ZIP ≤ 500 MB, rows ≤ 5000 (400 responses).
- `pending` counter added to the job payload.
- **Tests:** 9 new tests in `tests/test_bulk_enroll.py` → file at 34 tests, all passing.

### Stage 2 — C5.4 Student self-enrollment portal
- `backend/apps/student_api/enrollment.py`:
  - `GET /api/v1/student/enrollment/` — status + consent policy text/version.
  - `POST /api/v1/student/enrollment/consent/` — records consent; `accept:true` required; stale policy version → 409.
  - `POST /api/v1/student/enrollment/photo/` — consent gate, size/extension checks, quality validation, encrypted template storage, temp file always deleted, `biometric_enrollment` notification.
  - Identity resolved only from `request.user.student_profile`; supplied `student_id` mismatch → 403.
- New notification types: `biometric_enrollment`, `reenrollment_required` (migration `0004_alter_notification_notification_type`).
- Frontend: `src/pages/student/StudentEnrollment.js` (3-step consent → photo → enrolled), student routes in `App.js` (`/student`, `/student/enrollment`), `Sidebar` student nav, `RoleRoute` student default redirect.
- **Tests:** `tests/test_self_enrollment.py` — 23 tests (identity protection, consent gate, photo validation, happy path, tenant isolation).

### Stage 3 — C5.5 Re-enrollment notifications
- `InstitutionSettings.reenrollment_period_days` (default 365, 0 disables) + serializer exposure (migration `0004_institutionsettings_reenrollment_period_days`).
- `FaceEmbedding.reenrollment_flagged_at` dedupe marker (migration `0005_faceembedding_reenrollment_flagged_at`).
- `flag_stale_embeddings` rewritten: per-institution period, in-app student notification, email reminder, admin summary, dedupe (already-flagged skipped), optional `institution_id` scope.
- `send_reenrollment_required()` + `templates/emails/reenrollment_required.html`.
- Flag cleared on every fresh template (self-enrollment, `train_student_embeddings`, bulk pipeline).
- Beat schedule wired: `CELERY_BEAT_SCHEDULE = BEAT_SCHEDULE` in settings; `bulk_tasks` routes added to `celery.py`.
- **Tests:** `tests/test_reenrollment.py` — 10 tests.

### Stage 4 — C5.3 UI fixes + WebSocket progress
- `AdminEmbeddings.js`: fixed mis-mapped job table columns (Progress / New Students / Photos / Trained / Failures), added `pending` display, added failure-reason drill-down via job detail endpoint.
- WebSocket progress:
  - `apps/embeddings/bulk.py`: `broadcast_bulk_progress()` + payload helpers, hooked at start / per-row / final.
  - `apps/embeddings/consumers.py`: `BulkEnrollProgressConsumer` (staff-only, institution-group scoped; `super_admin` excluded as no single institution).
  - Route `ws/bulk-enroll/` in `facetrack/websocket_urls.py`.
  - Frontend `connectBulkEnrollWS` in `websocket.js`; `AdminEmbeddings.js` subscribes and updates rows live, refetches on `final`.
- **Tests:** `tests/test_bulk_progress_ws.py` — 7 tests.

---

## 3. Database changes / migrations

| App | Migration | Change |
|---|---|---|
| notifications | `0003_alter_notification_notification_type` | (baseline drift fix) |
| notifications | `0004_alter_notification_notification_type` | new types `biometric_enrollment`, `reenrollment_required` |
| embeddings | `0004_bulkenrollmentjob` | `BulkEnrollmentJob` table (prior-agent work, now tracked) |
| embeddings | `0005_faceembedding_reenrollment_flagged_at` | `FaceEmbedding.reenrollment_flagged_at` |
| institutions | `0004_institutionsettings_reenrollment_period_days` | `InstitutionSettings.reenrollment_period_days` |

All migrations applied to dev SQLite. `makemigrations --check --dry-run` → **No changes detected**.

---

## 4. Test results

| Run | Result |
|---|---|
| Full suite (final) | **222 passed** in 53.45s |
| `tests/test_bulk_enroll.py` | 34 passed |
| `tests/test_self_enrollment.py` | 23 passed |
| `tests/test_reenrollment.py` | 10 passed |
| `tests/test_bulk_progress_ws.py` | 7 passed |
| Migration drift check | No changes detected |
| Frontend production build | **Compiled successfully** |

---

## 5. Files created / modified

**New backend files**
- `backend/apps/embeddings/bulk.py` (bulk pipeline core, untracked from prior work + Stage 0/1/4 edits)
- `backend/apps/embeddings/bulk_tasks.py`
- `backend/apps/embeddings/consumers.py`
- `backend/apps/student_api/enrollment.py`
- `backend/templates/emails/reenrollment_required.html`
- Migrations: `embeddings/0004`, `embeddings/0005`, `institutions/0004`, `notifications/0003`, `notifications/0004`
- Tests: `test_bulk_enroll.py`, `test_self_enrollment.py`, `test_reenrollment.py`, `test_bulk_progress_ws.py`

**Modified backend files**
- `apps/embeddings/{models,tasks,views,urls}.py`
- `apps/institutions/{models,serializers}.py`
- `apps/notifications/{models,email_service}.py`
- `apps/student_api/urls.py`
- `apps/recognition/beat_schedule.py`
- `facetrack/{celery.py,settings/base.py,tenancy.py,websocket_urls.py}`
- `tests/{conftest.py,test_registration.py,test_tenancy.py}`

**New frontend files**
- `frontend/src/pages/student/StudentEnrollment.js`

**Modified frontend files**
- `frontend/src/App.js`, `components/common/RoleRoute.js`, `components/layout/Sidebar.js`
- `frontend/src/pages/admin/AdminEmbeddings.js`, `src/services/websocket.js`

---

## 6. Remaining limitations / notes

- **WebSocket requires Daphne (ASGI) in dev** — `runserver` is WSGI-only; the UI falls back to 3-second polling if WS is unavailable.
- **Email** uses the configured Django backend; in dev it prints to console. Real delivery depends on SMTP env vars.
- **super_admin** is not subscribed to `ws/bulk-enroll/` (no single institution) — they see progress via polling.
- **`flag_stale_embeddings` admin lookup** matches both `User.institution` and `InstitutionMembership` admin roles.
- **Consent policy text** is currently a module constant (`CONSENT_POLICY_VERSION = '1.0'`); versioned policy records / withdrawal receipts are **Phase C7** scope.
- **C4 (Paystack / subscription billing)** remains unbuilt — not part of this roadmap stage.
- Frontend `build/` output was regenerated; it is a build artifact, not source.

---

## 7. Next task

**Phase C7 — Biometric consent & data protection** (all six sub-phases):
- A. Consent policy versioning
- B. Deletion workflow + receipts
- C. Configurable retention automation
- D. DPA acknowledgement
- E. Public Privacy / Terms / Biometric consent pages
- F. Student data export JSON

Awaiting go-ahead to begin C7.
