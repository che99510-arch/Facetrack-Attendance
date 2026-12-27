import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import authReducer from '../store/slices/authSlice';
import api from '../services/api';
import AcademicWorkspace from '../pages/app/AcademicWorkspace';
import SetupAndOrgPanel from '../components/academics/SetupAndOrgPanel';
import ConnectorsSyncPanel from '../components/academics/ConnectorsSyncPanel';
import RosterBulkPanel from '../components/academics/RosterBulkPanel';
import TimetablesRoomsPanel from '../components/academics/TimetablesRoomsPanel';
import PoliciesPreviewPanel from '../components/academics/PoliciesPreviewPanel';
import { WORKSPACE_TAB_GUARDS, ROUTE_GUARDS, isAllowedNextPath, getNavForUser } from '../utils/roleRoutes';

jest.mock('react-hot-toast', () => {
  const fn = jest.fn();
  fn.success = jest.fn();
  fn.error = jest.fn();
  return { __esModule: true, default: fn };
});

function makeStore(userOverrides = {}) {
  const user = {
    id: 'sa-1',
    email: 'admin@highland.edu',
    role: 'school_admin',
    institution: 'inst-1',
    institution_status: 'active',
    institution_name: 'Highland Tech',
    permissions: {
      can_manage_staff: true,
      can_manage_integrations: true,
      can_manage_compliance: true,
      can_manage_devices: true,
    },
    ...userOverrides,
  };
  return configureStore({
    reducer: { auth: authReducer },
    preloadedState: {
      auth: {
        user,
        isAuthenticated: true,
        isInitialized: true,
        loading: false,
        error: null,
        mfaRequired: false,
        challengeToken: null,
        institutionApplication: null,
      },
    },
  });
}

describe('Phase 3 — /academics routing and consolidation', () => {
  test('/academics is registered in nav, route guards, and tab guards without extra top-level bloat', () => {
    expect(ROUTE_GUARDS['/academics']).toBeDefined();
    expect(ROUTE_GUARDS['/academics/setup']).toBeDefined();
    expect(ROUTE_GUARDS['/academics/connectors']).toBeDefined();
    expect(ROUTE_GUARDS['/academics/roster']).toBeDefined();
    expect(ROUTE_GUARDS['/academics/timetables']).toBeDefined();
    expect(ROUTE_GUARDS['/academics/policies']).toBeDefined();

    const tabKeys = WORKSPACE_TAB_GUARDS['/academics'].map((t) => t.key);
    expect(tabKeys).toEqual(['setup', 'connectors', 'roster', 'timetables', 'policies', 'staff']);

    const schoolAdmin = { role: 'school_admin', permissions: { can_manage_staff: true } };
    const lecturer = { role: 'lecturer', permissions: { can_start_sessions: true } };
    expect(getNavForUser(schoolAdmin).map((n) => n.to)).toContain('/academics');
    expect(isAllowedNextPath(schoolAdmin, '/academics')).toBe(true);
    expect(isAllowedNextPath(schoolAdmin, '/academics/setup')).toBe(true);
    expect(isAllowedNextPath(lecturer, '/academics')).toBe(false);
  });

  test('AcademicWorkspace renders consolidated tabs on /academics with DB-verified setup strip', async () => {
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/academics/setup-status/') {
        return Promise.resolve({
          data: {
            data: {
              institution_id: 'inst-1',
              institution_name: 'Highland Tech',
              total_steps: 5,
              verified_count: 2,
              verified_complete: false,
              verified_steps: [],
            },
          },
        });
      }
      if (url === '/students/') return Promise.resolve({ data: { data: { results: [], total_pages: 1 } } });
      if (url === '/institutions/departments/' || url === '/institutions/levels/') {
        return Promise.resolve({ data: { data: { results: [] } } });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });

    const store = makeStore();
    render(
      <Provider store={store}>
        <MemoryRouter initialEntries={['/academics']}>
          <Routes>
            <Route path="/academics" element={<AcademicWorkspace />} />
            <Route path="/academics/:tab" element={<AcademicWorkspace />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    expect(screen.getByTestId('academics-workspace')).toBeInTheDocument();
    expect(await screen.findByTestId('setup-readiness-strip')).toHaveTextContent(/2 \/ 5 DB-verified steps/i);
    expect(screen.getByRole('button', { name: /Setup & Org Tree/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /SMS & Sync/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Roster & Bulk ZIP/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Timetables & Rooms/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Policies$/i })).toBeInTheDocument();
    getSpy.mockRestore();
  });
});

describe('Phase 3 — Setup Wizard (5 DB-Verified Steps) & Read-Only OrgNode Tree', () => {
  test('SetupAndOrgPanel displays 5 DB-verified steps, re-verifies in DB, and renders read-only OrgNode tree', async () => {
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/academics/setup-status/') {
        return Promise.resolve({
          data: {
            data: {
              institution_name: 'Highland Tech',
              verified_count: 2,
              verified_complete: false,
              is_trial: false,
              verified_steps: [
                { key: 'sms_connection', order: 1, title: 'Connect SMS / Org Structure', verified: true, db_metric: '1 active SMS connector', action_tab: 'connectors' },
                { key: 'roster_courses', order: 2, title: 'Import Roster, Courses & Enrollments', verified: true, db_metric: '10 students, 4 courses', action_tab: 'roster' },
                { key: 'timetables_rooms', order: 3, title: 'Schedule Timetables, Sections & Rooms', verified: false, db_metric: '0 classrooms', action_tab: 'timetables' },
                { key: 'biometrics_enrollment', order: 4, title: 'Enroll Biometric Templates', verified: false, db_metric: '0 / 10 trained', action_tab: 'roster' },
                { key: 'attendance_policy', order: 5, title: 'Configure Attendance Policy', verified: false, db_metric: '0 policies', action_tab: 'policies' },
              ],
            },
          },
        });
      }
      if (url === '/institutions/org-nodes/') {
        return Promise.resolve({
          data: {
            data: {
              read_only: true,
              tree: [
                {
                  id: 'faculty:f1',
                  node_type: 'faculty',
                  name: 'Faculty of Engineering',
                  code: 'FOE',
                  student_count: 10,
                  course_count: 4,
                  children: [
                    { id: 'dept:d1', node_type: 'department', name: 'Computer Science', code: 'CS', department_id: 'd1', student_count: 10, course_count: 4 },
                  ],
                },
              ],
            },
          },
        });
      }
      return Promise.resolve({ data: { data: {} } });
    });
    const postSpy = jest.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        data: {
          institution_name: 'Highland Tech',
          verified_count: 3,
          verified_complete: false,
          verified_steps: [
            { key: 'sms_connection', order: 1, title: 'Connect SMS / Org Structure', verified: true, db_metric: '1 active SMS connector', action_tab: 'connectors' },
            { key: 'roster_courses', order: 2, title: 'Import Roster, Courses & Enrollments', verified: true, db_metric: '10 students, 4 courses', action_tab: 'roster' },
            { key: 'timetables_rooms', order: 3, title: 'Schedule Timetables, Sections & Rooms', verified: true, db_metric: '1 classroom, 2 slots', action_tab: 'timetables' },
            { key: 'biometrics_enrollment', order: 4, title: 'Enroll Biometric Templates', verified: false, db_metric: '0 / 10 trained', action_tab: 'roster' },
            { key: 'attendance_policy', order: 5, title: 'Configure Attendance Policy', verified: false, db_metric: '0 policies', action_tab: 'policies' },
          ],
        },
      },
    });

    const onNav = jest.fn();
    render(<SetupAndOrgPanel onNavigateTab={onNav} />);

    expect(await screen.findByTestId('db-verified-setup-wizard')).toHaveTextContent(/2 \/ 5 verified in DB/i);
    expect(screen.getByTestId('setup-step-sms_connection')).toHaveAttribute('data-verified', 'true');
    expect(screen.getByTestId('setup-step-timetables_rooms')).toHaveAttribute('data-verified', 'false');

    // Read-only OrgNode tree visible with lock badge
    const tree = screen.getByTestId('readonly-org-tree');
    expect(tree).toHaveTextContent(/Read-only/i);
    expect(tree).toHaveTextContent(/Faculty of Engineering/i);
    expect(tree).toHaveTextContent(/Computer Science/i);

    // Re-verify in DB hits /academics/setup-status/verify/
    fireEvent.click(screen.getByTestId('verify-db-setup-btn'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/academics/setup-status/verify/', {});
    });
    expect(await screen.findByText(/3 \/ 5 verified in DB/i)).toBeInTheDocument();

    getSpy.mockRestore();
    postSpy.mockRestore();
  });

  test('SetupAndOrgPanel manual org setup creates faculty/department/level without SMS', async () => {
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/academics/setup-status/') {
        return Promise.resolve({
          data: { data: { institution_name: 'Highland Tech', verified_count: 0,
            verified_complete: false, verified_steps: [] } },
        });
      }
      if (url === '/institutions/faculties/') {
        return Promise.resolve({ data: { data: { results: [{ id: 'f1', name: 'Science', code: 'SCI' }] } } });
      }
      return Promise.resolve({ data: { data: { results: [], tree: [] } } });
    });
    const postSpy = jest.spyOn(api, 'post').mockImplementation((url) => {
      if (url === '/academics/setup-status/verify/') {
        return Promise.resolve({ data: { data: { verified_count: 1, verified_complete: false, verified_steps: [] } } });
      }
      return Promise.resolve({ data: { data: { id: 'new-1' } } });
    });

    render(<SetupAndOrgPanel onNavigateTab={jest.fn()} />);
    expect(await screen.findByTestId('manual-org-setup')).toBeInTheDocument();

    fireEvent.change(screen.getByTestId('add-faculty-name'), { target: { value: 'Science' } });
    fireEvent.change(screen.getByTestId('add-faculty-code'), { target: { value: 'SCI' } });
    fireEvent.click(screen.getByTestId('add-faculty-btn'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/institutions/faculties/', { name: 'Science', code: 'SCI' });
    });

    fireEvent.change(await screen.findByTestId('add-department-faculty'), { target: { value: 'f1' } });
    fireEvent.change(screen.getByTestId('add-department-name'), { target: { value: 'Computer Science' } });
    fireEvent.change(screen.getByTestId('add-department-code'), { target: { value: 'CS' } });
    fireEvent.click(screen.getByTestId('add-department-btn'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/institutions/departments/',
        { name: 'Computer Science', code: 'CS', faculty: 'f1' });
    });

    fireEvent.change(screen.getByTestId('add-level-name'), { target: { value: 'Level 200' } });
    fireEvent.change(screen.getByTestId('add-level-order'), { target: { value: '2' } });
    fireEvent.click(screen.getByTestId('add-level-btn'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/institutions/levels/', { name: 'Level 200', order: 2 });
    });

    getSpy.mockRestore();
    postSpy.mockRestore();
  });
});

describe('Phase 3 — SMS Connectors, Canonical Mapping Drawer, Dry-Run Diff & Hold Guard', () => {
  test('Dry-run renders 5-DTO diff preview, 409 triggers hold alert, and JSON mapping drawer validates & saves', async () => {
    const conn = {
      id: 'conn-1',
      name: 'Banner SIS',
      adapter_type: 'simulated',
      base_url: 'http://localhost:8001',
      connection_status: 'active',
      max_enrollment_drop_pct: 20,
      field_mapping: { Person: { student_id: 'matric_no' } },
    };
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/integration/connections/') return Promise.resolve({ data: { data: [conn] } });
      if (url === '/integration/sync-runs/') return Promise.resolve({ data: { data: { results: [] } } });
      if (url === '/integration/canonical-schema/') {
        return Promise.resolve({
          data: {
            data: {
              default_mapping_config: { Person: { student_id: 'student_id' }, max_enrollment_drop_pct: 25 },
            },
          },
        });
      }
      return Promise.resolve({ data: { data: [] } });
    });

    const postSpy = jest.spyOn(api, 'post').mockImplementation((url) => {
      if (url === '/integration/connections/conn-1/dry-run/') {
        return Promise.resolve({
          data: {
            data: {
              dry_run: true,
              can_apply: false,
              hold_triggered: true,
              hold_reason: 'Sync held: incoming enrollments dropped by 60%, exceeding the max_enrollment_drop_pct guard of 20%.',
              enrollment_guard: {
                current_enrollment_count: 10,
                incoming_enrollment_count: 4,
                enrollment_drop_pct: 60,
                max_enrollment_drop_pct: 20,
                hold_triggered: true,
              },
              diff: {
                entities: {
                  OrgNode: { matched_existing: 2, incoming: 2 },
                  Person: { to_create: 1, to_update: 2, unchanged: 7 },
                  Course: { to_create: 0, to_update: 1, unchanged: 3 },
                  SectionSlot: { to_create: 1, cross_listed_count: 1 },
                  Enrollment: { to_create: 0, to_drop: 6, enrollment_drop_pct: 60 },
                },
              },
            },
          },
        });
      }
      if (url === '/integration/connections/conn-1/sync/') {
        const err = new Error('Conflict');
        err.response = {
          status: 409,
          data: {
            status: 'error',
            error: {
              details: {
                status: 'held',
                hold_reason: 'Sync held: incoming enrollments dropped by 60%, exceeding the max_enrollment_drop_pct guard of 20%.',
              },
            },
          },
        };
        return Promise.reject(err);
      }
      if (url === '/integration/connections/conn-1/validate-mapping/') {
        return Promise.resolve({
          data: {
            data: {
              valid: true,
              mapping_mode: 'canonical',
              sample_mapped: { Person: [{ student_id: 'HT001' }] },
            },
          },
        });
      }
      return Promise.resolve({ data: { data: {} } });
    });
    const patchSpy = jest.spyOn(api, 'patch').mockResolvedValueOnce({ data: { data: conn } });

    render(<ConnectorsSyncPanel />);

    expect(await screen.findByText('Banner SIS')).toBeInTheDocument();

    // 1. Dry-Run Diff Preview
    fireEvent.click(screen.getByTestId('dry-run-btn-conn-1'));
    expect(await screen.findByTestId('dry-run-diff-preview')).toHaveTextContent(/Hold Guard Triggered/i);
    expect(screen.getByTestId('dry-run-diff-preview')).toHaveTextContent(/SectionSlot \(Flat\)/i);

    // 2. Apply Sync hits 409 -> displays sync-hold-alert
    fireEvent.click(screen.getByTestId('apply-sync-btn-conn-1'));
    expect(await screen.findByTestId('sync-hold-alert')).toHaveTextContent(/Sync Held by Enrollment Drop Guard/i);

    // 3. JSON Mapping Drawer validates & saves
    fireEvent.click(screen.getByRole('button', { name: /JSON Mapping/i }));
    expect(screen.getByTestId('json-mapping-drawer')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Validate & Sample Map/i }));
    expect(await screen.findByTestId('mapping-validation-result')).toHaveTextContent(/Valid canonical mapping/i);
    fireEvent.click(screen.getByRole('button', { name: /Save Mapping Config/i }));
    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith('/integration/connections/conn-1/', expect.objectContaining({
        max_enrollment_drop_pct: 20,
      }));
    });

    getSpy.mockRestore();
    postSpy.mockRestore();
    patchSpy.mockRestore();
  });
});

describe('Phase 3 — Flat SectionSlot (Cross-Listed / Shared) & Live Sample-Session Policy Preview', () => {
  test('TimetablesRoomsPanel creates flat cross-listed SectionSlot with comma-separated course codes', async () => {
    const getSpy = jest.spyOn(api, 'get').mockImplementation(() => Promise.resolve({ data: { data: { results: [] } } }));
    const postSpy = jest.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        data: {
          id: 'sl-1',
          slot_code: 'SHARED-301',
          course_codes: ['CS301', 'MAT301'],
          section_name: 'Shared',
          day_of_week: 'wednesday',
          start_time: '10:00',
          end_time: '12:00',
          room_code: 'LT-2',
          semester: '2026-S1',
          academic_year: '2026/2027',
          is_cross_listed: true,
        },
      },
    });

    const store = makeStore();
    render(
      <Provider store={store}>
        <MemoryRouter>
          <TimetablesRoomsPanel />
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByTestId('timetables-rooms-panel')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('timetables-action-btn'));
    expect(screen.getByTestId('create-section-slot-form')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Slot code/i), { target: { value: 'SHARED-301' } });
    fireEvent.change(screen.getByLabelText(/Course codes/i), { target: { value: 'CS301, MAT301' } });
    fireEvent.change(screen.getByLabelText(/Room code/i), { target: { value: 'LT-2' } });
    fireEvent.click(screen.getByRole('button', { name: /Create Section Slot/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/timetables/sections/', expect.objectContaining({
        slot_code: 'SHARED-301',
        course_codes: ['CS301', 'MAT301'],
        room_code: 'LT-2',
      }));
    });

    getSpy.mockRestore();
    postSpy.mockRestore();
  });

  test('TimetablesRoomsPanel assigns a lecturer when creating a rigid timetable entry', async () => {
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url.startsWith('/users/')) {
        return Promise.resolve({ data: { data: { results: [
          { id: 'lec-1', full_name: 'Dr Smith', email: 'smith@univ.edu', role: 'lecturer' },
        ] } } });
      }
      if (url === '/courses/') {
        return Promise.resolve({ data: { data: { results: [
          { id: 'crs-1', course_code: 'CS101', course_title: 'Intro to CS' },
        ] } } });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });
    const postSpy = jest.spyOn(api, 'post').mockResolvedValueOnce({
      data: { data: { id: 'tt-1', course: 'crs-1', lecturer: 'lec-1' } },
    });

    render(
      <Provider store={makeStore()}>
        <MemoryRouter>
          <TimetablesRoomsPanel />
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByTestId('timetables-rooms-panel')).toBeInTheDocument();
    // Regression: the form once had no lecturer input, so every rigid
    // timetable save 400d (lecturer is required) and lecturers could never
    // be assigned to courses.
    expect(getSpy).toHaveBeenCalledWith('/users/?role=lecturer');
    fireEvent.click(screen.getByRole('button', { name: /Timetables \(/i }));
    fireEvent.click(screen.getByTestId('timetables-action-btn'));

    fireEvent.change(screen.getByLabelText(/^Course$/i), { target: { value: 'crs-1' } });
    fireEvent.change(screen.getByLabelText(/^Lecturer$/i), { target: { value: 'lec-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Create timetable entry/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/timetables/', expect.objectContaining({
        course: 'crs-1',
        lecturer: 'lec-1',
      }));
    });

    getSpy.mockRestore();
    postSpy.mockRestore();
  });

  test('PoliciesPreviewPanel renders live sample-session policy preview and re-evaluates on threshold edit', async () => {
    const existingPolicy = {
      id: 'pol-1',
      name: 'Default Policy',
      grace_period_minutes: 10,
      late_threshold_minutes: 15,
      early_departure_minutes: 10,
      absence_gap_seconds: 120,
      min_presence_ratio: 0.75,
      min_eligibility_percent: 75,
      high_confidence_threshold: 0.5,
      low_confidence_threshold: 0.35,
    };
    const getSpy = jest.spyOn(api, 'get').mockResolvedValue({
      data: { data: { results: [existingPolicy] } },
    });
    const postSpy = jest.spyOn(api, 'post').mockResolvedValue({
      data: {
        data: {
          session_duration_minutes: 60,
          boundaries: {
            present_window: '0-15 min after start',
            min_attended_minutes_required: 45,
            left_early_if_leaves_before_minute: 50,
            auto_accept_at: 0.5,
            verification_band: [0.35, 0.5],
            unknown_below: 0.35,
            exam_eligibility_min_percent: 75,
          },
          samples: [
            {
              id: 'on_time_full',
              label: 'On-time, full presence',
              attendance_status: 'present',
              attended_minutes: 56,
              eligible_minutes: 60,
              attendance_percentage: 93.33,
              cumulative_percent: 84,
              eligibility_status: 'eligible',
              reasons: ['Similarity 0.68 >= 0.50 -> auto-accepted'],
            },
            {
              id: 'late_arrival',
              label: 'Late arrival (past threshold)',
              attendance_status: 'late',
              attended_minutes: 42,
              eligible_minutes: 60,
              attendance_percentage: 70,
              cumulative_percent: 78,
              eligibility_status: 'eligible',
              reasons: ['Arrived +18m (> late threshold 15m)'],
            },
          ],
        },
      },
    });

    const store = makeStore();
    render(
      <Provider store={store}>
        <MemoryRouter>
          <PoliciesPreviewPanel />
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByTestId('live-policy-preview')).toBeInTheDocument();
    expect(await screen.findByTestId('preview-sample-on_time_full')).toHaveAttribute('data-status', 'present');
    expect(screen.getByTestId('preview-sample-late_arrival')).toHaveAttribute('data-status', 'late');

    // Change late_threshold_minutes -> triggers new live preview request!
    const callsBefore = postSpy.mock.calls.length;
    fireEvent.change(screen.getByLabelText(/Late threshold \(minutes\)/i), { target: { value: '25' } });
    await waitFor(() => {
      expect(postSpy.mock.calls.length).toBeGreaterThan(callsBefore);
    });
    const lastCall = postSpy.mock.calls[postSpy.mock.calls.length - 1];
    expect(lastCall[0]).toBe('/attendance/policies/preview/');
    expect(lastCall[1].policy.late_threshold_minutes).toBe(25);

    getSpy.mockRestore();
    postSpy.mockRestore();
  });

  test('RosterBulkPanel opens Bulk CSV & Photo ZIP drawer and lists recent bulk jobs', async () => {
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/students/') {
        return Promise.resolve({
          data: {
            data: {
              results: [{ id: 's-1', student_id: 'HT001', full_name: 'Amina Njoya', embedding_trained: true }],
              total_pages: 1,
            },
          },
        });
      }
      if (url === '/embeddings/bulk-enroll/jobs/') {
        return Promise.resolve({
          data: {
            data: {
              results: [{ id: 'j-1', csv_filename: 'sem2_roster.csv', status: 'completed', students_total: 25, students_created: 5, photos_matched: 24, embeddings_trained: 23, failures_count: 1 }],
            },
          },
        });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });

    const store = makeStore();
    render(
      <Provider store={store}>
        <MemoryRouter>
          <RosterBulkPanel />
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByText('Amina Njoya')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('open-bulk-zip-drawer-btn'));
    expect(await screen.findByTestId('bulk-zip-drawer')).toBeInTheDocument();
    expect(await screen.findByText('sem2_roster.csv')).toBeInTheDocument();
    expect(screen.getByText(/Photos matched: 24/i)).toBeInTheDocument();

    getSpy.mockRestore();
  });

  test('RosterBulkPanel registers students to a course via the Register drawer', async () => {
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/courses/') {
        return Promise.resolve({
          data: { data: { results: [
            { id: 'c-1', course_code: 'CS201', course_title: 'Intro to Systems',
              department_name: 'Computer Science', credits: 3, registered_count: 0, is_active: true },
          ] } },
        });
      }
      if (url === '/students/') {
        return Promise.resolve({
          data: { data: { results: [
            { id: 's-1', student_id: 'HT001', full_name: 'Amina Njoya' },
            { id: 's-2', student_id: 'HT002', full_name: 'Brian Tumi' },
          ], total_pages: 1 } },
        });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });
    const postSpy = jest.spyOn(api, 'post').mockResolvedValue({
      data: { data: { created: ['s-1'], errors: [] } },
    });

    const store = makeStore();
    render(
      <Provider store={store}>
        <MemoryRouter>
          <RosterBulkPanel initialSubView="courses" />
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByText('CS201')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('register-course-c-1'));
    expect(await screen.findByTestId('register-drawer')).toBeInTheDocument();
    expect(await screen.findByText('Amina Njoya')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('register-student-s-1'));
    fireEvent.click(screen.getByTestId('register-submit-btn'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/courses/c-1/register/', {
        student_ids: ['s-1'],
        semester: 'First',
        academic_year: expect.stringMatching(/^\d{4}\/\d{4}$/),
      });
    });

    getSpy.mockRestore();
    postSpy.mockRestore();
  });

  test('RosterBulkPanel Enroll drawer grants consent, uploads photos, and trains', async () => {
    let granted = false;
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/students/') {
        return Promise.resolve({
          data: { data: { results: [
            { id: 's-1', student_id: 'HT001', full_name: 'Amina Njoya', embedding_trained: false },
          ], total_pages: 1 } },
        });
      }
      if (url === '/students/s-1/') {
        return Promise.resolve({
          data: { data: { id: 's-1', student_id: 'HT001', full_name: 'Amina Njoya',
            photos: [], embedding_trained: false } },
        });
      }
      if (url === '/embeddings/consent/s-1/') {
        return Promise.resolve({
          data: { data: { consent_state: granted ? 'granted' : 'pending' } },
        });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });
    const postSpy = jest.spyOn(api, 'post').mockImplementation((url) => {
      if (url === '/embeddings/consent/s-1/') {
        granted = true;
        return Promise.resolve({ data: { data: { status: 'granted' } } });
      }
      return Promise.resolve({ data: { data: {} } });
    });

    const store = makeStore();
    render(
      <Provider store={store}>
        <MemoryRouter>
          <RosterBulkPanel />
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByText('Amina Njoya')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('enroll-student-s-1'));
    expect(await screen.findByTestId('enroll-drawer')).toBeInTheDocument();
    expect(await screen.findByTestId('enroll-consent-badge')).toHaveTextContent(/pending/i);

    fireEvent.click(screen.getByTestId('enroll-grant-consent-btn'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/embeddings/consent/s-1/', { action: 'grant' });
    });
    expect(await screen.findByText('Granted')).toBeInTheDocument();

    const file = new File(['face-bytes'], 'face.jpg', { type: 'image/jpeg' });
    fireEvent.change(screen.getByTestId('enroll-photo-input'), { target: { files: [file] } });
    fireEvent.click(screen.getByTestId('enroll-upload-btn'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        '/students/s-1/photos/',
        expect.any(FormData),
        expect.objectContaining({ headers: expect.objectContaining({ 'Content-Type': 'multipart/form-data' }) }),
      );
    });
    const fd = postSpy.mock.calls.find((c) => c[0] === '/students/s-1/photos/')[1];
    expect(fd.get('photo_source')).toBe('manual_upload');
    expect(fd.get('photos')).toBe(file);

    fireEvent.click(screen.getByTestId('enroll-train-btn'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/embeddings/train/s-1/');
    });

    getSpy.mockRestore();
    postSpy.mockRestore();
  });

  test('RosterBulkPanel flags a missing email and edits the student via PATCH', async () => {
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/students/') {
        return Promise.resolve({
          data: { data: { results: [
            { id: 's-1', student_id: 'HT001', full_name: 'Amina Njoya',
              email: '', embedding_trained: true },
          ], total_pages: 1 } },
        });
      }
      if (url === '/students/s-1/') {
        return Promise.resolve({
          data: { data: { id: 's-1', student_id: 'HT001', first_name: 'Amina',
            last_name: 'Njoya', full_name: 'Amina Njoya', email: '', phone: '',
            department: '', level: '' } },
        });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });
    const patchSpy = jest.spyOn(api, 'patch').mockResolvedValue({
      data: { data: { id: 's-1' } },
    });

    const store = makeStore();
    render(
      <Provider store={store}>
        <MemoryRouter>
          <RosterBulkPanel />
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByText('Amina Njoya')).toBeInTheDocument();
    // Missing email is visible in the new Email column.
    expect(screen.getByText('— no email —')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('edit-student-s-1'));
    expect(await screen.findByTestId('edit-student-form')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Email'), {
      target: { value: 'amina@highland.edu' },
    });
    fireEvent.click(screen.getByText('Save changes'));
    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        '/students/s-1/',
        expect.objectContaining({ email: 'amina@highland.edu' }),
      );
    });

    getSpy.mockRestore();
    patchSpy.mockRestore();
  });
});
