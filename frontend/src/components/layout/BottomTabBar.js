import React, { useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useSelector, useDispatch } from 'react-redux';
import { logout } from '../../store/slices/authSlice';
import { getNavForUser, ROLE_LABELS } from '../../utils/roleRoutes';
import { NAV_ICONS, matchesTabChild } from './navShared';
import {
  HomeIcon, Bars3Icon, XMarkIcon, ArrowRightOnRectangleIcon,
} from '@heroicons/react/24/outline';

// Mobile-first bottom tab navigation (Apple HIG tab-bar pattern):
// the first 4 workspace destinations as thumb-reachable tabs, everything
// else + account actions behind "More". Desktop keeps the Sidebar.
const MAX_TABS = 4;

export default function BottomTabBar() {
  const { user } = useSelector(s => s.auth);
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [moreOpen, setMoreOpen] = useState(false);

  const navItems = getNavForUser(user);
  const tabs = navItems.slice(0, MAX_TABS);
  const overflow = navItems.slice(MAX_TABS);

  const handleLogout = async () => {
    setMoreOpen(false);
    await dispatch(logout());
    navigate('/login');
  };

  const roleLabel = ROLE_LABELS[user?.role]
    || user?.role?.split('_').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');

  const tabClass = (active) => (
    `flex flex-col items-center gap-0.5 flex-1 py-2 text-[10px] font-semibold transition-colors ${
      active ? 'text-cyan-300' : 'text-slate-400 hover:text-slate-200'}`
  );

  return (
    <>
      <nav data-testid="bottom-tab-bar" aria-label="Primary"
        className="md:hidden fixed bottom-0 inset-x-0 z-40 border-t border-white/10
                   bg-slate-950/80 backdrop-blur-xl pb-[env(safe-area-inset-bottom)]">
        <div className="flex items-stretch px-1">
          {tabs.map(({ to, label, icon, end }) => {
            const Icon = NAV_ICONS[icon] || HomeIcon;
            return (
              <NavLink key={to} to={to} end={end} aria-label={label}
                className={({ isActive }) => tabClass(isActive || matchesTabChild(pathname, to))}>
                <Icon className="w-6 h-6" />
                <span className="truncate max-w-full">{label}</span>
              </NavLink>
            );
          })}
          <button type="button" onClick={() => setMoreOpen(true)} aria-label="More"
            data-testid="bottom-more-btn" className={tabClass(moreOpen)}>
            <Bars3Icon className="w-6 h-6" />
            <span>More</span>
          </button>
        </div>
      </nav>

      {moreOpen && (
        <div className="md:hidden fixed inset-0 z-50" role="dialog" aria-label="More navigation">
          <div className="absolute inset-0 bg-black/60" onClick={() => setMoreOpen(false)} aria-hidden="true" />
          <div data-testid="bottom-more-sheet"
            className="absolute inset-x-0 bottom-0 max-h-[75vh] overflow-y-auto rounded-t-2xl
                       border-t border-white/10 bg-slate-900 pb-[env(safe-area-inset-bottom)]">
            <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
              <div className="min-w-0">
                <p className="text-xs text-slate-500 truncate">{user?.email}</p>
                <p className="text-xs font-medium text-slate-300">{roleLabel}</p>
              </div>
              <button type="button" onClick={() => setMoreOpen(false)} aria-label="Close more menu"
                className="p-2 text-slate-400 hover:text-white">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>
            <div className="p-2 space-y-1">
              {overflow.map(({ to, label, icon, end }) => {
                const Icon = NAV_ICONS[icon] || HomeIcon;
                return (
                  <NavLink key={to} to={to} end={end} onClick={() => setMoreOpen(false)}
                    className={({ isActive }) => {
                      const active = isActive || matchesTabChild(pathname, to);
                      return `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                        active ? 'bg-primary-600 text-white'
                          : 'text-slate-300 hover:text-white hover:bg-slate-800'}`;
                    }}>
                    <Icon className="w-5 h-5 flex-shrink-0" />
                    <span>{label}</span>
                  </NavLink>
                );
              })}
              <button type="button" onClick={handleLogout} data-testid="bottom-logout-btn"
                className="flex items-center gap-3 w-full px-3 py-2.5 rounded-lg text-sm
                           text-slate-300 hover:text-white hover:bg-slate-800 transition-colors">
                <ArrowRightOnRectangleIcon className="w-5 h-5 flex-shrink-0" />
                <span>Logout</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
