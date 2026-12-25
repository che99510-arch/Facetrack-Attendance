import React from 'react';
import { Navigate, Outlet } from 'react-router-dom';
import { useSelector } from 'react-redux';
import {
  FALLBACK_ROUTE, hasPermission,
} from '../../utils/roleRoutes';

/**
 * Guards a route tree by role and/or permission flag.
 *
 *   <RoleRoute roles={['super_admin']} />
 *   <RoleRoute perm="can_manage_staff" />
 *   <RoleRoute roles={SCHOOL_ADMIN_ROLES} perm="can_manage_compliance" />
 *
 * Unauthenticated visitors are sent to /login. Authenticated users who lack
 * the required role or permission are sent to /forbidden (which is outside
 * RoleRoute and offers a direct link to getDefaultRoute(user)), preventing
 * silent redirect loops and giving clear access-denied feedback.
 */
export default function RoleRoute({ roles, perm }) {
  const { user } = useSelector(s => s.auth);

  if (!user) {
    return <Navigate to={FALLBACK_ROUTE} replace />;
  }
  const roleOk = !roles || roles.includes(user.role);
  const permOk = !perm || hasPermission(user, perm);

  if (!roleOk || !permOk) {
    return <Navigate to="/forbidden" replace />;
  }
  return <Outlet />;
}
