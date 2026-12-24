import React from 'react';
import { Navigate, Outlet } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { getDefaultRoute, FALLBACK_ROUTE, hasPermission } from '../../utils/roleRoutes';

/**
 * Stage 4 — permission-flag guard.
 *
 * Usage: <RequirePermission perm="can_override_attendance" />
 *
 * A super_admin always passes (mirrors the backend HasPermission class).
 * Users lacking the flag are bounced to their own landing page so they
 * never loop back into the guarded tree.
 */
export default function RequirePermission({ perm, children }) {
  const { user } = useSelector((s) => s.auth);

  if (!user) {
    return <Navigate to={FALLBACK_ROUTE} replace />;
  }
  if (!hasPermission(user, perm)) {
    return <Navigate to={getDefaultRoute(user.role)} replace />;
  }
  if (children) return children;
  return <Outlet />;
}
