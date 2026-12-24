# Stage 1 Audit — Consolidation, Security Hardening & UX Update

**Date:** 2026-12-19
**Checkpoint:** commit `eb384d1` (tag `checkpoint-pre-consolidation`) — all C5/C7 + landing page work committed before any change.
**Baseline tests:** backend `232 passed` (`tests/test_bulk_enroll.py` excluded — see Limitations); `makemigrations --check` → no pending model changes.
**This document is read-only audit output. No application files were modified in Stage 1.**

---

## 1. Existing functionality (verified by reading code)

| Area | What exists | State |
|---|---|---|
| Public landing page | 15 files in `frontend/src/pages/public/landing/` | Working (built earlier) |
| JWT auth | `LoginView`, `TokenRefreshView`, `LogoutView`, `ChangePasswordView`; axios 401 refresh; Redux `authSlice` | Working; **no rate limiting, no MFA, no forgot-password** |
| WebSocket | 4 consumers (`session`, `notifications`, `admin/monitor`, `bulk-enroll`), JWT query-param middleware, reconnect/backoff client | Working; `AttendanceSessionConsumer` allows only `super_admin` + the session's own lecturer — a `school_admin` opening a session gets close code 4003 |
| Multi-tenancy | `facetrack/tenancy.py` (`resolve_institution`, `get_institution_queryset`, `require_institution`), `InstitutionMembership` | Working; operational gate blocks `PENDING_VERIFICATION`/`SUSPENDED`/`ARCHIVED` for non-super-admins |
| Institution registration (C3) | `POST /register/`, `GET /register/verify/<token>/`, `GET/PATCH /register/onboarding/` | Working but **auto-activates trial on email click** — must be replaced by controlled lifecycle |
| Onboarding wizard | 5-step, `PATCH /register/onboarding/` | Working |
| Bulk enrollment (C5) | `bulk.py`, `bulk_tasks.py`, WS progress, jobs endpoints, UI in `AdminEmbeddings.js` | Working (sandbox limitation on test cleanup only) |
| Data protection (C7) | consent policy versions, reconsent, deletion receipts, DPA, retention, student export/delete, `AdminDataProtection.js` | Working |
| Attendance | policies, interval engine, pending verification, `OverrideAttendanceView` (`POST /attendance/records/{id}/override/`), finalize | Backend working; **override has no frontend UI** |
| Recognition | `UnknownFaceListView`, `MarkUnknownFaceReviewedView` (`POST /recognition/unknown-faces/{id}/review/`) | Backend works; **frontend read-only, no review action, no student matching** |
| Cameras / edge (C6) | `CameraSource` (health_status, last_heartbeat_at, api_key hash/hint), `CameraApiKeyView`, `CameraTestView`, heartbeat + submit-frame (X-Camera-Key), edge agent 1.0.0 | Working; **no `frames_per_minute`, `agent_version`, `last_error` fields; no update/rotate UX** |
| Integration (SMS) | `SMSConnection` (encrypted API key, adapter types rest/simulated/csv/mock), health, full sync, sync runs | Backend working; **frontend is read-only — cannot add connection, configure, map fields, test, rotate key; serializer exposes no key fields at all** |
| Reporting | analytics, student/course/department summaries, eligibility, CSV export (JWT-protected) | Working; **frontend CSV export uses `window.open('/api/v1/...')` without token → 401** |
| Audit | `AuditLog`, `AuditLogMiddleware`, `AuditService.log`, `AdminDashboardView`, `SystemHealthView` | Working |
| Roles | 7 `User.Role` values; `facetrack/permissions.py` with `HasInstitutionRole` etc. | Working; **`department_admin` has a dead `/dept` redirect loop and no department scoping anywhere** |
| Student self-service | `StudentEnrollment`, `StudentPrivacy`, `/student/*` API | Working |

## 2. Broken functionality (confirmed)

1. **`department_admin` redirect loop.** `RoleRoute.DEFAULT_ROUTE.department_admin = '/dept'`; `/dept` is not registered in `App.js`; `*` → `/login`; `AuthLayout` redirects any authenticated user to `/lecturer`; `RoleRoute` for `STAFF_ROLES` redirects `department_admin` back to `/dept` → loop. `Sidebar.deptAdminNav` links to `/dept/*` (also 404→`/login`→`/lecturer`→`/dept`).
2. **`AuthLayout` ignores role** — `super_admin` goes to `/admin` not `/platform`; `student`, `technical_operator`, `attendance_officer` all go to `/lecturer` (student has no `/lecturer` access → bounces to `/student/enrollment` via `RoleRoute`, so it "works" by accident; `technical_operator` bounces to `/admin/cameras`).
3. **`AdminDashboard` Quick Actions** — 4 buttons call `api.post(...)` with no `.then`, no toast, no loading/disabled state; failures are unhandled promise rejections.
4. **`AdminReports.handleExport`** — `window.open('/api/v1/reporting/courses/{id}/export/')`: wrong base (ignores `REACT_APP_API_URL`), no `Authorization` header → 401; no loading/error handling.
5. **`PolicyPages.js`** — literal `\u2019` / `\u201c` escapes inside JSX text (lines 34, 52, 109, 110, 124) render as backslash sequences instead of ’ “ — only in string literals do they decode.
6. **`LecturerSession.js` line 79** — `new Audio('/alert.mp3').play()`; `frontend/public/alert.mp3` does not exist → 404. (The `try/catch` does not catch the async play rejection.)
7. **Attendance override** — endpoint exists, permission `IsAdminOrLecturer`, audit logged in `AttendanceService.override_record`; **no UI anywhere**.
8. **Unknown-face review** — `MarkUnknownFaceReviewedView` only marks `reviewed=True` + `notes`; **no UI**, no confirm/reject semantics, no student matching (and must not auto-assign).
9. **Forgot password** — no endpoint, no page, no token model. `django.contrib.auth` password reset views are not wired.
10. **`SyncRunHistory` column mislabels** — "Created"/"Updated" columns show `records_created`/`records_updated` (minor).
11. **`InstitutionMembershipListView`** — `POST /institutions/memberships/` lets any authenticated user create a membership with an arbitrary `role` for any user (serializer exposes `user`, `role`, `institution` as writable; view only resolves institution). **Privilege escalation hole** → replaced by invitation-only flow.
12. **`UserCreateSerializer`** — `POST /users/` (`IsSuperAdmin` = school_admin allowed) accepts `role` freely, including `super_admin`, and does not set `institution` → school admin can create a platform super admin. **Privilege escalation hole** → must be closed in Stage 3/4.

## 3. Incomplete functionality (relative to the new prompt)

- Registration lifecycle `INTAKE → PENDING_APPROVAL → PROOF_VERIFIED → APPROVED → TRIAL_ACTIVE` (+ REJECTED, SUSPENDED, EXPIRED): only `pending_verification / trial / active / suspended / archived` exist; `verify()` jumps straight to TRIAL. No application model, no proof/referral codes, no human approval, no per-application DPA record.
- Staff invitations: none. `InstitutionMembershipListView` is the only "join" path (open, see above).
- Rate limiting: `django-ratelimit` is in requirements but **not configured anywhere** (no `DEFAULT_THROTTLE_CLASSES`, no decorators).
- MFA: nothing. `pyotp`/`qrcode` not installed; `Pillow` is.
- Recent-authentication ("step-up") for key/secret rotation: nothing.
- RBAC: 7 roles, no permission flags (`can_start_sessions`, `can_verify_attendance`, `can_override_attendance`, `can_view_reports`), no department scoping on any queryset (`Course.department`, `Student.department` exist; `InstitutionMembership.department` exists and is unused). `IsLecturer` grants `lecturer` access to **all** institution courses/sessions (not just assigned).
- Routing: flat `/admin/*`, `/lecturer/*`, `/platform/*`; no `/app/*` workspace routes, no `/forbidden`, no pending/suspended page, no `/register/institution`, `/register/invitation/:token`, `/forgot-password`, `/reset-password/:token`.
- Five workspaces: not built. Current pages are 24 separate admin/lecturer pages (all < 370 lines, several read-only stubs).
- `recharts` installed, unused.
- Camera fields for the fleet table (`frames_per_minute`, `agent_version`, `last_error`) do not exist on `CameraSource`.
- SMS connection serializer does not accept/rotate credentials; no field-mapping model; no UI to create connections.
- Institution status restrictions are enforced by `require_institution` only on "create resource" paths; read endpoints still work for non-operational institutions, and the frontend has no status gate.

## 4. Files requiring modification (by stage)

**Stage 2 (bug fixes)**
- `frontend/src/App.js`, `frontend/src/components/common/RoleRoute.js`, `frontend/src/layouts/AuthLayout.js`, `frontend/src/pages/auth/LoginPage.js`, `frontend/src/components/layout/Sidebar.js` (routing/defaults)
- `frontend/src/pages/admin/AdminDashboard.js`, `frontend/src/pages/admin/AdminReports.js`, `frontend/src/services/api.js` (blob download helper)
- `frontend/src/pages/public/PolicyPages.js`, `frontend/src/pages/lecturer/LecturerSession.js` (+ `frontend/public/alert.mp3` or Web Audio beep)
- `frontend/src/pages/admin/AdminUnknownFaces.js` (+ `backend/apps/recognition/views.py`, `serializers.py`)
- new `frontend/src/pages/admin/AdminAttendanceRecords.js` (override drawer) or inside Live Session workspace
- `backend/apps/authentication/{urls,views}.py` + new reset token model/migration; new frontend `ForgotPasswordPage`, `ResetPasswordPage`
- new `frontend/src/pages/errors/{ForbiddenPage,InstitutionPendingPage,NotFoundPage}.js`

**Stage 3 (registration & auth hardening)**
- `backend/apps/institutions/models.py` (+ migration): `InstitutionApplication` (or fields on `Institution`), `Invitation`, `ProofCode/ReferralCode`; status choices extension (add `pending_approval`, `proof_verified`, `approved`, `rejected`, `expired`, `trial_active` — keeping existing `pending_verification/trial/active/suspended/archived` mapped for compatibility).
- `backend/apps/institutions/registration.py`, `registration_urls.py`, `serializers.py`, `views.py`
- `backend/apps/authentication/views.py`, `facetrack/settings/base.py` (throttles)
- new `backend/apps/authentication/mfa.py` (TOTP using `hmac`/`hashlib` + `Pillow` QR, or install `pyotp`/`qrcode` — see Dependencies), `MFA` fields on `User` (+ migration)
- `backend/apps/users/views.py`/`serializers.py` (close role-escalation holes)
- `backend/apps/institutions/views.py` (`InstitutionMembershipListView` → invitation-only)
- `backend/facetrack/tenancy.py` (institution state gate on reads too)
- frontend: `RegisterPage.js` (→ `/register/institution` intake), new `AcceptInvitationPage.js`, `VerifyEmailPage.js`, MFA challenge step in `LoginPage.js`, MFA enrolment UI

**Stage 4 (RBAC & routing)**
- `backend/facetrack/permissions.py` (permission flags, `RoleScope`), `backend/facetrack/tenancy.py` (department filter), views across `courses`, `sessions`, `attendance`, `reporting`, `students`, `cameras`, `integration`, `audit`, `embeddings` (lecturer → assigned courses only; dept-scoped admins → own department)
- `frontend/src/App.js` (centralised route table, `/app/*` aliases, `/forbidden`), `RoleRoute.js`, `AuthLayout.js`, `Sidebar.js` (nav reflects permissions)

**Stage 5 (five workspaces)**
- new `frontend/src/pages/app/` : `AppLayout.js`, `CommandCenter.js`, `LiveSessionStudio.js`, `AcademicSyncHub.js` (4 tabs), `DeviceEdgeFleet.js`, `ComplianceExports.js`; reused existing pages as tab content where they work (`AdminEmbeddings`, `AdminPolicy`, `AdminIntegrations`, `AdminDataProtection`, `AdminReports`, `AdminTimetables`, `AdminCourses`, `AdminCameras`, `LecturerSession`)
- `frontend/src/App.js`, `Sidebar.js`

**Stage 6 (integration & camera polish)**
- `backend/apps/cameras/models.py` (+ migration: `frames_per_minute`, `agent_version`, `last_error`, `last_frame_at`), `views.py`/`serializers.py` (heartbeat accepts diagnostics), `edge_agent/capture.py` (send version/diagnostics), `frontend` Device drawer
- `backend/apps/integration/models.py` (+ migration: `field_mapping` JSON, `api_key_hint`), `serializers.py` (write-only `api_key`, rotate endpoint), `views.py` (rotate, test), `adapter.py` (CSV/JSON adapter), frontend connector form + mapping editor + diagnostics

**Stage 7**: tests in `backend/tests/test_*.py`, frontend build.

## 5. Potential database changes (all additive, SQLite + PostgreSQL safe)

| Migration | Model | Change |
|---|---|---|
| institutions 0006 | `Institution` | status choices extended; `application` link fields (`accreditation_ref`, `contact_name`, `proof_method`, `proof_verified_at`, `approved_at/by`, `rejected_reason`, `dpa_*` per application) |
| institutions 0006 | `InstitutionApplication` (new) | `institution` FK, `status`, `accreditation_ref`, `contact_name/email`, `referral_code`, `email_verified_at`, `proof_method`, `proof_verified_at`, `dpa_version/accepted_by/at`, `decision_by/at/reason`, timestamps |
| institutions 0006 | `Invitation` (new) | `institution`, `email`, `role`, `department` (nullable), `token_hash`, `expires_at`, `accepted_at`, `revoked_at`, `invited_by` |
| institutions 0006 | `ProofCode` (new) | `code_hash`, `institution_application`, `expires_at`, `used_at`, `kind` (invitation/referral) |
| users 0003 | `User` | `mfa_enabled`, `mfa_secret` (encrypted), `mfa_recovery_codes` (hashed list), `last_mfa_at` |
| authentication 0001 (new) | `PasswordResetToken` | `user`, `token_hash`, `expires_at`, `used_at`, `requested_ip` |
| cameras 0002 | `CameraSource` | `frames_per_minute` (PositiveSmallInt default 0), `agent_version` (CharField), `last_error` (TextField), `last_frame_at` (DateTime null) |
| integration 0002 | `SMSConnection` | `field_mapping` (JSON default dict), `api_key_hint` (CharField), `api_key_rotated_at` |
| (optional) users/institutions | `UserPermission`/flags | permission flags can be derived from role + membership (`can_start_sessions` etc.) without a table; if stored, a `InstitutionMembership.permissions` JSON is the least invasive |

No destructive changes; no existing migration edited; no DB reset.

## 6. Risks to existing features

1. **Registration rewrite** touches `tests/test_registration.py` (16 tests) and `VerifyEmailPage.js`. Existing C3 behaviour (email verification starts trial) must be replaced; tests must be rewritten to the new lifecycle. Any seeded/demo institution in `pending_verification` will now be "awaiting approval".
2. **`Institution.Status` value changes** — `is_operational`, `is_trial_active`, `verify()`, `tenancy.require_institution`, `OnboardingStatusView`, `PlatformInstitutions.js`, `seed_demo` all reference `TRIAL`/`ACTIVE`. Additive choices are safe; renaming `TRIAL`→`TRIAL_ACTIVE` would break DB rows. Plan: **add** new statuses (`pending_approval`, `proof_verified`, `approved`, `rejected`, `expired`) and keep `trial` as the stored value for trial-active (expose `TRIAL_ACTIVE` in API as an alias), OR data-migrate `trial`→`trial_active` with a reversible mapping. Decision needed — recommendation: add new choices, data-migrate `trial` → `trial_active` in the same migration with reverse mapping, update the 6 references.
3. **Closing `POST /institutions/memberships/` and `POST /users/` role escalation** — `test_tenancy.py` may use them; check before changing; `AdminUsers.js` creates users with role select (needs to keep working for school_admin but without `super_admin`).
4. **Department scoping for lecturers** — "Lecturers cannot access unassigned courses": today `Course` has no lecturer FK; assignment is via `AttendanceSession.lecturer` and `Timetable.lecturer`. Restricting `GET /courses/` to courses with a session/timetable by the lecturer could break `AdminReports` course dropdown for lecturers (they don't use it) and `LecturerSessions` (filters by `lecturer` already). Must keep `school_admin`/`super_admin` unaffected. Tests in `test_attendance.py`/`test_sessions.py` create sessions with `lecturer_fixture` and query as that lecturer — should still pass.
5. **`AttendanceSessionConsumer`** currently rejects `school_admin` (and `department_admin`, `attendance_officer`). Stage 4 will widen to `IsMonitor` roles for the same institution; no test asserts 4003 for admins (verify `test_bulk_progress_ws.py`/session WS tests first).
6. **Route consolidation** — old `/admin/*`, `/lecturer/*` URLs must remain as redirects/aliases so existing links, `LoginPage` navigation, and tests keep working. `RoleRoute` default table changes affect `LoginPage` (it hard-codes `navigate('/admin')` etc.) — centralise.
7. **Throttling** in tests: DRF `ScopedRateThrottle` uses cache; with `LocMemCache` and many tests hitting `/auth/login/` (e.g. `test_auth`?) could trip 429. Set generous test override or use `throttle_scope` only on the public endpoints and reset cache in fixtures. Check `tests/` for repeated logins.
8. **TOTP dependency**: `pyotp` and `qrcode` are not installed. Options: (a) `pip install pyotp qrcode` (pure-Python, tiny; qrcode needs Pillow which is present) — requires network + adding to `requirements.txt`; (b) implement RFC 6238 TOTP in ~40 lines with `hmac`/`hashlib`/`base64`/`struct` (no dependency) and render the `otpauth://` URI as a QR via a tiny pure-Python QR is not trivial → could show the URI + manual secret entry instead of QR. The prompt explicitly asks for **QR-code setup** → recommend installing `pyotp` + `qrcode[pil]` (both MIT/BSD, no native deps). **This is the only new dependency proposed.**
9. **Email delivery** for password reset / invitations uses existing `EMAIL_BACKEND` (console in dev, locmem in tests) — no external credentials needed; templates go under `backend/templates/emails/`.
10. **Sandbox test limitation**: `tests/test_bulk_enroll.py` fails here because the sandbox's safe-delete shim blocks `shutil.rmtree` of the job workdir (`[safe-delete][SAFE_DELETE_FAIL_CLOSED]`), not because of app code; 232 other tests pass. I will not work around the guard; I will report it as an environment limitation and can run that file if you approve disabling the sandbox for that command.
11. **Existing `db.sqlite3`** is git-ignored and has migrations applied; new migrations are additive and will apply with `migrate`.

## 7. Dependencies

- **Proposed new (backend):** `pyotp` (TOTP, RFC 6238) and `qrcode` (QR PNG/SVG for MFA enrolment; Pillow already installed). Rationale: implementing TOTP/QR by hand is error-prone and the prompt requires QR setup.
- No new frontend dependencies: `recharts` (charts), `@heroicons/react`, `react-hot-toast`, `react-webcam`, `date-fns` are already installed.
- Rate limiting uses `django-ratelimit` (already in requirements) or DRF built-in throttles (no new package).

## 8. Implementation plan (stages, in order)

| Stage | Scope | Key deliverables | Tests |
|---|---|---|---|
| 2 | Critical bug fixes | Centralised route table + default-destination resolver; `/forbidden`, `/institution-pending`, 404; remove `/dept`; Quick Actions with loading/toast/disabled; authenticated blob download helper + AdminReports; PolicyPages punctuation; replace `/alert.mp3` with Web Audio beep (no missing asset); Attendance override drawer; Unknown-face review UI (confirm/reject/notes, optional student match with explicit confirmation, never auto-assign) + backend fields; Forgot/Reset password (token model, hashed token, 1h expiry, single-use, throttled, non-enumerating response, email template, validation) | new backend tests: password reset (5–7), override permissions/audit, unknown-face review; frontend build |
| 3 | Registration & auth hardening | `InstitutionApplication` lifecycle + proof verification (email domain OR single-use hashed expiring referral/invitation code) + DPA record + email verification + human approve/reject by Platform Admin + trial activation only after all conditions; staff invitation flow (create/list/revoke/accept, single-use, expiring, role validated server-side, institution-scoped, no self-assigned privileged roles); close membership/user role-escalation holes; DRF throttles on login/refresh/reset/verify; TOTP MFA for super_admin & school_admin (enrol → QR → verify → recovery codes → disable/recover, audit logged) + login MFA challenge; step-up `reauth` (recent password re-entry within 5 min) for API-key rotation, webhook/secret rotation, institution approval | new tests: lifecycle (unverified cannot activate, email alone cannot activate, approval required, referral single-use), invitations (expire, reuse, revoke, role escalation), throttling, MFA, step-up |
| 4 | RBAC & routing | Permission flags resolver (`can_start_sessions`, `can_verify_attendance`, `can_override_attendance`, `can_view_reports`, `can_manage_devices`, `can_manage_integrations`, `can_manage_compliance`, `can_manage_staff`); role→flag map (super_admin, school_admin, lecturer/verifier, technical_operator; `department_admin` and `attendance_officer` folded as scoped variants — kept in DB for compatibility); department-scoped filtering in tenancy helpers for department_admin and membership.department; lecturer assigned-course filtering; WS consumer access widened consistently; institution state gate on all institution endpoints (pending → application status only); frontend centralized `routeConfig` + `RequireAuth`/`RequirePermission`/`RequireInstitutionState`; nav from flags | permission matrix tests (platform, school admin A/B, dept-scoped, lecturer assigned/unassigned, tech operator, student) |
| 5 | Five workspaces | `/app/overview` Command Center (stats, 2–3 Recharts charts, alerts, quick actions); `/app/sessions` Live Session Studio (reuses `LecturerSession` + roster, unknown faces, pending verification, override drawer, finalize); `/app/academic` Academic & Sync Hub (tabs: SMS connectors, Roster & Bulk ZIP, Timetables & Rooms, Policies); `/app/devices` Device & Edge Fleet; `/app/compliance` Compliance & Exports; `/platform/*` untouched except additions; legacy routes redirect | frontend build + smoke via build; backend unchanged |
| 6 | Integration & camera polish | Camera diagnostics fields + heartbeat diagnostics + drawer (details, classroom mapping, health, key rotation with step-up, connection config); SMS connection create/edit/test/sync/logs/key rotation (write-only key, hint), adapter selection (rest/simulated/csv/json/mock/custom), field mapping JSON, error diagnostics | tests: key never exposed in GET, rotation requires step-up, heartbeat stores fpm/version/error |
| 7 | Regression & security | Full backend pytest, frontend production build, permission/tenant isolation suite, update existing tests where behaviour intentionally changed | report |

**Sequencing note:** Stage 4's RBAC depends on Stage 3's invitation/membership model; Stage 5 reuses Stage 2's override/review components. I will keep legacy routes working throughout and will not touch the landing page.

---

*End of Stage 1 audit. Proceeding to Stage 2 on approval (the prompt instructs "After the audit, proceed through the stages in the specified order").*
