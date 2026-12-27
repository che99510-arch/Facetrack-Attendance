import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { Provider } from 'react-redux';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { configureStore } from '@reduxjs/toolkit';
import '@testing-library/jest-dom';

import authReducer from '../store/slices/authSlice';
import uiReducer from '../store/slices/uiSlice';
import {
  ROUTE_GUARDS, WORKSPACE_TAB_GUARDS, WORKSPACE_ROLES,
  canAccessRoute, isAllowedNextPath, getDefaultRoute, getNavForUser,
} from '../utils/roleRoutes';
import CameraFleetPanel from '../components/devices/CameraFleetPanel';
import ClassroomCrudPanel from '../components/devices/ClassroomCrudPanel';
import DevicesWorkspace from '../pages/app/DevicesWorkspace';
import api from '../services/api';

jest.mock('react-hot-toast', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() },
}));

jest.mock('../services/api', () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
    post: jest.fn(),
    patch: jest.fn(),
    delete: jest.fn(),
  },
  storeAuthTokens: jest.fn(),
  extractApiErrorSync: jest.fn((_, fb) => fb || 'Error'),
}));

const techUser = {
  id: 'tech-1',
  email: 'tech@alpha.test',
  full_name: 'Tech Operator',
  role: 'technical_operator',
  institution: 'inst-1',
  permissions: {
    can_manage_devices: true,
    can_manage_integrations: true,
    can_manage_compliance: true,
    can_start_sessions: false,
    can_verify_attendance: false,
    can_override_attendance: false,
    can_view_reports: false,
    can_manage_staff: false,
  },
};

const adminUser = {
  ...techUser,
  id: 'admin-1',
  email: 'admin@alpha.test',
  full_name: 'School Admin',
  role: 'school_admin',
  permissions: {
    can_manage_devices: true,
    can_manage_integrations: true,
    can_manage_compliance: true,
    can_manage_staff: true,
    can_start_sessions: true,
    can_verify_attendance: true,
    can_override_attendance: true,
    can_view_reports: true,
  },
};

function makeStore(user = techUser) {
  return configureStore({
    reducer: { auth: authReducer, ui: uiReducer },
    preloadedState: {
      auth: { user, token: 'tok', isAuthenticated: true, loading: false, error: null },
      ui: { sidebarOpen: true },
    },
  });
}

describe('Phase 5 — /devices route guards & strict technical_operator RBAC', () => {
  test('technical_operator can enter /devices and all device tabs, but is strictly blocked from /sessions/* and /lecturer/*', () => {
    expect(getDefaultRoute(techUser)).toBe('/app/devices');
    expect(canAccessRoute(techUser, ROUTE_GUARDS['/devices'])).toBe(true);
    expect(canAccessRoute(techUser, ROUTE_GUARDS['/devices/cameras'])).toBe(true);
    expect(canAccessRoute(techUser, ROUTE_GUARDS['/devices/classrooms'])).toBe(true);
    expect(canAccessRoute(techUser, ROUTE_GUARDS['/devices/diagnostics'])).toBe(true);
    expect(canAccessRoute(techUser, ROUTE_GUARDS['/devices/integrations'])).toBe(true);

    expect(isAllowedNextPath(techUser, '/devices')).toBe(true);
    expect(isAllowedNextPath(techUser, '/devices/diagnostics')).toBe(true);
    expect(isAllowedNextPath(techUser, '/sessions/sess-123')).toBe(false);
    expect(isAllowedNextPath(techUser, '/sessions/live')).toBe(false);
    expect(isAllowedNextPath(techUser, '/lecturer/sessions')).toBe(false);
    expect(isAllowedNextPath(techUser, '/lecturer/approvals')).toBe(false);
    expect(isAllowedNextPath(techUser, '/admin/unknown-faces')).toBe(false);
    expect(isAllowedNextPath(techUser, '/admin/attendance')).toBe(false);

    expect(canAccessRoute(techUser, ROUTE_GUARDS['/lecturer'])).toBe(false);
    expect(canAccessRoute(techUser, ROUTE_GUARDS['/lecturer/sessions'])).toBe(false);
    expect(canAccessRoute(techUser, ROUTE_GUARDS['/sessions'])).toBe(false);
    expect(WORKSPACE_ROLES.devices).toContain('technical_operator');
    expect(WORKSPACE_ROLES.sessions).not.toContain('technical_operator');
    expect(WORKSPACE_TAB_GUARDS['/devices'].map((t) => t.key)).toEqual(
      expect.arrayContaining(['cameras', 'classrooms', 'diagnostics', 'integrations'])
    );
    expect(getNavForUser(techUser).some((n) => n.to === '/app/devices')).toBe(true);
  });
});

describe('Phase 5 — CameraFleetPanel (5-state TTL health, toggle active, dual-key grace rotation)', () => {
  beforeEach(() => jest.clearAllMocks());

  test('renders 5-state KPI strip, filters by health state, toggles active state, and runs dual-key grace rotation + revoke grace', async () => {
    const camOnline = {
      id: 'cam-1',
      name: 'Hall A Front',
      source_type: 'ip_camera',
      connection_string: 'rtsp://10.0.0.1/live',
      is_active: true,
      derived_health_state: 'online',
      health_status: 'online',
      health_reason: 'Heartbeat received 5s ago',
      classroom: 'room-1',
      classroom_code: 'ENG-101',
      classroom_camera_count: 2,
      dedup_priority: 1,
      dedup_notes: 'Primary stage view',
      last_heartbeat_at: '2026-12-24T10:00:00Z',
      last_frame_at: '2026-12-24T10:00:01Z',
      frames_submitted_count: 25,
      has_api_key: true,
      api_key_hint: 'a1b2',
      key_generation: 2,
      grace_key_active: true,
      previous_api_key_hint: '9988',
      previous_api_key_expires_at: '2026-12-24T10:05:00Z',
    };
    const camDegraded = {
      id: 'cam-2',
      name: 'Hall A Rear',
      source_type: 'edge_device',
      connection_string: 'edge://rear',
      is_active: true,
      derived_health_state: 'degraded',
      health_status: 'degraded',
      health_reason: 'Last heartbeat 60s ago exceeds degraded TTL (45s)',
      classroom: 'room-1',
      classroom_code: 'ENG-101',
      classroom_camera_count: 2,
      dedup_priority: 2,
      last_heartbeat_at: '2026-12-24T09:59:00Z',
      frames_submitted_count: 4,
      has_api_key: true,
      api_key_hint: 'cc33',
      key_generation: 1,
      grace_key_active: false,
    };

    api.get.mockImplementation((url) => {
      if (url === '/cameras/') return Promise.resolve({ data: { data: { results: [camOnline, camDegraded] } } });
      if (url === '/cameras/health/') {
        return Promise.resolve({
          data: {
            data: {
              total: 2, active: 2, inactive: 0,
              online: 1, connecting: 0, processing: 0, degraded: 1, offline: 0,
              ttl_config: { degraded_ttl_seconds: 45, offline_ttl_seconds: 95 },
            },
          },
        });
      }
      if (url === '/sessions/classrooms/') return Promise.resolve({ data: { data: { results: [] } } });
      return Promise.resolve({ data: { data: {} } });
    });

    api.post.mockImplementation((url) => {
      if (url === '/cameras/cam-1/toggle-active/') {
        return Promise.resolve({
          data: { data: { data: { ...camOnline, is_active: false, derived_health_state: 'offline' } } },
        });
      }
      if (url === '/cameras/cam-1/api-key/') {
        return Promise.resolve({
          data: {
            data: {
              api_key: 'ftcam_secret_new_key_value',
              rotated: true,
              key_generation: 3,
              grace_key_active: true,
              grace_period_seconds: 300,
            },
          },
        });
      }
      if (url === '/cameras/cam-1/revoke-grace-key/') {
        return Promise.resolve({ data: { data: { revoked: true, grace_key_active: false } } });
      }
      return Promise.resolve({ data: { data: { status: 'ok' } } });
    });

    render(
      <Provider store={makeStore(techUser)}>
        <MemoryRouter>
          <CameraFleetPanel />
        </MemoryRouter>
      </Provider>
    );

    await waitFor(() => expect(screen.getByText('Hall A Front')).toBeInTheDocument());
    expect(screen.getByText('Hall A Rear')).toBeInTheDocument();
    expect(screen.getByTestId('kpi-online')).toHaveTextContent('1');
    expect(screen.getByTestId('kpi-degraded')).toHaveTextContent('1');

    // Filter by degraded hides online camera
    fireEvent.click(screen.getByTestId('filter-health-degraded'));
    expect(screen.queryByText('Hall A Front')).not.toBeInTheDocument();
    expect(screen.getByText('Hall A Rear')).toBeInTheDocument();
    fireEvent.click(screen.getByText('All (2)'));
    expect(screen.getByText('Hall A Front')).toBeInTheDocument();

    // Toggle active state
    fireEvent.click(screen.getByTestId('toggle-active-cam-1'));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/cameras/cam-1/toggle-active/', { is_active: false })
    );

    // Dual-key grace rotation shows one-time secret banner
    fireEvent.click(screen.getByTestId('rotate-key-cam-1'));
    await waitFor(() => expect(screen.getByTestId('camera-secret-banner')).toBeInTheDocument());
    expect(screen.getByText('ftcam_secret_new_key_value')).toBeInTheDocument();

    // Open detail drawer and revoke grace key
    fireEvent.click(screen.getByTestId('camera-row-cam-1'));
    await waitFor(() => expect(screen.getByTestId('camera-detail-drawer')).toBeInTheDocument());
    fireEvent.click(screen.getByTestId('revoke-grace-key-btn'));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/cameras/cam-1/revoke-grace-key/'));
  });

  test('handles 403 step_up_required with inline password re-auth modal during key rotation', async () => {
    const cam = {
      id: 'cam-9',
      name: 'Lab Cam 9',
      source_type: 'ip_camera',
      is_active: true,
      derived_health_state: 'online',
      health_status: 'online',
      has_api_key: true,
      api_key_hint: 'zzzz',
      key_generation: 1,
      grace_key_active: false,
    };
    api.get.mockImplementation((url) => {
      if (url === '/cameras/') return Promise.resolve({ data: { data: { results: [cam] } } });
      if (url === '/cameras/health/') return Promise.resolve({ data: { data: { total: 1, active: 1, inactive: 0, online: 1, connecting: 0, processing: 0, degraded: 0, offline: 0 } } });
      if (url === '/sessions/classrooms/') return Promise.resolve({ data: { data: { results: [] } } });
      return Promise.resolve({ data: { data: {} } });
    });

    let keyAttempt = 0;
    api.post.mockImplementation((url) => {
      if (url === '/cameras/cam-9/api-key/') {
        keyAttempt += 1;
        if (keyAttempt === 1) {
          return Promise.reject({
            response: { status: 403, data: { error: { code: 'step_up_required', message: 'Recent authentication required.' } } },
          });
        }
        return Promise.resolve({ data: { data: { api_key: 'ftcam_after_stepup', rotated: true, grace_key_active: true } } });
      }
      if (url === '/auth/login/') {
        return Promise.resolve({ data: { data: { access: 'new-access-jwt', refresh: 'new-refresh-jwt', user: techUser } } });
      }
      return Promise.resolve({ data: { data: {} } });
    });

    render(
      <Provider store={makeStore(techUser)}>
        <MemoryRouter>
          <CameraFleetPanel />
        </MemoryRouter>
      </Provider>
    );

    await waitFor(() => expect(screen.getByText('Lab Cam 9')).toBeInTheDocument());
    fireEvent.click(screen.getByTestId('rotate-key-cam-9'));
    await waitFor(() => expect(screen.getByTestId('step-up-modal')).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'MySecretPassword123!' } });
    fireEvent.click(screen.getByRole('button', { name: /Verify & Rotate Key/i }));
    await waitFor(() => expect(screen.getByText('ftcam_after_stepup')).toBeInTheDocument());
    expect(api.post).toHaveBeenCalledWith('/auth/login/', expect.objectContaining({ email: techUser.email, password: 'MySecretPassword123!' }));
  });
});

describe('Phase 5 — ClassroomCrudPanel (Full CRUD & Multi-Camera Mapping)', () => {
  beforeEach(() => jest.clearAllMocks());

  test('creates, edits, deletes classrooms and updates multi-camera mapping with dedup notes', async () => {
    const room = {
      id: 'room-1', code: 'ENG-101', name: 'Engineering Hall',
      building: 'Block A', floor: '1', capacity: 80, camera_count: 2,
      cameras_summary: [
        { id: 'cam-1', name: 'Front Cam', dedup_priority: 1, derived_health_state: 'online' },
        { id: 'cam-2', name: 'Rear Cam', dedup_priority: 2, derived_health_state: 'degraded' },
      ],
    };

    api.get.mockImplementation((url) => {
      if (url === '/sessions/classrooms/') return Promise.resolve({ data: { data: { results: [room] } } });
      if (url === '/cameras/') {
        return Promise.resolve({
          data: { data: { results: room.cameras_summary } },
        });
      }
      if (url === '/cameras/classroom-mapping/') {
        return Promise.resolve({
          data: {
            data: {
              total_classrooms: 1,
              multi_camera_classrooms: 1,
              unmapped_camera_count: 0,
              policy: { dedup_window_seconds: 15, absence_gap_seconds: 30 },
              classrooms: [
                {
                  classroom_id: 'room-1', code: 'ENG-101', has_multi_camera: true,
                  camera_count: 2, dedup_summary: '2 cameras — overlapping detections deduplicated within 15s window',
                  cameras: [
                    { id: 'cam-1', name: 'Front Cam', dedup_priority: 1, dedup_notes: 'Primary front view' },
                    { id: 'cam-2', name: 'Rear Cam', dedup_priority: 2, dedup_notes: 'Rear overlap view' },
                  ],
                },
              ],
            },
          },
        });
      }
      return Promise.resolve({ data: { data: {} } });
    });

    api.post.mockResolvedValue({ data: { data: { id: 'room-2', code: 'SCI-204' } } });
    api.patch.mockResolvedValue({ data: { data: { ...room, floor: '2' } } });
    api.delete.mockResolvedValue({ data: {} });

    render(
      <Provider store={makeStore(adminUser)}>
        <MemoryRouter>
          <ClassroomCrudPanel />
        </MemoryRouter>
      </Provider>
    );

    await waitFor(() => expect(screen.getByTestId('classroom-row-ENG-101')).toBeInTheDocument());

    // Create new classroom
    fireEvent.click(screen.getByTestId('new-classroom-btn'));
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: 'SCI-204' } });
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Science 204' } });
    fireEvent.click(screen.getByTestId('save-classroom-btn'));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/sessions/classrooms/', expect.objectContaining({ code: 'SCI-204' }))
    );

    // Multi-camera mapping editor shows dedup note & saves
    fireEvent.click(screen.getByTestId('map-cams-ENG-101'));
    await waitFor(() => expect(screen.getByTestId('classroom-mapping-editor')).toBeInTheDocument());
    expect(screen.getByTestId('multi-camera-dedup-note')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('save-mapping-btn'));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        '/cameras/classroom-mapping/',
        expect.objectContaining({ classroom_id: 'room-1' })
      )
    );

    // Edit classroom
    fireEvent.click(screen.getByTestId('edit-classroom-ENG-101'));
    fireEvent.change(screen.getByLabelText('Floor'), { target: { value: '2' } });
    fireEvent.click(screen.getByTestId('save-classroom-btn'));
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/sessions/classrooms/room-1/', expect.objectContaining({ floor: '2' }))
    );

    // Delete classroom
    fireEvent.click(screen.getByTestId('delete-classroom-ENG-101'));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/sessions/classrooms/room-1/'));
  });
});

describe('Phase 5 — CameraDiagnosticsPanel & /devices workspace mounting', () => {
  beforeEach(() => jest.clearAllMocks());

  test('renders institution-scoped diagnostics and recognition/logs/ without grading controls', async () => {
    api.get.mockImplementation((url) => {
      if (url.startsWith('/cameras/diagnostics/')) {
        return Promise.resolve({
          data: {
            data: {
              institution_id: 'inst-1',
              active_sessions_count: 1,
              fleet_health: { total: 2, online: 1, connecting: 0, processing: 0, degraded: 1, offline: 0 },
              classroom_mapping_summary: {
                total_classrooms: 1, multi_camera_classrooms: 1,
                policy: { dedup_window_seconds: 15, absence_gap_seconds: 30 },
              },
              recognition_logs_summary: { total: 1, avg_processing_ms: 38 },
              error_cameras: [
                { camera_id: 'cam-2', camera_name: 'Hall A Rear', classroom_code: 'ENG-101', consecutive_errors: 2, last_error_message: 'Timeout' },
              ],
            },
          },
        });
      }
      if (url.startsWith('/recognition/logs/')) {
        return Promise.resolve({
          data: {
            data: {
              results: [
                {
                  id: 'log-1', camera_name: 'Hall A Front', classroom_code: 'ENG-101',
                  course_code: 'CSC-301', student_detail: { full_name: 'Jane Student' },
                  recognition_status: 'high_confidence', match_tier: 'tier1_roster',
                  confidence_score: 0.94, processing_time_ms: 38, frame_timestamp: '2026-12-24T10:00:00Z',
                },
              ],
            },
          },
        });
      }
      if (url === '/cameras/') return Promise.resolve({ data: { data: { results: [{ id: 'cam-1', name: 'Hall A Front', classroom_code: 'ENG-101' }] } } });
      if (url === '/sessions/classrooms/') return Promise.resolve({ data: { data: { results: [{ id: 'room-1', code: 'ENG-101', name: 'Hall 101' }] } } });
      if (url === '/cameras/cam-1/diagnostics/') {
        return Promise.resolve({
          data: {
            data: {
              camera: { id: 'cam-1', name: 'Hall A Front' },
              health: { state: 'online', label: 'Online', reason: 'Fresh heartbeat', ttl_config: { degraded_ttl_seconds: 45, offline_ttl_seconds: 95 } },
              dual_key_status: { has_primary_key: true, primary_key_hint: 'a1b2', key_generation: 2, grace_key_active: false },
              telemetry: { frames_submitted_count: 10, frames_error_count: 0 },
              classroom_mapping: { code: 'ENG-101', has_multi_camera: true, camera_count: 2 },
              classroom_peers: [{ id: 'cam-1', name: 'Hall A Front', dedup_priority: 1, is_current: true, effective_dedup_note: 'Primary' }],
            },
          },
        });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });

    render(
      <Provider store={makeStore(techUser)}>
        <MemoryRouter initialEntries={['/devices/diagnostics']}>
          <Routes>
            <Route path="/devices/:tab" element={<DevicesWorkspace />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    await waitFor(() => expect(screen.getByTestId('camera-diagnostics-panel')).toBeInTheDocument());
    expect(screen.getByText('Jane Student')).toBeInTheDocument();
    expect(screen.getByText(/Technical operators cannot grade, verify, or override attendance here/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /override/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /grade/i })).not.toBeInTheDocument();
  });

  test('integrations tab mounts without ReferenceError and opens the blank form', async () => {
    // Regression: EMPTY_CONNECTION was referenced but never defined,
    // crashing the whole Devices workspace in production.
    api.get.mockImplementation((url) => {
      if (url === '/integration/connections/') {
        return Promise.resolve({ data: { data: { results: [] } } });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });

    render(
      <Provider store={makeStore(techUser)}>
        <MemoryRouter initialEntries={['/devices/integrations']}>
          <Routes>
            <Route path="/devices/:tab" element={<DevicesWorkspace />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByText('Manage connections to your School Management System.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /new connection/i }));
    // Blank form uses the restored EMPTY_CONNECTION defaults.
    expect(await screen.findByText('New SMS connection')).toBeInTheDocument();
    expect(screen.getByLabelText('Name')).toHaveValue('');
    expect(screen.getByLabelText('Adapter')).toHaveValue('simulated');
  });

  test('integrations tab renders connection rows (Diagnostics icon defined)', async () => {
    // Second crash of the same class: WrenchScrewdriverIcon was used in
    // the row actions but never imported — only visible with ≥1 row.
    api.get.mockImplementation((url) => {
      if (url === '/integration/connections/') {
        return Promise.resolve({
          data: { data: { results: [{
            id: 'conn-1', name: 'Primary SIS', adapter_type: 'rest',
            base_url: 'https://sis.example.test', timeout_seconds: 30,
            is_active: true, connection_status: 'active', field_mapping: {},
          }] } },
        });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });

    render(
      <Provider store={makeStore(techUser)}>
        <MemoryRouter initialEntries={['/devices/integrations']}>
          <Routes>
            <Route path="/devices/:tab" element={<DevicesWorkspace />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByText('Primary SIS')).toBeInTheDocument();
    // Workspace tab + the per-row Diagnostics action (the row is what
    // crashed when the icon import was missing).
    expect(screen.getAllByRole('button', { name: /diagnostics/i })).toHaveLength(2);
  });
});
