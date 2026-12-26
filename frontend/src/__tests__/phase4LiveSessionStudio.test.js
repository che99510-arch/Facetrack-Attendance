import React from 'react';
import fs from 'fs';
import path from 'path';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import authReducer from '../store/slices/authSlice';
import api from '../services/api';
import LiveSessionStudio from '../pages/sessions/LiveSessionStudio';
import SessionsWorkspace from '../pages/app/SessionsWorkspace';
import VerificationQueuePanel from '../components/session-studio/VerificationQueuePanel';
import { computeServerOffsetMs, computeTimerSnapshot, formatDurationHMS } from '../utils/serverTimer';
import { playAlertTone, isAlertMuted, setAlertMuted } from '../utils/alertAudio';
import { isAllowedNextPath, ROUTE_GUARDS } from '../utils/roleRoutes';

jest.mock('react-hot-toast', () => {
  const fn = jest.fn();
  fn.success = jest.fn();
  fn.error = jest.fn();
  return { __esModule: true, default: fn };
});

jest.mock('../services/websocket', () => ({
  connectSessionWS: jest.fn(() => null),
  wsManager: { disconnect: jest.fn() },
  sendFrame: jest.fn(),
}));

function makeStore(userOverrides = {}) {
  const user = {
    id: 'u-1',
    email: 'lec@uni.edu',
    role: 'lecturer',
    institution: 'inst-1',
    institution_status: 'active',
    institution_name: 'Highland Tech',
    permissions: {
      can_start_sessions: true,
      can_verify_attendance: true,
      can_override_attendance: true,
      can_view_reports: true,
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

function buildStudioStateResponse(overrides = {}) {
  const now = new Date();
  const end = new Date(now.getTime() + 45 * 60 * 1000);
  const start = new Date(now.getTime() - 15 * 60 * 1000);
  return {
    session: {
      id: 'sess-1',
      status: 'active',
      session_date: '2026-12-24',
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      scheduled_end_time: end.toISOString(),
      effective_end_time: end.toISOString(),
      server_time: now.toISOString(),
      elapsed_seconds: 900,
      remaining_seconds: 2700,
      is_expired: false,
      extension_count: 0,
      course_detail: { course_code: 'CS401', course_title: 'Distributed Systems' },
      lecturer_detail: { full_name: 'Dr. Njoya' },
      classroom_detail: { code: 'LT-1' },
      roster_frozen_count: 2,
    },
    clock: {
      session_id: 'sess-1',
      status: 'active',
      server_time: now.toISOString(),
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      effective_end_time: end.toISOString(),
      elapsed_seconds: 900,
      remaining_seconds: 2700,
      is_expired: false,
      extension_count: 0,
    },
    policy: {
      name: 'Default Policy',
      grace_period_minutes: 10,
      late_threshold_minutes: 15,
      early_departure_minutes: 10,
      absence_gap_seconds: 120,
      high_confidence_threshold: 0.5,
      low_confidence_threshold: 0.35,
      match_margin_threshold: 0.05,
      dedup_window_seconds: 15,
    },
    roster_snapshot: {
      frozen: true,
      count: 2,
      frozen_at: now.toISOString(),
      results: [
        { student: 'stu-1', student_code: 'HT001', student_name: 'Ada Njoya' },
        { student: 'stu-2', student_code: 'HT002', student_name: 'Blaise Tabi' },
      ],
    },
    records: [
      {
        id: 'rec-1',
        student: 'stu-1',
        student_detail: { student_id: 'HT001', full_name: 'Ada Njoya' },
        status: 'pending_verification',
        attendance_percentage: 0,
        is_overridden: false,
      },
      {
        id: 'rec-2',
        student: 'stu-2',
        student_detail: { student_id: 'HT002', full_name: 'Blaise Tabi' },
        status: 'absent',
        attendance_percentage: 0,
        is_overridden: false,
      },
    ],
    pending_observations: [
      {
        id: 'obs-1',
        student: 'stu-1',
        student_detail: { student_id: 'HT001', full_name: 'Ada Njoya' },
        observed_at: now.toISOString(),
        confidence_score: 0.43,
        verification_state: 'unverified',
      },
    ],
    pending_records: [],
    unknown_faces: [
      {
        id: 'uf-1',
        detected_at: now.toISOString(),
        confidence_score: 0.16,
        reviewed: false,
        review_action: '',
      },
    ],
    unenrolled_flags: [
      {
        id: 'unr-1',
        student: 'stu-99',
        student_detail: { student_id: 'HT099', full_name: 'Carine Mbah' },
        confidence_score: 0.78,
        margin_score: 0.22,
        recognition_status: 'unenrolled',
        frame_timestamp: now.toISOString(),
      },
    ],
    receipts: [
      {
        id: 'rcpt-1',
        receipt_number: 'RCP-20261224-V1-ABC12345',
        receipt_type: 'session_finalization',
        version: 1,
        canonical_hash: 'a1b2c3d4e5f678901234567890abcdef',
        signature_algorithm: 'HMAC-SHA256',
        is_current: true,
        reason: 'Session attendance finalized',
      },
    ],
    overrides: [],
    capabilities: {
      can_start_sessions: true,
      can_verify_attendance: true,
      can_override_attendance: true,
      is_tech_operator: false,
    },
    ...overrides,
  };
}

describe('Phase 4 — Authoritative server timer & Web Audio alerts (zero /alert.mp3)', () => {
  test('serverTimer computes drift offset, elapsed, remaining, and expiry accurately', () => {
    const clientNow = 1_700_000_000_000;
    const serverIso = new Date(clientNow + 12_000).toISOString(); // server 12s ahead
    const offset = computeServerOffsetMs(serverIso, clientNow);
    expect(offset).toBe(12_000);

    const start = new Date(clientNow - 600_000).toISOString();
    const end = new Date(clientNow + 1_800_000).toISOString();
    const snap = computeTimerSnapshot(
      { status: 'active', start_time: start, effective_end_time: end },
      null,
      offset,
      clientNow
    );
    expect(snap.elapsedSeconds).toBe(612);
    expect(snap.remainingSeconds).toBe(1_788);
    expect(snap.formattedElapsed).toBe(formatDurationHMS(612));
    expect(snap.formattedRemaining).toBe(formatDurationHMS(1_788));
    expect(snap.isExpired).toBe(false);

    const expiredSnap = computeTimerSnapshot(
      { status: 'active', start_time: start, effective_end_time: new Date(clientNow + 2_000).toISOString() },
      null,
      offset,
      clientNow
    );
    expect(expiredSnap.isExpired).toBe(true);
    expect(expiredSnap.remainingSeconds).toBe(0);
  });

  test('alertAudio works safely without AudioContext, persists mute, and no /alert.mp3 literal exists in Phase 4 sources', () => {
    setAlertMuted(true);
    expect(isAlertMuted()).toBe(true);
    expect(playAlertTone('unknown')).toBe(false);
    expect(playAlertTone('unknown', { force: true })).toBe(false);
    setAlertMuted(false);
    expect(isAlertMuted()).toBe(false);

    const srcRoot = path.resolve(__dirname, '..');
    const filesToCheck = [
      'utils/alertAudio.js',
      'utils/serverTimer.js',
      'pages/sessions/LiveSessionStudio.js',
      'components/session-studio/SessionTimerBar.js',
      'components/session-studio/RosterRecognitionPanel.js',
      'components/session-studio/VerificationQueuePanel.js',
      'components/session-studio/OverrideDrawer.js',
      'components/session-studio/ReceiptHistoryPanel.js',
    ];
    filesToCheck.forEach((rel) => {
      const content = fs.readFileSync(path.join(srcRoot, rel), 'utf8');
      expect(content).not.toMatch(/['"]\/alert\.mp3['"]/);
    });
  });

  test('/sessions/:id route guards allow session staff and strictly block technical_operator and student', () => {
    expect(ROUTE_GUARDS['/sessions']).toBeDefined();
    const lecturer = { role: 'lecturer', permissions: { can_start_sessions: true, can_verify_attendance: true } };
    const officer = { role: 'attendance_officer', permissions: { can_verify_attendance: true, can_override_attendance: true } };
    const tech = { role: 'technical_operator', permissions: { can_manage_devices: true, can_verify_attendance: true } };
    const student = { role: 'student', permissions: {} };

    expect(isAllowedNextPath(lecturer, '/sessions/sess-123')).toBe(true);
    expect(isAllowedNextPath(officer, '/sessions/sess-123')).toBe(true);
    expect(isAllowedNextPath(tech, '/sessions/sess-123')).toBe(false);
    expect(isAllowedNextPath(student, '/sessions/sess-123')).toBe(false);
  });
});

describe('Phase 4 — Live Session Studio (/sessions/:id) interactive workflows', () => {
  test('renders server timer, frozen roster, Tier 2 unenrolled flags, Tier 3 unknown faces, inline verification, extend +15m, and override drawer with receipt re-versioning', async () => {
    const stateData = buildStudioStateResponse();
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/sessions/sess-1/studio-state/') return Promise.resolve({ data: { data: stateData } });
      return Promise.resolve({ data: { data: {} } });
    });
    const postSpy = jest.spyOn(api, 'post').mockImplementation((url) => {
      if (url === '/sessions/sess-1/extend/') {
        return Promise.resolve({
          data: {
            data: {
              ...stateData.session,
              extension_count: 1,
              remaining_seconds: stateData.session.remaining_seconds + 900,
              server_time: new Date().toISOString(),
            },
          },
        });
      }
      if (url === '/attendance/observations/obs-1/verify/') {
        return Promise.resolve({ data: { data: { id: 'obs-1', verification_state: 'accepted' } } });
      }
      if (url === '/attendance/records/rec-2/override/') {
        return Promise.resolve({
          data: {
            data: {
              id: 'rec-2',
              status: 'present',
              is_overridden: true,
              audit_logged: true,
              override: { previous_status: 'absent', new_status: 'present', reason: 'Signed paper sheet' },
              receipt: {
                id: 'rcpt-2',
                receipt_number: 'RCP-20261224-V2-DEF67890',
                version: 2,
                supersedes_receipt_id: 'rcpt-1',
              },
            },
          },
        });
      }
      if (url === '/recognition/unknown-faces/uf-1/review/') {
        return Promise.resolve({
          data: { data: { id: 'uf-1', reviewed: true, review_action: 'confirmed' } },
        });
      }
      return Promise.resolve({ data: { data: {} } });
    });

    const store = makeStore();
    render(
      <Provider store={store}>
        <MemoryRouter initialEntries={['/sessions/sess-1']}>
          <Routes>
            <Route path="/sessions/:id" element={<LiveSessionStudio />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByTestId('live-session-studio')).toBeInTheDocument();
    expect(screen.getByTestId('authoritative-server-timer')).toHaveTextContent(/Server-synced/i);
    expect(screen.getByTestId('frozen-roster-badge')).toHaveTextContent(/Frozen roster: 2 students/i);
    expect(screen.getByTestId('unenrolled-flags-panel')).toHaveTextContent(/Carine Mbah/i);
    expect(screen.getByTestId('unknown-face-uf-1')).toHaveTextContent(/Needs Review/i);
    expect(screen.getByTestId('pending-obs-obs-1')).toBeInTheDocument();

    // 1. Server-authoritative +15m extend
    fireEvent.click(screen.getByTestId('extend-15m-btn'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/sessions/sess-1/extend/', { minutes: 15 });
    });

    // 2. Inline verification Accept
    fireEvent.click(screen.getByTestId('accept-obs-obs-1'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/attendance/observations/obs-1/verify/', { accepted: true });
    });

    // 3. Unknown face review
    fireEvent.click(screen.getByTestId('confirm-unknown-uf-1'));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/recognition/unknown-faces/uf-1/review/', expect.objectContaining({ action: 'confirmed' }));
    });

    // 4. Manual Override drawer (requires reason >= 5 chars + displays receipt re-versioning v2!)
    fireEvent.click(screen.getByTestId('override-btn-HT002'));
    expect(screen.getByTestId('manual-override-drawer')).toBeInTheDocument();
    expect(screen.getByTestId('confirm-override-btn')).toBeDisabled();

    fireEvent.change(screen.getByTestId('override-reason-input'), { target: { value: 'Signed paper sheet' } });
    expect(screen.getByTestId('confirm-override-btn')).not.toBeDisabled();
    fireEvent.click(screen.getByTestId('confirm-override-btn'));

    expect(await screen.findByTestId('override-success-banner')).toHaveTextContent(/Absent → Present/i);
    expect(screen.getByTestId('override-receipt-banner')).toHaveTextContent(/Receipt re-versioned: v2 · RCP-20261224-V2-DEF67890/i);

    getSpy.mockRestore();
    postSpy.mockRestore();
  });

  test('role capability flags hide Override button when can_override_attendance=false and block grading for technical_operator', async () => {
    const stateData = buildStudioStateResponse({
      capabilities: {
        can_start_sessions: true,
        can_verify_attendance: true,
        can_override_attendance: false,
        is_tech_operator: false,
      },
    });
    const getSpy = jest.spyOn(api, 'get').mockResolvedValue({ data: { data: stateData } });

    const lecturerStore = makeStore({
      role: 'lecturer',
      permissions: { can_start_sessions: true, can_verify_attendance: true, can_override_attendance: false },
    });
    const { unmount } = render(
      <Provider store={lecturerStore}>
        <MemoryRouter initialEntries={['/sessions/sess-1']}>
          <Routes>
            <Route path="/sessions/:id" element={<LiveSessionStudio />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByTestId('live-session-studio')).toBeInTheDocument();
    expect(screen.getByTestId('verification-queue-panel')).toBeInTheDocument();
    expect(screen.queryByTestId('override-btn-HT002')).not.toBeInTheDocument();
    unmount();
    getSpy.mockRestore();

    // Technical operator strictly blocked from inline verification & grading UI
    render(
      <VerificationQueuePanel
        pendingObservations={[{ id: 'obs-1', student_detail: { full_name: 'Ada' }, confidence_score: 0.4 }]}
        canVerify={true}
        isTechOperator={true}
      />
    );
    expect(screen.getByTestId('grading-restricted-notice')).toHaveTextContent(
      /Technical operators cannot verify, grade, or override attendance records/i
    );
    expect(screen.queryByTestId('accept-obs-1')).not.toBeInTheDocument();
  });
});

describe('Phase 4 — Sessions list navigates to the Live Session Studio', () => {
  test('each session row exposes an explicit studio button (rows are not clickable)', async () => {
    const getSpy = jest.spyOn(api, 'get').mockImplementation((url) => {
      if (url === '/sessions/') {
        return Promise.resolve({ data: { data: { results: [
          {
            id: 'sess-1',
            course_detail: { course_code: 'CS101' },
            lecturer_detail: { full_name: 'Dr Smith' },
            session_date: '2026-12-28',
            status: 'active',
            total_registered: 1,
          },
        ] } } });
      }
      return Promise.resolve({ data: { data: { results: [] } } });
    });

    render(
      <Provider store={makeStore()}>
        <MemoryRouter initialEntries={['/app/sessions']}>
          <SessionsWorkspace />
        </MemoryRouter>
      </Provider>
    );

    // Regression: only the tiny course-code text linked to the studio, so
    // clicking a row did nothing and users could not find the live camera.
    const studioLink = await screen.findByTestId('open-studio-sess-1');
    expect(studioLink).toHaveTextContent(/Live studio/i);
    expect(studioLink.getAttribute('href')).toBe('/sessions/sess-1');

    getSpy.mockRestore();
  });
});
