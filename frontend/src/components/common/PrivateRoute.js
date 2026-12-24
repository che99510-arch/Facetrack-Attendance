import React from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useSelector } from 'react-redux';

export default function PrivateRoute() {
  const { isAuthenticated } = useSelector(s => s.auth);
  const location = useLocation();

  if (isAuthenticated) return <Outlet />;

  // Preserve the deep link so /login can return the user here after sign-in
  // (LoginPage only honours same-origin paths).
  const next = `${location.pathname}${location.search || ''}`;
  const to = next && next !== '/' ? `/login?next=${encodeURIComponent(next)}` : '/login';
  return <Navigate to={to} replace />;
}
