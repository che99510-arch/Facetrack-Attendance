import React from 'react';
import fs from 'fs';
import path from 'path';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import authReducer, { setInstitutionApplication } from '../../store/slices/authSlice';
import InstitutionStatusBanner from './InstitutionStatusBanner';
import api, { API_BASE_URL, extractApiError, resolveApiUrl } from '../../services/api';
import { resolveWsBase } from '../../services/websocket';

jest.mock('react-hot-toast', () => {
  const fn = jest.fn();
  fn.success = jest.fn();
  fn.error = jest.fn();
  return { __esModule: true, default: fn };
});

function makeStore(authState) {
  return configureStore({
    reducer: { auth: authReducer },
    preloadedState: {
      auth: {
        user: null,
        isAuthenticated: false,
        isInitialized: true,
        loading: false,
        error: null,
        mfaRequired: false,
        challengeToken: null,
        institutionApplication: null,
        ...authState,
      },
    },
  });
}

describe('Phase 1 frontend stabilization checks', () => {
  test('InstitutionStatusBanner displays PENDING_APPROVAL banner', () => {
    const store = makeStore({
      user: {
        id: 'u1', role: 'school_admin', institution: 'inst-1',
        institution_status: 'pending_approval', institution_name: 'Highland College',
      },
      isAuthenticated: true,
    });
    render(
      <Provider store={store}>
        <MemoryRouter>
          <InstitutionStatusBanner />
        </MemoryRouter>
      </Provider>
    );
    const banner = screen.getByTestId('institution-status-banner');
    expect(banner).toHaveAttribute('data-status', 'pending_approval');
    expect(banner).toHaveTextContent(/Highland College/i);
    expect(banner).toHaveTextContent(/Pending Approval/i);
  });

  test('InstitutionStatusBanner displays SUSPENDED banner with support contact', () => {
    const store = makeStore({
      user: {
        id: 'u2', role: 'school_admin', institution: 'inst-2',
        institution_status: 'suspended', institution_name: 'West Poly',
      },
      institutionApplication: {
        status: 'suspended', is_operational: false, institution_name: 'West Poly',
      },
      isAuthenticated: true,
    });
    render(
      <Provider store={store}>
        <MemoryRouter>
          <InstitutionStatusBanner />
        </MemoryRouter>
      </Provider>
    );
    const banner = screen.getByTestId('institution-status-banner');
    expect(banner).toHaveAttribute('data-status', 'suspended');
    expect(banner).toHaveTextContent(/suspended/i);
    expect(banner).toHaveTextContent(/support@facetrack\.app/i);
  });

  test('InstitutionStatusBanner renders nothing for active institution or super_admin', () => {
    const activeStore = makeStore({
      user: { id: 'u3', role: 'school_admin', institution: 'inst-3', institution_status: 'active' },
      isAuthenticated: true,
    });
    const { container, unmount } = render(
      <Provider store={activeStore}>
        <MemoryRouter><InstitutionStatusBanner /></MemoryRouter>
      </Provider>
    );
    expect(container).toBeEmptyDOMElement();
    unmount();

    const superStore = makeStore({
      user: { id: 'u4', role: 'super_admin', institution: null, institution_status: null },
      isAuthenticated: true,
    });
    const { container: c2 } = render(
      <Provider store={superStore}>
        <MemoryRouter><InstitutionStatusBanner /></MemoryRouter>
      </Provider>
    );
    expect(c2).toBeEmptyDOMElement();
  });

  test('InstitutionStatusBanner Refresh updates Redux state via /register/application/', async () => {
    const spy = jest.spyOn(api, 'get').mockResolvedValueOnce({
      data: {
        status: 'success',
        data: {
          status: 'active',
          is_operational: true,
          institution_name: 'Highland College',
        },
      },
    });
    const store = makeStore({
      user: {
        id: 'u1', role: 'school_admin', institution: 'inst-1',
        institution_status: 'pending_approval', institution_name: 'Highland College',
      },
      isAuthenticated: true,
    });
    render(
      <Provider store={store}>
        <MemoryRouter>
          <InstitutionStatusBanner />
        </MemoryRouter>
      </Provider>
    );
    fireEvent.click(screen.getByRole('button', { name: /Refresh status/i }));
    await waitFor(() => {
      expect(store.getState().auth.institutionApplication?.status).toBe('active');
    });
    expect(screen.queryByTestId('institution-status-banner')).toBeNull();
    spy.mockRestore();
  });

  test('extractApiError decodes Blob JSON errors from authenticated downloads', async () => {
    const blob = new Blob(
      [JSON.stringify({ status: 'error', error: { message: 'Course not found.' } })],
      { type: 'application/json' }
    );
    const msg = await extractApiError({ response: { data: blob } }, 'Fallback');
    expect(msg).toBe('Course not found.');
  });

  test('API_BASE_URL and resolveApiUrl respect REACT_APP_API_URL', () => {
    expect(typeof API_BASE_URL).toBe('string');
    expect(resolveApiUrl('/reporting/courses/1/export/')).toBe(`${API_BASE_URL}/reporting/courses/1/export/`);
  });

  test('No window.open(), literal \\u2019/\\u2014, or /alert.mp3 exist in frontend source', () => {
    const srcRoot = path.resolve(__dirname, '../../');
    const policySource = fs.readFileSync(path.join(srcRoot, 'pages/public/PolicyPages.js'), 'utf8');
    const apiSource = fs.readFileSync(path.join(srcRoot, 'services/api.js'), 'utf8');
    const lecturerSource = fs.readFileSync(path.join(srcRoot, 'pages/lecturer/LecturerSession.js'), 'utf8');

    expect(policySource).not.toMatch(/\\u2019|\\u2014/);
    expect(apiSource).not.toMatch(/\bwindow\.open\s*\(/);
    expect(lecturerSource).not.toMatch(/['"]\/alert\.mp3['"]/);
  });

  test('authSlice setInstitutionApplication syncs user.institution_status', () => {
    const store = makeStore({
      user: { id: 'u1', role: 'school_admin', institution: 'inst-1', institution_status: 'pending_approval' },
      isAuthenticated: true,
    });
    store.dispatch(setInstitutionApplication({ status: 'suspended', is_operational: false }));
    expect(store.getState().auth.user.institution_status).toBe('suspended');
  });

  test('resolveWsBase derives the WS origin from REACT_APP_API_URL, not the static host', () => {
    // Split hosting: page served from the static site, API on its own host.
    // The WS base must point at daphne, never the static host (its 200s fail
    // the WS handshake with "Unexpected response code: 200").
    expect(resolveWsBase({
      apiUrl: 'https://facetrack-api-29nd.onrender.com/api/v1',
      loc: { hostname: 'facetrack-web.onrender.com', host: 'facetrack-web.onrender.com', protocol: 'https:' },
    })).toBe('wss://facetrack-api-29nd.onrender.com');
    // Explicit REACT_APP_WS_URL still wins.
    expect(resolveWsBase({ wsUrl: 'wss://ws.school.edu/', apiUrl: 'https://api.school.edu/api/v1' }))
      .toBe('wss://ws.school.edu');
    // Local dev fallback unchanged.
    expect(resolveWsBase({
      apiUrl: '', loc: { hostname: 'localhost', host: 'localhost:3000', protocol: 'http:' },
    })).toBe('ws://localhost:8000');
  });
});
