import React, { useEffect, useState } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useSelector } from 'react-redux';
import api from '../../services/api';
import LoadingSpinner from './LoadingSpinner';

/**
 * Stage 3 — institution lifecycle gate.
 *
 * A signed-in user belonging to an institution that is not yet operational
 * (intake / pending approval / proof verified / approved-but-not-activated,
 * or rejected / suspended / expired) is redirected to the pending screen.
 * The backend enforces the same rule (facetrack.tenancy.require_institution);
 * this is purely the UX half of it so staff never land on empty dashboards.
 *
 * Platform admins (super_admin) are exempt — they operate across tenants.
 */
export default function InstitutionGate() {
  const { user } = useSelector((s) => s.auth);
  const location = useLocation();
  const [state, setState] = useState('checking');

  useEffect(() => {
    if (!user || user.role === 'super_admin' || !user.institution) {
      setState('operational');
      return;
    }
    let cancelled = false;
    api.get('/register/application/')
      .then(({ data }) => {
        if (cancelled) return;
        const payload = data.data || data;
        setState(payload.is_operational === false ? 'pending' : 'operational');
      })
      .catch(() => {
        // If the status probe fails, don't block the app — let the backend
        // decide on the actual API call.
        if (!cancelled) setState('operational');
      });
    return () => { cancelled = true; };
  }, [user]);

  if (state === 'checking') {
    return <LoadingSpinner className="h-64" />;
  }
  if (state === 'pending' && location.pathname !== '/pending-approval') {
    return <Navigate to="/pending-approval" replace />;
  }
  return <Outlet />;
}
