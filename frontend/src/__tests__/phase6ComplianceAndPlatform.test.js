import React from 'react';
import fs from 'fs';
import path from 'path';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { Provider } from 'react-redux';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { configureStore } from '@reduxjs/toolkit';
import '@testing-library/jest-dom';

import authReducer from '../store/slices/authSlice';
import uiReducer from '../store/slices/uiSlice';
import {
  ROUTE_GUARDS, WORKSPACE_TAB_GUARDS,
  canAccessRoute, isAllowedNextPath,
} from '../utils/roleRoutes';
import ConsentAndErasurePanel from '../components/compliance/ConsentAndErasurePanel';
import ComplianceReportsPanel from '../components/compliance/ComplianceReportsPanel';
import AuditAndReceiptsPanel from '../components/compliance/AuditAndReceiptsPanel';
import ComplianceWorkspace from '../pages/app/ComplianceWorkspace';
import PlatformHealthAndWebhooksPanel from '../components/platform/PlatformHealthAndWebhooksPanel';
import PlatformDashboard from '../pages/platform/PlatformDashboard';
import PlatformApplications from '../pages/platform/PlatformApplications';
import api from '../services/api';
import { downloadFile, downloadFileWithParams } from '../services/api';

jest.mock('react-hot-toast', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() },
}));

jest.mock('recharts', () => {
  const ReactLib = require('react');
  const passthrough = ({ children }) => ReactLib.createElement('div', { 'data-testid': 'recharts-mock' }, children);
  return {
    ResponsiveContainer: passthrough,
    BarChart: passthrough,
    Bar: () => null,
    PieChart: passthrough,
    Pie: passthrough,
    Cell: () => null,
    XAxis: () => null,
    YAxis: () => null,
    Tooltip: () => null,
    CartesianGrid: () => null,
    Legend: () => null,
  };
});

jest.mock('../services/api', () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
    post: jest.fn(),
    put: jest.fn(),
    patch: jest.fn(),
    delete: jest.fn(),
  },
  downloadFile: jest.fn(),
  downloadFileWithParams: jest.fn(),
  storeAuthTokens: jest.fn(),
  extractApiErrorSync: jest.fn((_, fb) => fb || 'Error'),
  extractApiError: jest.fn(async (_, fb) => fb || 'Error'),
}));

const schoolAdmin = {
  id: 'sa-1',
  email: 'admin@alpha.edu',
  full_name: 'School Admin',
  role: 'school_admin',
  institution: 'inst-1',
  permissions: {
    can_manage_compliance: true,
    can_view_reports: true,
    can_manage_devices: true,
    can_manage_integrations: true,
    can_manage_staff: true,
  },
};

const techOp = {
  id: 'tech-1',
  email: 'tech@alpha.edu',
  full_name: 'Tech Operator',
  role: 'technical_operator',
  institution: 'inst-1',
  permissions: {
    can_manage_compliance: true,
    can_view_reports: false,
    can_manage_devices: true,
    can_manage_integrations: true,
    can_manage_staff: false,
  },
};

const superAdmin = {
  id: 'sup-1',
  email: 'super@facetrack.app',
  full_name: 'Platform Super Admin',
  role: 'super_admin',
  institution: null,
  permissions: {},
};

const studentUser = {
  id: 'stu-u1',
  email: 'alice@alpha.edu',
  full_name: 'Alice Nkomo',
  role: 'student',
  institution: 'inst-1',
  permissions: {},
};

function renderWithProviders(ui, { user = schoolAdmin, route = '/compliance' } = {}) {
  const store = configureStore({
    reducer: { auth: authReducer, ui: uiReducer },
    preloadedState: {
      auth: { user, isAuthenticated: true, isInitialized: true, loading: false, institutionApplication: null },
      ui: { sidebarOpen: true },
    },
  });
  return render(
    <Provider store={store}>
      <MemoryRouter initialEntries={[route]}>
        {ui}
      </MemoryRouter>
    </Provider>
  );
}

describe('Phase 6 — /compliance & /platform Compliance, Receipts, Exports & Super Admin Console', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    downloadFile.mockResolvedValue('downloaded.json');
    downloadFileWithParams.mockResolvedValue('audit.csv');
  });

  // ── 1. Routing & RBAC guards ───────────────────────────────────────────

  test('1. /compliance and /platform route guards enforce role & report permissions cleanly', () => {
    expect(canAccessRoute(schoolAdmin, ROUTE_GUARDS['/compliance'])).toBe(true);
    expect(canAccessRoute(schoolAdmin, ROUTE_GUARDS['/compliance/reports'])).toBe(true);
    expect(canAccessRoute(techOp, ROUTE_GUARDS['/compliance/system-health'])).toBe(true);
    expect(canAccessRoute(techOp, ROUTE_GUARDS['/compliance/reports'])).toBe(false);
    expect(canAccessRoute(studentUser, ROUTE_GUARDS['/compliance'])).toBe(false);
    expect(canAccessRoute(studentUser, ROUTE_GUARDS['/platform'])).toBe(false);
    expect(canAccessRoute(schoolAdmin, ROUTE_GUARDS['/platform'])).toBe(false);
    expect(canAccessRoute(superAdmin, ROUTE_GUARDS['/platform'])).toBe(true);
    expect(canAccessRoute(superAdmin, ROUTE_GUARDS['/platform/health-webhooks'])).toBe(true);

    expect(isAllowedNextPath(schoolAdmin, '/compliance/consent')).toBe(true);
    expect(isAllowedNextPath(schoolAdmin, '/compliance/reports')).toBe(true);
    expect(isAllowedNextPath(techOp, '/compliance/reports')).toBe(false);
    expect(isAllowedNextPath(superAdmin, '/platform/invite-codes')).toBe(true);
    expect(isAllowedNextPath(schoolAdmin, '/platform/invite-codes')).toBe(false);

    const complianceTabs = WORKSPACE_TAB_GUARDS['/compliance'].map(t => t.key);
    expect(complianceTabs).toEqual(['consent', 'reports', 'audit-receipts', 'system-health']);
  });

  test('2. ComplianceWorkspace hides Reports & Eligibility tab for technical_operator', async () => {
    api.get.mockResolvedValue({ data: { data: {} } });

    renderWithProviders(
      <Routes>
        <Route path="/compliance/:tab" element={<ComplianceWorkspace />} />
        <Route path="/compliance" element={<ComplianceWorkspace />} />
      </Routes>,
      { user: techOp, route: '/compliance' }
    );

    expect(await screen.findByText('Compliance')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Consent & Erasure/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /System Health/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Reports & Eligibility/i })).not.toBeInTheDocument();
  });

  // ── 2. Consent & Evidence + Two-Step Biometric Erasure ─────────────────

  test('3. Consent & Evidence inspection and Two-Step Biometric Erasure preserving anonymized historical totals', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/embeddings/dpa/') {
        return Promise.resolve({ data: { data: { version: '1.0', is_current: true, summary: 'DPA summary', clauses: ['Clause 1'] } } });
      }
      if (url === '/embeddings/retention/') {
        return Promise.resolve({ data: { data: { media_retention_days: 7, attendance_retention_days: 0, student_data_retention_days: 0, reenrollment_period_days: 365 } } });
      }
      if (url === '/embeddings/deletion-receipts/') {
        return Promise.resolve({
          data: {
            data: [
              {
                id: 'dr-1',
                receipt_number: 'DEL-20261225-PREV01',
                student_identifier: 'ALP000',
                trigger: 'admin_delete',
                deleted_embeddings: 1,
                deleted_photos: 1,
                anonymized_historical_totals: { total_records: 5, records_preserved: 5, present_count: 4, avg_attendance_pct: 88.0 },
                created_at: '2026-12-24T10:00:00Z',
              },
            ],
          },
        });
      }
      if (url === '/embeddings/consent/reconsent-needed/') {
        return Promise.resolve({ data: { data: { count: 0, students: [] } } });
      }
      if (url === '/embeddings/consent-policy/') {
        return Promise.resolve({ data: { data: { current_version: '2.0', versions: [{ version: '2.0', effective_date: '2026-01-01', summary: 'Current biometric policy', text: 'Policy v2 text', is_current: true }] } } });
      }
      if (url === '/embeddings/consent/') {
        return Promise.resolve({
          data: {
            data: {
              current_policy_version: '2.0',
              summary: { total_students: 1, granted: 1, withdrawn: 0, pending: 0, needs_reconsent: 0, with_templates: 1 },
              results: [
                {
                  student_id: 'stu-1',
                  student_identifier: 'ALP001',
                  full_name: 'Alice Nkomo',
                  department_name: 'Computer Science',
                  consent_state: 'granted',
                  policy_version: '2.0',
                  is_current_policy: true,
                  has_face_template: true,
                  template_count: 1,
                },
              ],
            },
          },
        });
      }
      if (url === '/embeddings/consent/stu-1/') {
        return Promise.resolve({ data: { data: { student_id: 'stu-1', consent_state: 'granted', policy_version: '2.0', template_count: 1, granted_at: '2026-09-01T09:00:00Z' } } });
      }
      if (url === '/embeddings/consent/stu-1/evidence/') {
        return Promise.resolve({ data: { data: { state: 'granted', policy_version: '2.0', is_current_policy: true, recorded_by: 'admin@alpha.edu', policy_text_snapshot: 'Verbatim consent policy snapshot' } } });
      }
      if (url === '/embeddings/students/stu-1/erase-preview/') {
        return Promise.resolve({
          data: {
            data: {
              student_id: 'stu-1',
              student_identifier: 'ALP001',
              full_name: 'Alice Nkomo',
              embeddings_count: 2,
              photos_count: 1,
              will_preserve_anonymized_totals: true,
              historical_totals_to_preserve: { total_records: 4, present_count: 3, courses_count: 1, avg_attendance_pct: 85.0 },
            },
          },
        });
      }
      return Promise.resolve({ data: { data: {} } });
    });

    api.post.mockResolvedValue({
      data: {
        data: {
          status: 'deleted',
          deleted_embeddings: 2,
          deleted_photos: 1,
          receipt_number: 'DEL-20261225-ABCD1234',
          anonymized_historical_totals: { total_records: 4, records_preserved: 4, present_count: 3, avg_attendance_pct: 85.0 },
        },
      },
    });

    renderWithProviders(<ConsentAndErasurePanel />);

    expect(await screen.findByText('Alice Nkomo')).toBeInTheDocument();
    expect(screen.getByText(/5 record\(s\) kept anonymously/i)).toBeInTheDocument();

    // Inspect Consent & Evidence drawer
    fireEvent.click(screen.getByRole('button', { name: /Inspect consent/i }));
    expect(await screen.findByText('Verbatim consent policy snapshot')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Close drawer/i }));

    // Open Two-Step Biometric Erasure modal (Step 1: Preview)
    fireEvent.click(screen.getByRole('button', { name: /^Erase$/i }));
    expect(await screen.findByText(/Face templates to erase/i)).toBeInTheDocument();
    expect(screen.getByText(/4 attendance record\(s\) across 1 course\(s\) will be anonymized in-place/i)).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();

    // Advance to Step 2 and confirm with exact student ID + acknowledgement
    fireEvent.click(screen.getByRole('button', { name: /Continue to Step 2/i }));
    const confirmInput = screen.getByLabelText(/Type student ID/i);
    fireEvent.change(confirmInput, { target: { value: 'ALP001' } });
    fireEvent.change(screen.getByLabelText(/Reason \(recorded/i), { target: { value: 'Student GDPR request' } });
    fireEvent.click(screen.getByRole('checkbox'));

    fireEvent.click(screen.getByRole('button', { name: /Confirm & Erase Permanently/i }));

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith(
        '/embeddings/students/stu-1/erase/',
        expect.objectContaining({ confirm: true, confirmation_text: 'ALP001', reason: 'Student GDPR request' })
      );
    });
    expect(await screen.findByText('DEL-20261225-ABCD1234')).toBeInTheDocument();
    expect(screen.getByText(/Anonymized Historical Totals Preserved \(No PII Retained\)/i)).toBeInTheDocument();

    // Authenticated blob export of deletion receipt (zero window.open)
    fireEvent.click(screen.getByRole('button', { name: /Download Receipt JSON/i }));
    await waitFor(() => {
      expect(downloadFile).toHaveBeenCalledWith(
        '/embeddings/deletion-receipts/DEL-20261225-ABCD1234/export/',
        'DEL-20261225-ABCD1234.json'
      );
    });
  });

  // ── 3. Recharts Reports + Department/Course/Student Drill-Downs + Blob Exports ──

  test('4. ComplianceReportsPanel renders Recharts containers, drill-down drawers, and axios blob CSV exports', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/reporting/overview/') {
        return Promise.resolve({
          data: {
            data: {
              eligibility_threshold_pct: 75,
              kpis: {
                total_students: 2,
                total_courses: 1,
                total_departments: 1,
                total_records: 6,
                present_records: 4,
                anonymized_historical_records: 3,
                average_attendance_pct: 72.5,
                total_eligible: 1,
                total_ineligible: 1,
                eligibility_rate_pct: 50.0,
              },
              departments: [{ id: 'dept-1', name: 'Computer Science', course_count: 1, student_count: 2, total_records: 6, present_records: 4, average_percentage: 72.5, eligible_count: 1, ineligible_count: 1 }],
              courses: [{ id: 'crs-1', course_code: 'CS101', course_title: 'Algorithms', department_id: 'dept-1', department_name: 'Computer Science', total_students: 2, eligible_count: 1, ineligible_count: 1, eligibility_rate_pct: 50, average_percentage: 72.5 }],
              trend: [{ date: '2026-12-22', total_records: 4, present_records: 3, average_percentage: 82.0 }],
            },
          },
        });
      }
      if (url === '/students/') {
        return Promise.resolve({ data: { data: { results: [{ id: 'stu-1', student_id: 'ALP001', full_name: 'Alice Nkomo' }] } } });
      }
      if (url === '/reporting/departments/dept-1/') {
        return Promise.resolve({ data: { data: [{ course_id: 'crs-1', course_code: 'CS101', course_title: 'Algorithms', total_records: 6, present_records: 4, average_percentage: 72.5 }] } });
      }
      if (url === '/reporting/courses/crs-1/eligibility/') {
        return Promise.resolve({ data: { data: [{ student_id: 'stu-1', student_number: 'ALP001', student_name: 'Alice Nkomo', attended: 5, total_sessions: 6, average_percentage: 88.0, is_exam_eligible: true }] } });
      }
      if (url === '/reporting/students/stu-1/') {
        return Promise.resolve({ data: { data: [{ course_id: 'crs-1', course_code: 'CS101', course_title: 'Algorithms', total_sessions: 6, attended: 5, average_percentage: 88.0, is_exam_eligible: true, eligibility_threshold: 75 }] } });
      }
      return Promise.resolve({ data: { data: [] } });
    });

    renderWithProviders(<ComplianceReportsPanel />);

    expect(await screen.findByTestId('dept-recharts-container')).toBeInTheDocument();
    expect(screen.getByTestId('eligibility-pie-container')).toBeInTheDocument();
    expect(screen.getByTestId('course-eligibility-chart')).toBeInTheDocument();
    expect(screen.getByText('Anonymized Historical Records Kept')).toBeInTheDocument();

    // Summary CSV export via axios blob
    fireEvent.click(screen.getByRole('button', { name: /Export Eligibility CSV/i }));
    await waitFor(() => {
      expect(downloadFile).toHaveBeenCalledWith('/reporting/export/summary/', 'eligibility_summary.csv');
    });

    // Department drill-down drawer
    fireEvent.click(screen.getByRole('button', { name: /Computer Science \(72.5%\)/i }));
    expect(await screen.findByRole('dialog', { name: /Department drill-down/i })).toBeInTheDocument();
    expect(await screen.findByText(/CS101 — Algorithms/i)).toBeInTheDocument();

    // Click through to Course Eligibility drill-down drawer + authenticated CSV blob export
    fireEvent.click(screen.getByRole('button', { name: /Course Eligibility/i }));
    expect(await screen.findByRole('dialog', { name: /Course eligibility drill-down/i })).toBeInTheDocument();
    expect(await screen.findByText(/88%/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Export CSV/i }));
    await waitFor(() => {
      expect(downloadFile).toHaveBeenCalledWith('/reporting/courses/crs-1/export/', 'CS101_attendance.csv');
    });
    fireEvent.click(screen.getByRole('button', { name: /^Close$/i }));

    // Student attendance drill-down drawer
    fireEvent.click(screen.getByRole('button', { name: /View eligibility/i }));
    expect(await screen.findByRole('dialog', { name: /Student attendance drill-down/i })).toBeInTheDocument();
  });

  // ── 4. Audit Logs & HMAC/Ed25519 Session Receipts ──────────────────────

  test('5. AuditAndReceiptsPanel verifies Ed25519 receipt, displays supersedes_receipt_id lineage, and exports via axios blob', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/admin-monitor/session-receipts/') {
        return Promise.resolve({
          data: {
            data: {
              count: 1,
              summary: { total: 1, current_count: 1, ed25519_count: 1, hmac_count: 0, override_revisions: 1 },
              results: [
                {
                  id: 'rcpt-2',
                  receipt_number: 'RCP-20261225-V2-ABCD',
                  session_code: 'CS101-2026-01',
                  course_code: 'CS101',
                  session_date: '2026-12-24',
                  version: 2,
                  is_current: true,
                  signature_algorithm: 'Ed25519',
                  canonical_hash: 'abcdef1234567890abcdef1234567890',
                  supersedes_receipt_id: 'rcpt-1',
                },
              ],
            },
          },
        });
      }
      if (url === '/admin-monitor/session-receipts/rcpt-2/') {
        return Promise.resolve({
          data: {
            data: {
              id: 'rcpt-2',
              receipt_number: 'RCP-20261225-V2-ABCD',
              course_code: 'CS101',
              session_code: 'CS101-2026-01',
              version: 2,
              signature_algorithm: 'Ed25519',
              signing_key_id: 'ed25519:1234abcd',
              canonical_hash: 'abcdef1234567890abcdef1234567890',
              canonical_payload: { version: 2, supersedes_receipt_id: 'rcpt-1' },
              verification: { verified: true, hash_valid: true, signature_valid: true },
              chain: {
                verified: true,
                chain_valid: true,
                lineage: [
                  { id: 'rcpt-1', receipt_number: 'RCP-20261225-V1-ROOT', version: 1, is_current: false, supersedes_receipt_id: null },
                  { id: 'rcpt-2', receipt_number: 'RCP-20261225-V2-ABCD', version: 2, is_current: true, supersedes_receipt_id: 'rcpt-1' },
                ],
              },
            },
          },
        });
      }
      if (url === '/admin-monitor/audit-logs/') {
        return Promise.resolve({
          data: {
            data: {
              results: [
                { id: 'log-1', created_at: '2026-12-25T01:00:00Z', user_email: 'admin@alpha.edu', user_role: 'school_admin', action: 'SESSION_RECEIPT_ISSUED', resource_type: 'session_receipt', resource_id: 'rcpt-2', ip_address: '127.0.0.1', extra_data: { algorithm: 'Ed25519' } },
              ],
            },
          },
        });
      }
      return Promise.resolve({ data: { data: {} } });
    });
    api.post.mockResolvedValue({
      data: {
        data: {
          verification: { verified: true, hash_valid: true, signature_valid: true, signature_algorithm: 'Ed25519' },
          chain: { verified: true, chain_valid: true },
        },
      },
    });

    renderWithProviders(<AuditAndReceiptsPanel />);

    expect(await screen.findByText('RCP-20261225-V2-ABCD')).toBeInTheDocument();
    expect(screen.getAllByText('Ed25519').length).toBeGreaterThanOrEqual(1);

    // Open receipt detail & verification lineage drawer
    fireEvent.click(screen.getByRole('button', { name: /Inspect & Verify/i }));
    expect(await screen.findByText(/Cryptographically Verified/i)).toBeInTheDocument();
    expect(screen.getByText(/Root receipt \(supersedes: none\)/i)).toBeInTheDocument();

    // Re-verify signature via POST
    fireEvent.click(screen.getByRole('button', { name: /Re-verify Signature/i }));
    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith('/admin-monitor/session-receipts/rcpt-2/verify/');
    });

    // Download receipt JSON via authenticated axios blob
    fireEvent.click(screen.getByRole('button', { name: /Download Receipt JSON/i }));
    await waitFor(() => {
      expect(downloadFile).toHaveBeenCalledWith('/admin-monitor/session-receipts/rcpt-2/export/', 'RCP-20261225-V2-ABCD.json');
    });

    fireEvent.click(screen.getByRole('button', { name: /Close receipt drawer/i }));

    // Switch to Audit Logs and export CSV via authenticated axios blob
    fireEvent.click(screen.getByRole('tab', { name: /System Audit Logs/i }));
    expect(await screen.findByText('SESSION_RECEIPT_ISSUED')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Export Audit CSV/i }));
    await waitFor(() => {
      expect(downloadFileWithParams).toHaveBeenCalledWith('/admin-monitor/audit-logs/export/', expect.any(Object), 'facetrack-audit-logs.csv');
    });
  });

  // ── 5. /platform Super Admin Console ───────────────────────────────────

  test('6. /platform Health & Dead-Letter Webhook Monitor enforces no silent impersonation and supports retry/resolve', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/platform/health/') {
        return Promise.resolve({
          data: {
            data: {
              status: 'healthy',
              impersonation_enabled: false,
              security_policy: 'No silent impersonation: explicit audited controls only.',
              services: {
                database: { status: 'ok', engine: 'SQLite', vendor: 'sqlite' },
                cache: { status: 'ok', backend: 'local-memory' },
                celery: { status: 'local_mode', active_workers: 0 },
              },
              metrics: { institutions_total: 2, pending_applications: 1, active_hashed_invite_codes: 2, open_dead_letters: 1 },
            },
          },
        });
      }
      if (url === '/platform/dead-letter/') {
        return Promise.resolve({
          data: {
            data: {
              count: 1,
              summary: { total: 1, dead_letter: 1, retrying: 0, resolved: 0, affected_institutions: 1 },
              results: [
                {
                  id: 'dl-1',
                  institution_name: 'Alpha University',
                  institution_code: 'ALPHAU',
                  source_type: 'webhook',
                  event_type: 'session.finalized',
                  endpoint: 'https://sms.alpha.edu/hook',
                  error_message: 'HTTP 503 Service Unavailable',
                  attempt_count: 2,
                  status: 'dead_letter',
                  last_failed_at: '2026-12-25T02:00:00Z',
                },
              ],
            },
          },
        });
      }
      if (url === '/platform/audit-summary/') {
        return Promise.resolve({
          data: {
            data: {
              count: 1,
              impersonation_enabled: false,
              recent_actions: [
                { id: 'a-1', created_at: '2026-12-25T02:01:00Z', actor_email: 'super@facetrack.app', actor_role: 'super_admin', action: 'DEAD_LETTER_RETRIED', resource_type: 'dead_letter_webhook', resource_id: 'dl-1' },
              ],
            },
          },
        });
      }
      return Promise.resolve({ data: { data: {} } });
    });
    api.post.mockResolvedValue({ data: { data: { retried: true, dead_letter: { attempt_count: 3, status: 'retrying' } } } });

    renderWithProviders(<PlatformHealthAndWebhooksPanel />, { user: superAdmin, route: '/platform/health-webhooks' });

    expect(await screen.findByTestId('no-impersonation-banner')).toBeInTheDocument();
    expect(screen.getByText(/Impersonation Disabled/i)).toBeInTheDocument();
    expect(screen.getByText('SQLite')).toBeInTheDocument();
    expect(screen.getByText('HTTP 503 Service Unavailable')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /^Retry$/i }));
    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith('/platform/dead-letter/dl-1/retry/');
      expect(screen.getByRole('button', { name: /^Resolve$/i })).not.toBeDisabled();
    });

    fireEvent.click(screen.getByRole('button', { name: /^Resolve$/i }));
    fireEvent.change(screen.getByLabelText(/Resolution note/i), { target: { value: 'Restored upstream endpoint' } });
    fireEvent.click(screen.getByRole('button', { name: /Confirm Resolution/i }));
    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith('/platform/dead-letter/dl-1/resolve/', { resolution_note: 'Restored upstream endpoint' });
    });
  });

  test('7. /platform Hashed Invite-Code Manager creates one-time code and supports revocation', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/register/proof-codes/') {
        return Promise.resolve({
          data: {
            data: {
              results: [
                { id: 'pc-1', label: 'Campus Pilot', institution_hint: 'Gamma', uses: 0, max_uses: 1, is_valid: true, expires_at: '2026-12-28T00:00:00Z', created_at: '2026-12-25T00:00:00Z' },
              ],
            },
          },
        });
      }
      if (url === '/register/applications/') {
        return Promise.resolve({ data: { data: { results: [] } } });
      }
      return Promise.resolve({ data: { data: {} } });
    });
    api.post.mockImplementation((url) => {
      if (url === '/register/proof-codes/') {
        return Promise.resolve({ data: { data: { id: 'pc-2', code: 'RAW-ONCE-CODE-999', label: 'New Code', expires_at: '2026-12-28T00:00:00Z', max_uses: 1 } } });
      }
      return Promise.resolve({ data: { data: { id: 'pc-1', is_valid: false } } });
    });

    renderWithProviders(<PlatformApplications initialTab="codes" />, { user: superAdmin, route: '/platform/invite-codes' });

    expect(await screen.findByText(/SHA-256 hashed · 0\/1 uses/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Create referral code/i }));
    expect(await screen.findByText('RAW-ONCE-CODE-999')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Revoke code/i }));
    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith('/register/proof-codes/pc-1/revoke/');
    });
  });

  // ── 6. Zero window.open() hygiene across Phase 6 frontend source ───────

  test('8. Zero window.open() calls exist across all Phase 6 frontend components and pages', () => {
    const root = path.resolve(__dirname, '..');
    const phase6Files = [
      'components/compliance/ConsentAndErasurePanel.js',
      'components/compliance/ComplianceReportsPanel.js',
      'components/compliance/AuditAndReceiptsPanel.js',
      'components/compliance/SystemHealthPanel.js',
      'components/platform/PlatformHealthAndWebhooksPanel.js',
      'components/platform/PlatformInstitutionsPanel.js',
      'pages/app/ComplianceWorkspace.js',
      'pages/platform/PlatformDashboard.js',
      'pages/platform/PlatformApplications.js',
      'pages/platform/PlatformInstitutions.js',
      'pages/platform/PlatformAuditLogs.js',
      'pages/platform/PlatformSystemHealth.js',
    ];
    for (const rel of phase6Files) {
      const full = path.join(root, rel);
      const content = fs.readFileSync(full, 'utf-8');
      expect(content).not.toContain('window.open');
    }
  });
});
