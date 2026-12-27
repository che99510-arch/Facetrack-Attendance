import React from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useSelector, useDispatch } from 'react-redux';
import { toggleSidebar } from '../../store/slices/uiSlice';
import { logout } from '../../store/slices/authSlice';
import { LogoMark } from '../common/Logo';
import {
  getNavForUser, ROLE_LABELS,
} from '../../utils/roleRoutes';
import { NAV_ICONS, matchesTabChild } from './navShared';
import {
  HomeIcon, ArrowRightOnRectangleIcon, ChevronLeftIcon, ChevronRightIcon,
} from '@heroicons/react/24/outline';

export default function Sidebar() {
  const { sidebarOpen } = useSelector(s => s.ui);
  const { user } = useSelector(s => s.auth);
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const { pathname } = useLocation();

  // Stage 4: navigation is driven by the user's permission flags (from
  // /users/me/ → user.permissions), not just their role name. Revoking a
  // flag hides the entry.
  const navItems = getNavForUser(user);

  const handleLogout = async () => {
    await dispatch(logout());
    navigate('/login');
  };

  const roleLabel = ROLE_LABELS[user?.role]
    || user?.role?.split('_').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');

  return (
    <aside data-testid="desktop-sidebar" className={`fixed left-0 top-0 h-full bg-slate-900 border-r border-slate-800
      hidden md:flex flex-col transition-all duration-300 z-40 ${sidebarOpen ? 'w-64' : 'w-16'}`}>

      {/* Logo */}
      <div className="flex items-center h-16 px-4 border-b border-slate-800">
        <LogoMark className="w-8 h-8 flex-shrink-0" />
        {sidebarOpen && (
          <span className="ml-3 font-bold text-white text-lg">FaceTrack</span>
        )}
        <button
          onClick={() => dispatch(toggleSidebar())}
          className="ml-auto text-slate-400 hover:text-white transition-colors"
          aria-label="Toggle sidebar"
        >
          {sidebarOpen
            ? <ChevronLeftIcon className="w-5 h-5" />
            : <ChevronRightIcon className="w-5 h-5" />}
        </button>
      </div>

      {/* Navigation */}
      <nav className="flex-1 overflow-y-auto py-4 px-2 space-y-1">
        {navItems.map(({ to, label, icon, end }) => {
          const Icon = NAV_ICONS[icon] || HomeIcon;
          return (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => {
                const active = isActive || matchesTabChild(pathname, to);
                return `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors
                 ${active
                   ? 'bg-primary-600 text-white'
                   : 'text-slate-400 hover:text-white hover:bg-slate-800'}`;
              }}
            >
              <Icon className="w-5 h-5 flex-shrink-0" />
              {sidebarOpen && <span>{label}</span>}
            </NavLink>
          );
        })}
      </nav>

      {/* User + Logout */}
      <div className="border-t border-slate-800 p-3">
        {sidebarOpen && (
          <div className="mb-2 px-2">
            <p className="text-xs text-slate-500 truncate">{user?.email}</p>
            <p className="text-xs font-medium text-slate-300">{roleLabel}</p>
          </div>
        )}
        <button
          onClick={handleLogout}
          className="flex items-center gap-3 w-full px-3 py-2 rounded-lg text-sm
                     text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
        >
          <ArrowRightOnRectangleIcon className="w-5 h-5 flex-shrink-0" />
          {sidebarOpen && <span>Logout</span>}
        </button>
      </div>
    </aside>
  );
}
