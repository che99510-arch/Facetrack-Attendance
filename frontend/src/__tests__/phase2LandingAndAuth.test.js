import React from 'react';
import fs from 'fs';
import path from 'path';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';

import authReducer from '../store/slices/authSlice';
import uiReducer from '../store/slices/uiSlice';
import notificationsReducer from '../store/slices/notificationSlice';
import LandingPage from '../pages/public/landing/LandingPage';
import LoginPage from '../pages/auth/LoginPage';
import RegisterPage from '../pages/auth/RegisterPage';
import axios from 'axios';
import InvitePage from '../pages/auth/InvitePage';
import PendingApprovalPage from '../pages/auth/PendingApprovalPage';
import MfaSetupGate from '../components/common/MfaSetupGate';
import TopBar from '../components/layout/TopBar';
import api, {
  storeAuthTokens,
  clearAuthTokens,
  isRememberDeviceEnabled,
} from '../services/api';

jest.mock('react-hot-toast', () => {
  const fn = jest.fn();
  fn.success = jest.fn();
  fn.error = jest.fn();
  return { __esModule: true, default: fn };
});

function makeStore(authOverrides = {}) {
  return configureStore({
    reducer: { auth: authReducer, ui: uiReducer, notifications: notificationsReducer },
    preloadedState: {
      auth: {
        user: null,
        isAuthenticated: false,
        isInitialized: true,
        loading: false,
        error: null,
        mfaRequired: false,
        challengeToken: null,
        pendingRemember: false,
        pendingEmail: '',
        institutionApplication: null,
        ...authOverrides,
      },
      ui: { sidebarOpen: true },
      notifications: { items: [], unreadCount: 0, loading: false },
    },
  });
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  jest.restoreAllMocks();
});

describe('Phase 2 — Landing Page Alignment (Aurora structure, CTAs, Hardware & Readiness)', () => {
  test('preserves exact Aurora landing structure', () => {
    const landingDir = path.resolve(__dirname, '../pages/public/landing');
    const jsFiles = fs.readdirSync(landingDir).filter(f => f.endsWith('.js')).sort();
    expect(jsFiles).toEqual([
      'LandingPage.js',
      'landingKit.js',
    ]);
  });

  test('LandingPage renders Request Access, Invite Code CTAs, and Hardware & Readiness strip', () => {
    render(
      <Provider store={makeStore()}>
        <MemoryRouter>
          <LandingPage />
        </MemoryRouter>
      </Provider>
    );

    // Primary CTA swapped to Request Access (/request-access)
    const requestLinks = screen.getAllByRole('link', { name: /Request Access/i });
    expect(requestLinks.length).toBeGreaterThanOrEqual(3);
    requestLinks.forEach(link => expect(link).toHaveAttribute('href', '/request-access'));

    // Secondary Invite Code link (/invite)
    const inviteLinks = screen.getAllByRole('link', { name: /Invite Code|Have an Invite Code|Redeem Invite Code/i });
    expect(inviteLinks.length).toBeGreaterThanOrEqual(3);
    inviteLinks.forEach(link => expect(link).toHaveAttribute('href', '/invite'));

    // Compact Hardware & Readiness strip
    const strip = screen.getByTestId('hardware-readiness-strip');
    expect(strip).toBeInTheDocument();
    expect(strip).toHaveTextContent(/USB Webcam Pilot/i);
    expect(strip).toHaveTextContent(/PoE \/ RTSP Camera Halls/i);
    expect(strip).toHaveTextContent(/Non-Biometric Fallback/i);
  });

  test('landing files contain zero /register CTA links and zero eslint-disable directives', () => {
    const landingDir = path.resolve(__dirname, '../pages/public/landing');
    const files = fs.readdirSync(landingDir).filter(f => f.endsWith('.js'));
    for (const file of files) {
      const src = fs.readFileSync(path.join(landingDir, file), 'utf8');
      expect(src).not.toMatch(/to=["']\/register["']/);
      expect(src).not.toMatch(/eslint-disable/);
    }
  });
});

describe('Phase 2 — Remember Me & Hardened Login', () => {
  test('storeAuthTokens persists to localStorage when remember=true and sessionStorage when false', () => {
    storeAuthTokens('acc-rem', 'ref-rem', true, 'admin@univ.edu');
    expect(isRememberDeviceEnabled()).toBe(true);
    expect(localStorage.getItem('access_token')).toBe('acc-rem');
    expect(localStorage.getItem('refresh_token')).toBe('ref-rem');
    expect(sessionStorage.getItem('access_token')).toBeNull();

    clearAuthTokens();
    expect(isRememberDeviceEnabled()).toBe(false);

    storeAuthTokens('acc-sess', 'ref-sess', false, 'lec@univ.edu');
    expect(isRememberDeviceEnabled()).toBe(false);
    expect(sessionStorage.getItem('access_token')).toBe('acc-sess');
    expect(sessionStorage.getItem('refresh_token')).toBe('ref-sess');
    expect(localStorage.getItem('access_token')).toBeNull();
  });

  test('LoginPage exposes Remember me toggle and submits remember=true to /auth/login/', async () => {
    const postSpy = jest.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        status: 'success',
        data: {
          access: 'tok-a',
          refresh: 'tok-r',
          remember: true,
          mfa_setup_required: false,
          user: { id: 'u1', email: 'user@univ.edu', role: 'lecturer', mfa_enabled: false },
        },
      },
    });
    const store = makeStore();
    render(
      <Provider store={store}>
        <MemoryRouter initialEntries={['/login']}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/app/sessions" element={<div>Sessions Home</div>} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    fireEvent.change(screen.getByLabelText(/Email address/i), { target: { value: 'user@univ.edu' } });
    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: 'SecretPass!1' } });
    const rememberBox = screen.getByLabelText(/Remember me for 30 days/i);
    expect(rememberBox.checked).toBe(false);
    fireEvent.click(rememberBox);
    fireEvent.click(screen.getByRole('button', { name: /Sign in/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/auth/login/', {
        email: 'user@univ.edu',
        password: 'SecretPass!1',
        remember: true,
      });
    });
    expect(localStorage.getItem('access_token')).toBe('tok-a');
  });
});

describe('Phase 2 — First-Login Mandatory TOTP MFA Setup Gate', () => {
  test('MfaSetupGate enforces TOTP enrolment for school_admin with mfa_setup_required=true', async () => {
    const postSpy = jest.spyOn(api, 'post')
      .mockResolvedValueOnce({
        data: {
          secret: 'JBSWY3DPEHPK3PXP',
          provisioning_uri: 'otpauth://totp/FaceTrack:sa@univ.edu?secret=JBSWY3DPEHPK3PXP',
          qr_code: 'data:image/png;base64,AAAA',
        },
      })
      .mockResolvedValueOnce({
        data: {
          detail: 'MFA enabled.',
          mfa_enabled: true,
          recovery_codes: ['REC-1111', 'REC-2222'],
        },
      });

    const store = makeStore({
      isAuthenticated: true,
      user: {
        id: 'sa1',
        email: 'sa@univ.edu',
        role: 'school_admin',
        institution: 'inst-1',
        mfa_enabled: false,
        mfa_required: true,
        mfa_setup_required: true,
      },
    });

    render(
      <Provider store={store}>
        <MemoryRouter>
          <MfaSetupGate />
        </MemoryRouter>
      </Provider>
    );

    expect(screen.getByTestId('mfa-setup-gate')).toBeInTheDocument();
    expect(await screen.findByText('JBSWY3DPEHPK3PXP')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/6-digit verification code/i), {
      target: { value: '123456' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Verify and enable MFA/i }));

    expect(await screen.findByText('REC-1111')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /I have saved my codes/i }));
    expect(store.getState().auth.user.mfa_enabled).toBe(true);
    expect(store.getState().auth.user.mfa_setup_required).toBe(false);
    postSpy.mockRestore();
  });
});

describe('Phase 2 — Two-Track Onboarding (RegisterPage, InvitePage, PendingApprovalPage)', () => {
  test('RegisterPage Track 1 shows PENDING_EMAIL verification steps and Resend button', async () => {
    const postSpy = jest.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        status: 'success',
        data: {
          track: 'approval',
          lifecycle_stage: 'PENDING_EMAIL',
          is_operational: false,
          requires_email_verification: true,
          email: 'admin@college.edu',
          institution_name: 'College North',
        },
      },
    });

    render(
      <Provider store={makeStore()}>
        <MemoryRouter initialEntries={['/request-access']}>
          <RegisterPage />
        </MemoryRouter>
      </Provider>
    );

    fireEvent.change(screen.getByLabelText(/Institution Name/i), { target: { value: 'College North' } });
    fireEvent.change(screen.getByLabelText(/Institution Code/i), { target: { value: 'CNORTH' } });
    fireEvent.change(screen.getByLabelText(/First Name/i), { target: { value: 'Jane' } });
    fireEvent.change(screen.getByLabelText(/Last Name/i), { target: { value: 'Doe' } });
    fireEvent.change(screen.getByLabelText(/Work Email/i), { target: { value: 'admin@college.edu' } });
    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: 'StrongPass!2026' } });
    fireEvent.change(screen.getByLabelText(/Confirm Password/i), { target: { value: 'StrongPass!2026' } });
    fireEvent.click(screen.getByRole('button', { name: /^Request Access$/i }));

    expect(await screen.findByRole('heading', { name: /Verify your email/i })).toBeInTheDocument();
    expect(screen.getAllByText(/PENDING_EMAIL/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole('button', { name: /Resend verification email/i })).toBeInTheDocument();
    postSpy.mockRestore();
  });

  test('InvitePage validates single-use institution invite code and activates directly', async () => {
    const getSpy = jest.spyOn(api, 'get')
      .mockRejectedValueOnce({ response: { status: 404 } }) // not a staff invitation
      .mockResolvedValueOnce({
        data: {
          status: 'success',
          data: {
            valid: true,
            institution_hint: 'Pilot University',
            activation_target: 'trial_active',
          },
        },
      });
    const postSpy = jest.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        status: 'success',
        data: {
          track: 'invite',
          is_operational: true,
          status: 'trial_active',
          lifecycle_stage: 'TRIAL_ACTIVE',
          institution_name: 'Pilot University',
          email: 'pilot@univ.edu',
        },
      },
    });

    render(
      <Provider store={makeStore()}>
        <MemoryRouter initialEntries={['/invite/SINGLE-USE-CODE-99']}>
          <Routes>
            <Route path="/invite/:token" element={<InvitePage />} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByText(/Activate your institution/i)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Institution Name/i), { target: { value: 'Pilot University' } });
    fireEvent.change(screen.getByLabelText(/Institution Code/i), { target: { value: 'PILOTU' } });
    fireEvent.change(screen.getByLabelText(/First Name/i), { target: { value: 'Ada' } });
    fireEvent.change(screen.getByLabelText(/Last Name/i), { target: { value: 'Lovelace' } });
    fireEvent.change(screen.getByLabelText(/Work Email/i), { target: { value: 'pilot@univ.edu' } });
    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: 'StrongPass!2026' } });
    fireEvent.change(screen.getByLabelText(/Confirm Password/i), { target: { value: 'StrongPass!2026' } });
    fireEvent.click(screen.getByRole('button', { name: /Activate Institution/i }));

    expect(await screen.findByText(/Institution activated/i)).toBeInTheDocument();
    expect(postSpy).toHaveBeenCalledWith('/register/', expect.objectContaining({
      invite_code: 'SINGLE-USE-CODE-99',
      institution_code: 'PILOTU',
    }));
    getSpy.mockRestore();
    postSpy.mockRestore();
  });

  test('PendingApprovalPage allows signed-in school_admin to redeem single-use invite code', async () => {
    const getSpy = jest.spyOn(api, 'get').mockResolvedValueOnce({
      data: {
        status: 'success',
        data: {
          institution_name: 'Highland College',
          institution_code: 'HLC',
          status: 'pending_approval',
          lifecycle_stage: 'PENDING_APPROVAL',
          email: 'admin@highland.edu',
          email_verified: true,
          is_operational: false,
          can_redeem_invite: true,
        },
      },
    });
    const postSpy = jest.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        status: 'success',
        data: {
          message: 'Invite code redeemed. Your institution is now active.',
          status: 'trial_active',
          is_operational: true,
          application: {
            institution_name: 'Highland College',
            status: 'trial_active',
            is_operational: true,
          },
        },
      },
    });

    const store = makeStore({
      isAuthenticated: true,
      user: {
        id: 'sa1',
        email: 'admin@highland.edu',
        role: 'school_admin',
        institution: 'inst-1',
        institution_status: 'pending_approval',
        institution_name: 'Highland College',
        mfa_enabled: true,
        mfa_setup_required: false,
      },
    });

    render(
      <Provider store={store}>
        <MemoryRouter initialEntries={['/onboarding/pending']}>
          <Routes>
            <Route path="/onboarding/pending" element={<PendingApprovalPage />} />
            <Route path="/app/overview" element={<div>Overview Workspace</div>} />
          </Routes>
        </MemoryRouter>
      </Provider>
    );

    expect(await screen.findByRole('heading', { name: /Awaiting platform approval/i })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Single-use invite code/i), {
      target: { value: 'ACTIVATE-NOW-1' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Activate now/i }));

    expect(await screen.findByText('Overview Workspace')).toBeInTheDocument();
    expect(postSpy).toHaveBeenCalledWith('/register/invite-codes/redeem/', {
      invite_code: 'ACTIVATE-NOW-1',
    });
    getSpy.mockRestore();
    postSpy.mockRestore();
  });
});

describe('Phase 2 — Header Profile & Security Modal (Change Password)', () => {
  test('TopBar Profile & Security modal calls /auth/change-password/ and persists rotated tokens', async () => {
    sessionStorage.setItem('refresh_token', 'old-refresh-tok');
    const postSpy = jest.spyOn(api, 'post').mockResolvedValueOnce({
      data: {
        status: 'success',
        detail: 'Password changed successfully.',
        access: 'new-access-tok',
        refresh: 'new-refresh-tok',
        sessions_revoked: true,
      },
    });
    const store = makeStore({
      isAuthenticated: true,
      user: {
        id: 'u1',
        email: 'prof@univ.edu',
        first_name: 'Grace',
        last_name: 'Hopper',
        role: 'lecturer',
        mfa_enabled: false,
      },
    });

    render(
      <Provider store={store}>
        <MemoryRouter>
          <TopBar />
        </MemoryRouter>
      </Provider>
    );

    fireEvent.click(screen.getByRole('button', { name: /Account menu/i }));
    fireEvent.click(screen.getByRole('menuitem', { name: /Profile & Security/i }));

    expect(screen.getByTestId('profile-security-modal')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Current password/i), { target: { value: 'OldPass!123' } });
    fireEvent.change(screen.getByLabelText(/^New password/i), { target: { value: 'NewStrongPass!456' } });
    fireEvent.change(screen.getByLabelText(/Confirm new password/i), { target: { value: 'NewStrongPass!456' } });
    fireEvent.click(screen.getByRole('button', { name: /Update password/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith('/auth/change-password/', {
        old_password: 'OldPass!123',
        new_password: 'NewStrongPass!456',
        confirm_password: 'NewStrongPass!456',
        remember: false,
        current_refresh: 'old-refresh-tok',
      });
    });
    expect(sessionStorage.getItem('access_token')).toBe('new-access-tok');
    expect(sessionStorage.getItem('refresh_token')).toBe('new-refresh-tok');
    expect(api.defaults.headers.common.Authorization).toBe('Bearer new-access-tok');
    postSpy.mockRestore();
  });
});

describe('Phase 2 — Silent token refresh interceptor', () => {
  test('401 refreshes with the enveloped token pair and retries the request', async () => {
    sessionStorage.setItem('access_token', 'expired-access');
    sessionStorage.setItem('refresh_token', 'valid-refresh');
    localStorage.clear();
    const axiosPost = jest.spyOn(axios, 'post').mockResolvedValue({
      data: {
        status: 'success',
        data: { access: 'fresh-access', refresh: 'fresh-refresh' },
        timestamp: '2026-12-26T00:00:00Z',
      },
    });
    let calls = 0;
    const origAdapter = api.defaults.adapter;
    api.defaults.adapter = async (config) => {
      calls += 1;
      if (calls === 1) {
        const err = new Error('Request failed with status code 401');
        err.config = config;
        err.response = { status: 401, data: { status: 'error' }, config };
        err.isAxiosError = true;
        throw err;
      }
      return {
        data: { status: 'success', data: { ok: true } },
        status: 200, statusText: 'OK', headers: {}, config,
      };
    };
    try {
      const res = await api.get('/students/');
      expect(res.status).toBe(200);
      expect(axiosPost).toHaveBeenCalledWith(
        expect.stringContaining('/auth/refresh/'), { refresh: 'valid-refresh' });
      // Regression: the interceptor once read data.access (top level), which is
      // undefined under the envelope — killing every session at ~60 minutes.
      expect(sessionStorage.getItem('access_token')).toBe('fresh-access');
      expect(sessionStorage.getItem('refresh_token')).toBe('fresh-refresh');
      expect(api.defaults.headers.common.Authorization).toBe('Bearer fresh-access');
    } finally {
      api.defaults.adapter = origAdapter;
      delete api.defaults.headers.common.Authorization;
      axiosPost.mockRestore();
      sessionStorage.clear();
    }
  });
});
