import { useEffect } from 'react';
import { Outlet } from 'react-router-dom';
import { useDispatch, useSelector } from 'react-redux';
import api from '../../services/api';
import { setInstitutionApplication } from '../../store/slices/authSlice';

/**
 * Institution lifecycle status loader.
 *
 * Fetches the signed-in user's institution application status once and stores
 * it in Redux (`auth.institutionApplication`) so DashboardLayout, Overview,
 * and AdminDashboard display clear PENDING_APPROVAL / SUSPENDED banners.
 *
 * Platform admins (super_admin) are exempt. We intentionally do NOT force-
 * redirect users out of their dashboard shell into /pending-approval — doing
 * so caused redirect loops (e.g. clicking "Sign in with another account" on
 * /pending-approval bounced right back). The backend enforces operational
 * locks on write endpoints while the UI surfaces clear status banners.
 */
export default function InstitutionGate() {
  const dispatch = useDispatch();
  const { user } = useSelector((s) => s.auth);

  useEffect(() => {
    if (!user || user.role === 'super_admin' || !user.institution) {
      dispatch(setInstitutionApplication(null));
      return undefined;
    }
    let cancelled = false;
    api.get('/register/application/')
      .then(({ data }) => {
        if (cancelled) return;
        const payload = data?.data !== undefined ? data.data : data;
        dispatch(setInstitutionApplication(payload));
      })
      .catch(() => {
        // If the status probe fails (or user has no application row), keep
        // whatever institution_status came from /users/me/ and never block the app.
      });
    return () => { cancelled = true; };
  }, [user?.id, user?.institution, user?.role, dispatch]);

  return <Outlet />;
}
