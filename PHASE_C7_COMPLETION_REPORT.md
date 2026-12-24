# Phase C7 — Completion Report

**Project:** FaceTrack Attendance API
**Date:** 2026-12-19
**Scope:** C7-A consent policy versioning · C7-B deletion workflow + receipts · C7-C configurable retention automation · C7-D DPA acknowledgement · C7-E public Privacy/Terms/Biometric-consent pages · C7-F student data export JSON

---

## 1. Summary of what was implemented

| Sub-feature | Status | Notes |
|---|---|---|
| C7-A Consent policy versioning | **Complete** | Append-only version registry (`1.0`, `2.0`; current `2.0`), consent records store `policy_version` + verbatim `policy_text_snapshot`, evidence + reconsent-needed endpoints, stale version → 409 |
| C7-B Deletion workflow + receipts | **Complete** | One audited entry point (`erase_student_data`) + immutable `DataDeletionReceipt` issued on consent withdrawal, admin erase, student self-delete, retention purge |
| C7-C Configurable retention automation | **Complete** | Per-institution `attendance_retention_days` / `student_data_retention_days` (0 = keep), Celery tasks + beat schedule, retention config API |
| C7-D DPA acknowledgement | **Complete** | `DPA_VERSION = 1.0`, per-institution acknowledgement recorded on `InstitutionSettings` + audited, version mismatch → 409 |
| C7-E Public policy pages | **Complete** | Unauthenticated `/public/consent-policy/` + `/public/dpa/` endpoints; standalone `/privacy`, `/terms`, `/biometric-consent` pages |
| C7-F Student data export JSON | **Complete** | `GET /api/v1/student/data/export/` — profile, consent evidence, attendance, notifications, deletion receipts; never includes template bytes or photos |

---

## 2. Sub-phase detail

### C7-A — Consent policy versioning
- `backend/apps/embeddings/consent_policy.py` (new): append-only `POLICY_VERSIONS` registry (v1.0 initial, v2.0 adds retention/deletion-receipt/data-export rights), `CURRENT_VERSION = '2.0'`, `get_policy()`, `current_policy()`, `is_current()`.
- `BiometricConsent` gained `policy_version` and `policy_text_snapshot`; `grant()` now defaults to the current policy and stores version + verbatim text.
- Self-enrollment consent (`apps/student_api/enrollment.py`) now sources the policy from the registry, records version + snapshot, and rejects a stale `policy_version` with 409. Status payload adds `recorded_policy_version` and `needs_reconsent`.
- Endpoints: `GET /embeddings/consent-policy/`, `GET /embeddings/consent/<student_id>/evidence/`, `GET /embeddings/consent/reconsent-needed/`.

### C7-B — Deletion workflow + receipts
- `backend/apps/embeddings/deletion.py` (new): `erase_student_data()` (templates + `StudentPhoto` files/rows, resets `embedding_trained`, optional profile delete, issues receipt) and `issue_deletion_receipt()` (receipt number `DEL-<date>-<8hex>`, audit log `biometric_data_deleted`).
- `DataDeletionReceipt` model (immutable; keeps only non-sensitive identifier + institution; FK `SET_NULL` so it survives profile deletion). Triggers: `consent_withdrawn`, `admin_delete`, `student_request`, `retention_purge`.
- `BiometricConsent.withdraw()` now deletes templates, resets the flag, and issues a `consent_withdrawn` receipt.
- Endpoints: `POST /embeddings/students/<student_id>/erase/`, `GET /embeddings/deletion-receipts/`, `GET /embeddings/deletion-receipts/<receipt_number>/`, `POST /student/data/delete/`.
- **Bug fixed during testing:** `erase_student_data(delete_profile=True)` previously deleted the student before creating the receipt, so the receipt's `student` FK pointed at a deleted row (Django refused to save it). Identity (`institution_id`, `student_identifier`) is now captured up front, the profile is deleted first, then the receipt is issued with `student=None` + the captured identifier.

### C7-C — Configurable retention automation
- `backend/apps/embeddings/retention.py` (new): `purge_expired_attendance()` (deletes `AttendanceRecord` older than `attendance_retention_days` per institution) and `purge_inactive_student_data()` (erases inactive students past `student_data_retention_days` via `erase_student_data(trigger='retention_purge', delete_profile=True)`). Both idempotent, `0` = keep.
- `InstitutionSettings` gained `attendance_retention_days` (default 0) and `student_data_retention_days` (default 0).
- Beat schedule (`apps/recognition/beat_schedule.py`): `purge-expired-attendance` (03:30), `purge-inactive-student-data` (04:00), both on the `retention` queue.
- Endpoint: `GET/PUT /embeddings/retention/` (validates non-negative ints, audits `retention_config_updated`).

### C7-D — DPA acknowledgement
- `backend/apps/embeddings/dpa.py` (new): `DPA_VERSION = '1.0'`, summary + clauses, `dpa_payload()`, `acknowledge_dpa()` (records on `InstitutionSettings`, audits `dpa_acknowledged`, raises on version mismatch).
- `InstitutionSettings` gained `dpa_acknowledged`, `dpa_acknowledged_at`, `dpa_acknowledged_by`, `dpa_version`, `consent_policy_version`.
- Endpoints: `GET /embeddings/dpa/`, `POST /embeddings/dpa/acknowledge/`.

### C7-E — Public policy pages
- Backend: `GET /api/v1/public/consent-policy/` (current + all versions, `?version=` for a specific one), `GET /api/v1/public/dpa/` — both `AllowAny`, `authentication_classes = []`.
- Frontend: `src/pages/public/PolicyPages.js` — standalone layout with `/privacy`, `/terms`, `/biometric-consent` (and `/biometric-consent/:version`). Consent policy + DPA content is fetched live from the public API so the wording shown matches the recorded evidence. Links added to the login page footer and the student enrollment consent card.

### C7-F — Student data export JSON
- `backend/apps/student_api/data_export.py` (new): `build_student_export()` returns `exported_at`, `student`, `biometric` (consent state/version/text, `has_face_template`, `template_count`), `attendance`, `notifications`, `deletion_receipts`. Never includes encrypted vectors or photos.
- Endpoint: `GET /api/v1/student/data/export/` (student-only).

### Frontend admin/student UI
- `src/pages/admin/AdminDataProtection.js` — DPA status + acknowledge, retention configuration, re-consent-needed list, deletion receipts list. Route `/admin/data-protection`, sidebar entry.
- `src/pages/student/StudentPrivacy.js` — download JSON export, delete biometric data (with confirmation + receipt number). Route `/student/privacy`, sidebar entry.

---

## 3. Database changes / migrations

| App | Migration | Change |
|---|---|---|
| institutions | `0005_institutionsettings_attendance_retention_days_and_more` | 7 fields on `InstitutionSettings`: `attendance_retention_days`, `student_data_retention_days`, `dpa_acknowledged`, `dpa_acknowledged_at`, `dpa_acknowledged_by`, `dpa_version`, `consent_policy_version` |
| embeddings | `0006_biometricconsent_policy_text_snapshot_and_more` | `BiometricConsent.policy_version` + `policy_text_snapshot`; new `DataDeletionReceipt` table (`data_deletion_receipts`) |

Both migrations applied to dev SQLite. `makemigrations --check --dry-run` → **No changes detected**.

---

## 4. Test results

| Run | Result |
|---|---|
| Full suite (final) | **266 passed** in 68.09s |
| `tests/test_c7_data_protection.py` (new) | 44 passed |
| `tests/test_self_enrollment.py` | 23 passed (updated to use `CURRENT_VERSION` instead of hard-coded `1.0`) |
| Migration drift check | No changes detected |
| `manage.py check` | System check identified no issues |
| Frontend production build | **Compiled successfully** |

C7 test coverage (44 tests) spans: registry/versioning, versioned grant + snapshot, evidence endpoint (incl. 404 + tenant scoping), reconsent-needed list, stale-version 409, self-consent version recording, status `needs_reconsent`; withdrawal → template delete + receipt, `erase_student_data` (templates + photos + receipt), admin erase endpoint + tenant scoping, student self-delete (with/without consent), receipt list/detail scoping, deletion audit, receipt surviving profile deletion; attendance purge (window vs. keep-forever), inactive-student purge (eligible / active / recent / disabled), retention config roundtrip + validation + admin gate; DPA status / acknowledge / wrong-version 409 / admin gate; public consent-policy + DPA endpoints (no auth, specific version, unknown 404); export content, no-template-bytes, receipts, role gate, own-data-only.

---

## 5. Files created / modified

**New backend files**
- `backend/apps/embeddings/consent_policy.py`
- `backend/apps/embeddings/deletion.py`
- `backend/apps/embeddings/retention.py`
- `backend/apps/embeddings/dpa.py`
- `backend/apps/embeddings/c7_views.py`
- `backend/apps/student_api/data_export.py`
- Migrations: `embeddings/0006_...`, `institutions/0005_...`
- Tests: `backend/tests/test_c7_data_protection.py`

**Modified backend files**
- `apps/embeddings/models.py` (consent version fields, `DataDeletionReceipt`, `withdraw()` receipt)
- `apps/embeddings/urls.py` (C7 admin routes)
- `apps/institutions/models.py` (C7 settings fields)
- `apps/student_api/enrollment.py` (registry-sourced consent, `StudentDataExportView`)
- `apps/student_api/urls.py` (`data/export/`, `data/delete/`)
- `apps/recognition/beat_schedule.py` (two retention entries)
- `facetrack/urls.py` (public consent-policy + dpa routes)
- `tests/test_self_enrollment.py` (version-agnostic assertions)

**New frontend files**
- `frontend/src/pages/public/PolicyPages.js`
- `frontend/src/pages/admin/AdminDataProtection.js`
- `frontend/src/pages/student/StudentPrivacy.js`

**Modified frontend files**
- `frontend/src/App.js` (public policy routes, `/admin/data-protection`, `/student/privacy`)
- `frontend/src/components/layout/Sidebar.js` (admin + student nav entries)
- `frontend/src/pages/auth/LoginPage.js` (public policy links)
- `frontend/src/pages/student/StudentEnrollment.js` (link to full consent policy)

---

## 6. Remaining limitations / notes

- **Retention tasks are operational automation, not a legal compliance certification** — they enforce the institution's configured windows; the DPA/consent wording is operational text and is not legal advice.
- **Retention automation runs via Celery Beat**; in dev (no Redis) Celery runs eager and the beat entries only fire under a running beat scheduler. The tasks themselves are directly callable and tested.
- **`consent_policy_version` on `InstitutionSettings`** is available for per-institution tracking but is not yet auto-populated when a new policy version is published — the reconsent-needed endpoint derives staleness directly from each consent's recorded `policy_version`.
- **Data export is JSON-only** and capped (500 attendance, 200 notifications); it intentionally excludes encrypted templates and photos.
- **Deletion receipts are immutable evidence** (identifier + counts only) and survive student profile deletion via `SET_NULL`.
- **C4 (Paystack / subscription billing)** remains unbuilt — outside this roadmap stage.
- Frontend `build/` output was regenerated; it is a build artifact, not source.

---

## 7. Next task

Phase C7 is complete. No further sub-phases were specified in this stage. Candidate follow-ups (not started, pending direction):
- C4 — Paystack billing / subscription enforcement.
- Optional: auto-stamp `InstitutionSettings.consent_policy_version` on policy publication and surface a "policy updated — review" banner to institution admins.
