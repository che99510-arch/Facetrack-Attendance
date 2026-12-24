import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { getDefaultRoute } from '../../utils/roleRoutes';

/**
 * Catch-all 404 page. Replaces the previous `*` → /login redirect, which
 * silently dumped signed-in users (and anyone following a stale link) back
 * on the login screen — one half of the old /dept redirect loop.
 */
export default function NotFoundPage() {
  const { user } = useSelector(s => s.auth);
  const location = useLocation();

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-4">
      <div className="card max-w-md text-center space-y-4">
        <p className="text-5xl font-black text-primary-500">404</p>
        <h1 className="text-2xl font-bold text-white">Page not found</h1>
        <p className="text-sm text-slate-400">
          We could not find <code className="text-slate-300">{location.pathname}</code>.
          It may have moved or the link may be out of date.
        </p>
        <div className="flex items-center justify-center gap-3 pt-2">
          {user ? (
            <Link to={getDefaultRoute(user.role)} className="btn-primary text-sm">
              Go to my dashboard
            </Link>
          ) : (
            <Link to="/login" className="btn-primary text-sm">Sign in</Link>
          )}
          <Link to="/" className="btn-secondary text-sm">Home</Link>
        </div>
      </div>
    </div>
  );
}
