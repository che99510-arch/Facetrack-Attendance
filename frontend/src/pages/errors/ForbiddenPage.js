import React from 'react';
import { Link } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { ShieldExclamationIcon } from '@heroicons/react/24/outline';
import { getDefaultRoute } from '../../utils/roleRoutes';

/**
 * /forbidden — shown when an authenticated user reaches a page their role
 * may not use (or the API answered 403 for an action they attempted).
 */
export default function ForbiddenPage() {
  const { user } = useSelector(s => s.auth);
  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-4">
      <div className="card max-w-md text-center space-y-4">
        <ShieldExclamationIcon className="w-14 h-14 text-amber-400 mx-auto" />
        <h1 className="text-2xl font-bold text-white">Access denied</h1>
        <p className="text-sm text-slate-400">
          Your account does not have permission to open this page. If you believe
          this is a mistake, contact your institution administrator.
        </p>
        <div className="flex items-center justify-center gap-3 pt-2">
          <Link to={user ? getDefaultRoute(user.role) : '/login'}
            className="btn-primary text-sm">
            Go to my dashboard
          </Link>
        </div>
      </div>
    </div>
  );
}
