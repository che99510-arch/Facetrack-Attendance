import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useDispatch, useSelector } from 'react-redux';
import { ShieldExclamationIcon, ArrowRightOnRectangleIcon } from '@heroicons/react/24/outline';
import { getDefaultRoute } from '../../utils/roleRoutes';
import { logout } from '../../store/slices/authSlice';

/**
 * /forbidden — shown when an authenticated user reaches a page their role
 * may not use (or the API answered 403 for an action they attempted).
 */
export default function ForbiddenPage() {
  const { user } = useSelector(s => s.auth);
  const dispatch = useDispatch();
  const navigate = useNavigate();

  const handleSignOut = async () => {
    await dispatch(logout());
    navigate('/login', { replace: true });
  };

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
          <Link to={user ? getDefaultRoute(user) : '/login'}
            className="btn-primary text-sm">
            {user ? 'Go to my dashboard' : 'Sign in'}
          </Link>
          {user && (
            <button
              type="button"
              onClick={handleSignOut}
              className="btn-secondary text-sm inline-flex items-center gap-1.5"
            >
              <ArrowRightOnRectangleIcon className="w-4 h-4" />
              Sign out
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
