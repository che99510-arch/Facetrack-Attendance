import React from 'react';
import { Outlet, Navigate, useLocation } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { getDefaultRoute } from '../utils/roleRoutes';
import { LogoMark } from '../components/common/Logo';

const NON_OPERATIONAL_INSTITUTION_STATUSES = new Set([
  'intake', 'pending_verification', 'pending_approval',
  'proof_verified', 'rejected', 'suspended', 'expired',
]);

export default function AuthLayout() {
  const { isAuthenticated, user } = useSelector(s => s.auth);
  const location = useLocation();

  // Allow authenticated users to visit /invite, /invite/:token, /request-access,
  // or /register (e.g., pending school_admin redeeming an invite code, or verifying email).
  const allowWhileAuthenticated = (
    location.pathname === '/invite'
    || location.pathname.startsWith('/invite/')
    || location.pathname === '/request-access'
    || location.pathname === '/register'
    || location.pathname.startsWith('/register/verify/')
  );

  if (isAuthenticated && user && !allowWhileAuthenticated) {
    if (
      user.role === 'school_admin'
      && user.institution
      && NON_OPERATIONAL_INSTITUTION_STATUSES.has((user.institution_status || '').toLowerCase())
    ) {
      return <Navigate to="/onboarding/pending" replace />;
    }
    return <Navigate to={getDefaultRoute(user)} replace />;
  }

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-4">
      <div className="w-full max-w-md">
        {/* Logo */}
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center mb-4">
            <LogoMark className="w-16 h-16" />
          </div>
          <h1 className="text-2xl font-bold text-white">FaceTrack</h1>
          <p className="text-slate-400 text-sm mt-1">Attendance that recognizes you</p>
        </div>
        <Outlet />
      </div>
    </div>
  );
}
