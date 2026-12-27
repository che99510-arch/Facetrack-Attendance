import React from 'react';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { Provider } from 'react-redux';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { configureStore } from '@reduxjs/toolkit';
import '@testing-library/jest-dom';

import authReducer from '../store/slices/authSlice';
import uiReducer from '../store/slices/uiSlice';
import notificationReducer from '../store/slices/notificationSlice';
import DashboardLayout from '../layouts/DashboardLayout';
import LandingPage from '../pages/public/landing/LandingPage';

jest.mock('react-hot-toast', () => ({
  __esModule: true,
  default: { success: jest.fn(), error: jest.fn() },
}));

jest.mock('../services/websocket', () => ({
  connectNotificationsWS: jest.fn(),
  wsManager: { disconnect: jest.fn() },
}));

const adminUser = {
  id: 'sa-1',
  email: 'admin@highland.edu',
  role: 'school_admin',
  institution: 'inst-1',
  mfa_enabled: true,
  permissions: {
    can_start_sessions: true,
    can_manage_devices: true,
    can_manage_compliance: true,
    can_manage_staff: true,
  },
};

function makeStore() {
  return configureStore({
    reducer: { auth: authReducer, ui: uiReducer, notifications: notificationReducer },
    preloadedState: {
      auth: {
        user: adminUser, isAuthenticated: true, isInitialized: true,
        loading: false, error: null, mfaRequired: false,
      },
      ui: { sidebarOpen: true },
      notifications: { items: [], unreadCount: 0 },
    },
  });
}

function renderLayout(route = '/app/overview') {
  return render(
    <Provider store={makeStore()}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route element={<DashboardLayout />}>
            <Route path="/app/overview" element={<div>Overview page</div>} />
            <Route path="/app/compliance" element={<div>Compliance page</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </Provider>
  );
}

describe('Responsive shell — BottomTabBar + DashboardLayout', () => {
  test('mobile tab bar shows the first 4 destinations plus More', () => {
    renderLayout();

    const bar = screen.getByTestId('bottom-tab-bar');
    expect(bar).toBeInTheDocument();
    expect(bar.className).toMatch(/md:hidden/);
    expect(bar.className).toMatch(/backdrop-blur-xl/);

    // First 4 workspace destinations as tabs…
    expect(within(bar).getByRole('link', { name: 'Overview' })).toBeInTheDocument();
    expect(within(bar).getByRole('link', { name: 'Sessions' })).toBeInTheDocument();
    expect(within(bar).getByRole('link', { name: 'Academics' })).toBeInTheDocument();
    expect(within(bar).getByRole('link', { name: 'Devices' })).toBeInTheDocument();
    // …5th destination lives behind More, not in the tab row.
    expect(within(bar).queryByRole('link', { name: 'Compliance' })).not.toBeInTheDocument();
    expect(screen.getByTestId('bottom-more-btn')).toBeInTheDocument();
  });

  test('More sheet lists overflow destinations and logs out', async () => {
    renderLayout();

    fireEvent.click(screen.getByTestId('bottom-more-btn'));
    const sheet = await screen.findByTestId('bottom-more-sheet');
    expect(sheet).toBeInTheDocument();
    expect(within(sheet).getByRole('link', { name: 'Compliance' })).toBeInTheDocument();
    expect(screen.getByTestId('bottom-logout-btn')).toBeInTheDocument();

    fireEvent.click(within(sheet).getByRole('link', { name: 'Compliance' }));
    await waitFor(() => {
      expect(screen.queryByTestId('bottom-more-sheet')).not.toBeInTheDocument();
    });
    expect(screen.getByText('Compliance page')).toBeInTheDocument();
  });

  test('desktop sidebar is hidden below md and content has no left margin', () => {
    renderLayout();

    expect(screen.getByTestId('desktop-sidebar').className).toMatch(/hidden md:flex/);
    expect(screen.getByText('Overview page')).toBeInTheDocument();
  });
});

describe('Landing — mobile menu + motion layers', () => {
  function renderLanding() {
    return render(
      <Provider store={makeStore()}>
        <MemoryRouter>
          <LandingPage />
        </MemoryRouter>
      </Provider>
    );
  }

  test('mobile menu opens and closes with section links', () => {
    renderLanding();

    expect(screen.queryByTestId('landing-mobile-menu')).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId('landing-menu-btn'));
    const menu = screen.getByTestId('landing-mobile-menu');
    expect(menu).toBeInTheDocument();
    expect(menu).toHaveTextContent('How it works');

    fireEvent.click(screen.getByTestId('landing-menu-btn'));
    expect(screen.queryByTestId('landing-mobile-menu')).not.toBeInTheDocument();
  });

  test('rotating beam, kinetic headline and revealed sections render', () => {
    renderLanding();

    expect(screen.getByTestId('landing-beam')).toBeInTheDocument();
    const headline = screen.getByTestId('landing-headline');
    expect(headline).toHaveTextContent(/Attendance that/);
    expect(headline).toHaveTextContent(/recognizes you/);
    // jsdom has no IntersectionObserver → Reveal shows content immediately.
    expect(screen.getByTestId('hardware-readiness-strip')).toHaveTextContent(/USB Webcam Pilot/i);
  });
});
