import React from 'react';
import { Navigate, Outlet } from 'react-router-dom';
import { useSelector } from 'react-redux';
import {
  getDefaultRoute, FALLBACK_ROUTE, hasPermission,
} from '../../utils/roleRoutes';

/**
 * Guards a route tree by role and/or permission flag.
 *
 *   <RoleRoute roles={['super_admin']} />
 *   <RoleRoute perm="can_manage_staff" />
 *   <RoleRoute roles={SCHOOL_ADMIN_ROLES} perm="can_manage_compliance" />
 *
 * When the signed-in user is not allowed here they are sent to their own
 * landing page (never back into the same guarded tree), or to /login when
 * there is no user at all.
 */
export default function RoleRoute({ roles, perm }) {
  const { user } = useSelector(s => s.auth);

  if (!user) {
    return <Navigate to={FALLBACK_ROUTE} replace />;
  }
  const roleOk = !roles || roles.includes(user.role);
  const permOk = !perm || hasPermission(user, perm);

  if (!roleOk || !permOk) {
    return <Navigate to={getDefaultRoute(user.role)} replace />;
  }
  return <Outlet />;
}
