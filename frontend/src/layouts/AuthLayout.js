import React from 'react';
import { Outlet, Navigate } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { getDefaultRoute } from '../utils/roleRoutes';

export default function AuthLayout() {
  const { isAuthenticated, user } = useSelector(s => s.auth);

  // Already signed in: send the user to *their* landing page. The previous
  // implementation ignored the role here and sent everyone non-platform to
  // /lecturer, which combined with RoleRoute bounced department admins in a
  // redirect loop.
  if (isAuthenticated && user) {
    return <Navigate to={getDefaultRoute(user.role)} replace />;
  }

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-4">
      <div className="w-full max-w-md">
        {/* Logo */}
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-16 h-16 bg-primary-600 rounded-2xl mb-4">
            <svg className="w-9 h-9 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7
                   -1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
            </svg>
          </div>
          <h1 className="text-2xl font-bold text-white">FaceTrack</h1>
          <p className="text-slate-400 text-sm mt-1">Attendance Intelligence System</p>
        </div>
        <Outlet />
      </div>
    </div>
  );
}
