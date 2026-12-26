import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { Provider } from 'react-redux';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { configureStore } from '@reduxjs/toolkit';
import '@testing-library/jest-dom';

import authReducer from '../store/slices/authSlice';
import uiReducer from '../store/slices/uiSlice';
import CameraFleetPanel from '../components/devices/CameraFleetPanel';
import SessionTimerBar from '../components/session-studio/SessionTimerBar';
import InvitationPanel from '../components/admin/InvitationPanel';
import PlatformHealthAndWebhooksPanel from '../components/platform/PlatformHealthAndWebhooksPanel';
import OverviewWorkspace from '../pages/app/OverviewWorkspace';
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
  downloadFile: jest.fn(),
  extractApiError: jest.fn(async (_, fb) => fb || 'Error'),
  extractApiErrorSync: jest.fn((_, fb) => fb || 'Error'),
}));

const basePermissions = {
  can_manage_devices: true,
  can_manage_integrations: true,
  can_manage_compliance: true,
  can_manage_staff: true,
  can_start_sessions: true,
  can_verify_attendance: true,
  can_override_attendance: true,
  can_view_reports: true,
};

const adminUser = {
  id: 'admin-1',
  email: 'admin@alpha.test',
  full_name: 'School Admin',
  role: 'school_admin',
  institution: 'inst-1',
  permissions: basePermissions,
};

const deptAdminUser = {
  ...adminUser,
  id: 'dept-1',
  email: 'dept@alpha.test',
  full_name: 'Dept Admin',
  role: 'department_admin',
  department_id: 'dept-uuid-1',
  department_name: 'Computer Science',
};

function makeStore(user = adminUser) {
  return configureStore({
    reducer: { auth: authReducer, ui: uiReducer },
    preloadedState: {
      auth: { user, token: 'tok', isAuthenticated: true, loading: false, error: null },
      ui: { sidebarOpen: true },
    },
  });
}

function renderWithStore(ui, user = adminUser, route = '/') {
  return render(
    <Provider store={makeStore(user)}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </Provider>
  );
}

// jsdom lacks ResizeObserver, which recharts' ResponsiveContainer requires.
if (typeof global.ResizeObserver === 'undefined') {
  global.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}

beforeEach(() => jest.clearAllMocks());

describe('Partials — CameraFleetPanel agent telemetry column', () => {
  test('renders frames/min and agent version per camera', async () => {
    const cam = {
      id: 'cam-tele',
      name: 'Hall A Front',
      source_type: 'webcam',
      connection_string: '0',
      is_active: true,
      derived_health_state: 'online',
      health_status: 'online',
      health_reason: '',
      last_heartbeat_at: new Date().toISOString(),
      last_frame_at: new Date().toISOString(),
      frames_submitted_count: 120,
      frames_per_minute: 28,
      agent_version: '1.1.0',
      has_api_key: true,
      api_key_hint: 'abcd',
      key_generation: 1,
    };
    api.get.mockImplementation((url) => {
      if (url === '/cameras/') return Promise.resolve({ data: { data: [cam] } });
      if (url === '/sessions/classrooms/') return Promise.resolve({ data: { data: [] } });
      return Promise.resolve({ data: { data: [] } });
    });

    renderWithStore(<CameraFleetPanel />);

    await waitFor(() => {
      expect(screen.getByTestId('telemetry-cam-tele')).toHaveTextContent('28 frames/min');
    });
    expect(screen.getByTestId('telemetry-cam-tele')).toHaveTextContent('agent 1.1.0');
    expect(screen.getByText('Agent Telemetry')).toBeInTheDocument();
  });
});

describe('Partials — SessionTimerBar pause / resume controls', () => {
  const baseSession = {
    id: 'sess-1',
    status: 'active',
    course_detail: { course_title: 'CS101' },
    session_date: '2026-12-24',
  };

  test('active session shows Pause; paused session shows Resume', () => {
    const onPause = jest.fn();
    const onResume = jest.fn();

    const { rerender } = renderWithStore(
      <SessionTimerBar session={baseSession} canStart onPause={onPause} onResume={onResume} />
    );
    const pauseBtn = screen.getByTestId('pause-session-btn');
    fireEvent.click(pauseBtn);
    expect(onPause).toHaveBeenCalledTimes(1);

    rerender(
      <Provider store={makeStore()}>
        <MemoryRouter>
          <SessionTimerBar
            session={{ ...baseSession, status: 'paused' }}
            canStart
            onPause={onPause}
            onResume={onResume}
          />
        </MemoryRouter>
      </Provider>
    );
    expect(screen.queryByTestId('pause-session-btn')).not.toBeInTheDocument();
    const resumeBtn = screen.getByTestId('resume-session-btn');
    fireEvent.click(resumeBtn);
    expect(onResume).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/recognition halted/i)).toBeInTheDocument();
  });
});

describe('Partials — InvitationPanel create / revoke flow', () => {
  test('creates an invitation, shows the one-time link, and revokes', async () => {
    const pending = {
      id: 'inv-1',
      email: 'lecturer@school.edu',
      role: 'lecturer',
      status: 'pending',
      expires_at: '2026-12-27T10:00:00Z',
    };
    api.get.mockResolvedValue({ data: { data: { results: [pending] } } });
    api.post.mockImplementation((url) => {
      if (url === '/register/invitations/') {
        return Promise.resolve({
          data: { data: { ...pending, invite_url: 'https://app.test/invite/TOKEN123' } },
        });
      }
      return Promise.resolve({ data: { data: {} } });
    });

    renderWithStore(<InvitationPanel />);

    await waitFor(() => {
      expect(screen.getByText('lecturer@school.edu')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByTestId('invite-email'), {
      target: { value: 'new@school.edu' },
    });
    fireEvent.change(screen.getByTestId('invite-role'), {
      target: { value: 'attendance_officer' },
    });
    fireEvent.click(screen.getByTestId('invite-create-btn'));

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith('/register/invitations/', {
        email: 'new@school.edu',
        role: 'attendance_officer',
      });
    });
    expect(screen.getByTestId('invite-link')).toHaveTextContent('https://app.test/invite/TOKEN123');

    fireEvent.click(screen.getByText('Revoke'));
    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith('/register/invitations/inv-1/revoke/');
    });
  });
});

describe('Partials — Platform health backups card', () => {
  test('shows latest backup scope and age from services.backups', async () => {
    api.get.mockImplementation((url) => {
      if (url === '/platform/health/') {
        return Promise.resolve({
          data: {
            data: {
              status: 'healthy',
              services: {
                database: { status: 'ok', engine: 'SQLite' },
                cache: { status: 'ok', backend: 'local-memory' },
                celery: { status: 'local_mode', active_workers: 0 },
                backups: {
                  status: 'ok',
                  scope: 'full',
                  recorded_at: new Date().toISOString(),
                  age_hours: 3.2,
                  max_age_hours: 24,
                },
              },
              metrics: { open_dead_letters: 0 },
            },
          },
        });
      }
      return Promise.resolve({ data: { data: { results: [], count: 0 } } });
    });

    renderWithStore(<PlatformHealthAndWebhooksPanel />);

    await waitFor(() => {
      expect(screen.getByText('Backups')).toBeInTheDocument();
    });
    expect(screen.getByText(/full · 3\.2h ago/)).toBeInTheDocument();
  });
});

describe('Partials — OverviewWorkspace department scope banner + trend chart', () => {
  function mockOverview() {
    api.get.mockImplementation((url) => {
      if (url === '/reporting/analytics/') {
        return Promise.resolve({
          data: {
            data: {
              total_students: 10,
              total_courses: 2,
              finalized_sessions: 5,
              platform_avg_attendance_pct: 88.5,
              scope: { department_id: 'dept-uuid-1', department_name: 'Computer Science' },
            },
          },
        });
      }
      if (url === '/reporting/trends/weekly/') {
        return Promise.resolve({
          data: {
            data: {
              weeks: 2,
              trend: [
                { week_start: '2026-12-14', week_label: 'Dec 14', sessions: 3, present: 20, total: 25, attendance_pct: 80.0 },
                { week_start: '2026-12-21', week_label: 'Dec 21', sessions: 2, present: 18, total: 20, attendance_pct: 90.0 },
              ],
              scope: { department_id: 'dept-uuid-1', department_name: 'Computer Science' },
            },
          },
        });
      }
      if (url.startsWith('/reporting/trends/departments/')) {
        return Promise.resolve({
          data: {
            data: {
              window_weeks: 4,
              min_sessions: 3,
              departments: [
                {
                  id: 'dept-uuid-1', code: 'CS', name: 'Computer Science',
                  sessions: 5, present: 40, total: 50, attendance_pct: 80.0,
                  delta_pts: 5.0, qualified: true, rank: 1,
                  trend: [
                    { week_start: '2026-12-14', week_label: 'Dec 14', attendance_pct: 75.0 },
                    { week_start: '2026-12-21', week_label: 'Dec 21', attendance_pct: 95.0 },
                  ],
                },
                {
                  id: 'dept-uuid-2', code: 'MA', name: 'Mathematics',
                  sessions: 1, present: 2, total: 10, attendance_pct: 20.0,
                  delta_pts: null, qualified: false, rank: null,
                  trend: [
                    { week_start: '2026-12-14', week_label: 'Dec 14', attendance_pct: 20.0 },
                  ],
                },
              ],
            },
          },
        });
      }
      if (url === '/attendance/policies/') {
        return Promise.resolve({
          data: { data: { results: [{ min_eligibility_percent: 75 }] } },
        });
      }
      if (url === '/courses/') return Promise.resolve({ data: { data: [] } });
      if (url === '/admin-monitor/dashboard/') {
        return Promise.resolve({ data: { data: {} } });
      }
      return Promise.resolve({ data: { data: {} } });
    });
  }

  test('department admin sees the scope banner', async () => {
    mockOverview();
    render(
      <Provider store={makeStore(deptAdminUser)}>
        <MemoryRouter initialEntries={['/app/overview']}>
          <Routes>
            <Route path="/app/overview/:tab?" element={<OverviewWorkspace />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('dept-scope-banner')).toBeInTheDocument();
    });
    expect(screen.getByTestId('dept-scope-banner')).toHaveTextContent('Computer Science');
  });

  test('reports tab renders the weekly trend chart', async () => {
    mockOverview();
    render(
      <Provider store={makeStore()}>
        <MemoryRouter initialEntries={['/app/overview/reports']}>
          <Routes>
            <Route path="/app/overview/:tab?" element={<OverviewWorkspace />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    await waitFor(() => {
      expect(screen.getByText('Weekly Attendance Trend')).toBeInTheDocument();
    });
  });

  test('reports tab shows the week-over-week delta badge', async () => {
    mockOverview();
    render(
      <Provider store={makeStore()}>
        <MemoryRouter initialEntries={['/app/overview/reports']}>
          <Routes>
            <Route path="/app/overview/:tab?" element={<OverviewWorkspace />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('trend-wow-delta')).toHaveTextContent('10 pts vs prior week');
    });
  });

  test('reports tab renders the department league table with provisional badge', async () => {
    mockOverview();
    render(
      <Provider store={makeStore()}>
        <MemoryRouter initialEntries={['/app/overview/reports']}>
          <Routes>
            <Route path="/app/overview/:tab?" element={<OverviewWorkspace />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('dept-league-table')).toBeInTheDocument();
    });
    expect(screen.getByText('CS — Computer Science')).toBeInTheDocument();
    expect(screen.getByText('★ 1')).toBeInTheDocument();
    expect(screen.getByText('Provisional')).toBeInTheDocument();
    // Visual comparison chart sits above the table.
    expect(screen.getByTestId('dept-comparison-chart')).toBeInTheDocument();
  });
});
