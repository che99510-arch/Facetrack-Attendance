import React, { useEffect, useRef, useState } from 'react';
import { useSelector, useDispatch } from 'react-redux';
import toast from 'react-hot-toast';
import {
  BellIcon, KeyIcon, ArrowRightOnRectangleIcon, XMarkIcon,
  EyeIcon, EyeSlashIcon, CheckCircleIcon, UserCircleIcon, ShieldCheckIcon,
} from '@heroicons/react/24/outline';
import { markAllRead, markRead, setNotifications } from '../../store/slices/notificationSlice';
import { logout, setMfaEnabled } from '../../store/slices/authSlice';
import { ROLE_LABELS } from '../../utils/roleRoutes';
import api, {
  extractApiErrorSync, storeAuthTokens, getStoredToken, isRememberDeviceEnabled,
} from '../../services/api';
import MfaSettings from '../settings/MfaSettings';

/**
 * Pull the first human-readable message out of the API error envelope:
 *   { status: 'error', error: { code, message, details: { field: [msg] } } }
 * or a plain DRF body: { old_password: 'Incorrect password.' }
 */
function firstError(body) {
  if (!body || typeof body !== 'object') return null;
  if (body.error) {
    const { message, details } = body.error;
    if (details && typeof details === 'object') {
      for (const v of Object.values(details)) {
        if (Array.isArray(v) && v.length) return String(v[0]);
        if (typeof v === 'string' && v) return v;
      }
    }
    if (message && message !== 'Validation failed') return message;
  }
  if (typeof body.detail === 'string') return body.detail;
  for (const v of Object.values(body)) {
    if (Array.isArray(v) && v.length) return String(v[0]);
    if (typeof v === 'string' && v) return v;
  }
  return null;
}

export default function TopBar() {
  const { user } = useSelector(s => s.auth);
  const { items, unreadCount } = useSelector(s => s.notifications);
  const dispatch = useDispatch();
  const [showNotifications, setShowNotifications] = useState(false);
  const [showMenu, setShowMenu] = useState(false);
  const [showProfileModal, setShowProfileModal] = useState(false);
  const [profileTab, setProfileTab] = useState('password'); // 'password' | 'security'
  const [pw, setPw] = useState({ old_password: '', new_password: '', confirm_password: '' });
  const [pwErrors, setPwErrors] = useState({});
  const [pwServerError, setPwServerError] = useState(null);
  const [pwBusy, setPwBusy] = useState(false);
  const [pwDone, setPwDone] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const menuRef = useRef(null);
  const notifRef = useRef(null);

  // Fetch persisted notifications on mount so the bell & unread badge are populated.
  useEffect(() => {
    if (!user?.id) return undefined;
    let cancelled = false;
    api.get('/notifications/')
      .then((r) => {
        if (cancelled) return;
        const body = r.data?.data !== undefined ? r.data.data : r.data;
        const rows = Array.isArray(body) ? body : (body?.results || []);
        dispatch(setNotifications(rows));
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [user?.id, dispatch]);

  // Close the account menu and notifications popover on outside click / Escape.
  useEffect(() => {
    if (!showMenu && !showNotifications) return undefined;
    const onDown = (e) => {
      if (showMenu && menuRef.current && !menuRef.current.contains(e.target)) {
        setShowMenu(false);
      }
      if (showNotifications && notifRef.current && !notifRef.current.contains(e.target)) {
        setShowNotifications(false);
      }
    };
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setShowMenu(false);
        setShowNotifications(false);
      }
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [showMenu, showNotifications]);

  // Close the profile modal on Escape.
  useEffect(() => {
    if (!showProfileModal) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape' && !pwBusy) setShowProfileModal(false);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [showProfileModal, pwBusy]);

  const handleMarkAllRead = async () => {
    try {
      await api.post('/notifications/mark-all-read/');
      dispatch(markAllRead());
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not mark notifications as read'));
    }
  };

  const handleMarkOneRead = async (notification) => {
    if (notification.is_read) return;
    try {
      await api.patch(`/notifications/${notification.id}/read/`);
      dispatch(markRead(notification.id));
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not mark notification as read'));
    }
  };

  const openProfileModal = (tab = 'password') => {
    setPw({ old_password: '', new_password: '', confirm_password: '' });
    setPwErrors({});
    setPwServerError(null);
    setPwDone(false);
    setShowPw(false);
    setProfileTab(tab);
    setShowMenu(false);
    setShowProfileModal(true);
  };

  const closeProfileModal = () => {
    if (pwBusy) return;
    setShowProfileModal(false);
  };

  const validatePasswordForm = () => {
    const errs = {};
    if (!pw.old_password) errs.old_password = 'Enter your current password.';
    if (!pw.new_password) errs.new_password = 'Enter a new password.';
    else if (pw.new_password.length < 8) errs.new_password = 'Use at least 8 characters.';
    else if (pw.new_password === pw.old_password) errs.new_password = 'The new password must differ from the current one.';
    if (!pw.confirm_password) errs.confirm_password = 'Confirm the new password.';
    else if (pw.confirm_password !== pw.new_password) errs.confirm_password = 'Passwords do not match.';
    return errs;
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    setPwServerError(null);
    const errs = validatePasswordForm();
    setPwErrors(errs);
    if (Object.keys(errs).length) return;

    setPwBusy(true);
    try {
      const r = await api.post('/auth/change-password/', {
        old_password: pw.old_password,
        new_password: pw.new_password,
        confirm_password: pw.confirm_password,
        remember: isRememberDeviceEnabled(),
        current_refresh: getStoredToken('refresh_token') || undefined,
      });
      const payload = r.data?.data || r.data || {};
      if (payload.access && payload.refresh) {
        storeAuthTokens(payload.access, payload.refresh, isRememberDeviceEnabled(), user?.email);
        api.defaults.headers.common.Authorization = `Bearer ${payload.access}`;
      }
      setPwDone(true);
      setPw({ old_password: '', new_password: '', confirm_password: '' });
      toast.success('Password changed successfully');
    } catch (err) {
      const body = err?.response?.data;
      const status = err?.response?.status;
      const details = body?.error?.details || body || {};
      // Backend returns { old_password: 'Incorrect password.' } or DRF field
      // errors keyed by field name — map them back onto the inputs.
      const fieldErrs = {};
      ['old_password', 'new_password', 'confirm_password'].forEach((k) => {
        const v = details?.[k];
        if (Array.isArray(v) && v.length) fieldErrs[k] = String(v[0]);
        else if (typeof v === 'string' && v) fieldErrs[k] = v;
      });
      if (Object.keys(fieldErrs).length) {
        setPwErrors(fieldErrs);
      } else if (status === 401 || status === 403) {
        setPwServerError('Your session has expired. Sign in again, then retry.');
      } else {
        setPwServerError(firstError(body) || extractApiErrorSync(err, 'Could not change password. Please try again.'));
      }
    } finally {
      setPwBusy(false);
    }
  };

  const handleSignOut = () => {
    setShowMenu(false);
    dispatch(logout());
  };

  const field = (key, label, autoComplete) => (
    <div>
      <label htmlFor={`pw-${key}`} className="block text-xs text-slate-400 mb-1">{label}</label>
      <input
        id={`pw-${key}`}
        type={showPw ? 'text' : 'password'}
        autoComplete={autoComplete}
        className={`input text-sm ${pwErrors[key] ? 'border-red-500' : ''}`}
        value={pw[key]}
        onChange={e => {
          setPw(p => ({ ...p, [key]: e.target.value }));
          if (pwErrors[key]) setPwErrors(p => ({ ...p, [key]: undefined }));
        }}
        aria-invalid={!!pwErrors[key]}
        aria-describedby={pwErrors[key] ? `pw-${key}-err` : undefined}
      />
      {pwErrors[key] && (
        <p id={`pw-${key}-err`} className="text-xs text-red-400 mt-1">{pwErrors[key]}</p>
      )}
    </div>
  );

  return (
    <header className="h-16 bg-slate-900 border-b border-slate-800 flex items-center
                       justify-between px-4 md:px-6 flex-shrink-0">
      <div>
        <h2 className="text-sm font-medium text-slate-400">
          {ROLE_LABELS[user?.role] || user?.role?.replace(/_/g, ' ')} Portal
        </h2>
      </div>

      <div className="flex items-center gap-4">
        {/* Notifications */}
        <div className="relative" ref={notifRef}>
          <button
            type="button"
            onClick={() => setShowNotifications(v => !v)}
            className="relative p-2 text-slate-400 hover:text-white transition-colors"
            aria-label="Notifications"
          >
            <BellIcon className="w-6 h-6" />
            {unreadCount > 0 && (
              <span className="absolute top-1 right-1 w-4 h-4 bg-danger-500 rounded-full
                               text-xs text-white flex items-center justify-center font-bold">
                {unreadCount > 9 ? '9+' : unreadCount}
              </span>
            )}
          </button>

          {showNotifications && (
            <div className="absolute right-0 top-12 w-80 bg-slate-900 border border-slate-700
                            rounded-xl shadow-2xl z-50 overflow-hidden">
              <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
                <span className="font-semibold text-white text-sm">Notifications</span>
                {unreadCount > 0 && (
                  <button type="button" onClick={handleMarkAllRead}
                    className="text-xs text-primary-400 hover:text-primary-300">
                    Mark all read
                  </button>
                )}
              </div>
              <div className="max-h-80 overflow-y-auto">
                {items.length === 0 ? (
                  <p className="text-slate-500 text-sm text-center py-6">No notifications</p>
                ) : (
                  items.slice(0, 10).map(n => (
                    <button
                      key={n.id}
                      type="button"
                      onClick={() => handleMarkOneRead(n)}
                      className={`w-full text-left px-4 py-3 border-b border-slate-800 hover:bg-slate-800
                                  transition-colors ${!n.is_read ? 'bg-slate-800/50' : ''}`}
                    >
                      <p className="text-sm font-medium text-white">{n.title}</p>
                      <p className="text-xs text-slate-400 mt-0.5 line-clamp-2">{n.message}</p>
                    </button>
                  ))
                )}
              </div>
            </div>
          )}
        </div>

        {/* Account menu */}
        <div className="relative" ref={menuRef}>
          <button
            type="button"
            onClick={() => setShowMenu(v => !v)}
            className="w-8 h-8 bg-primary-600 rounded-full flex items-center justify-center
                       hover:ring-2 hover:ring-primary-400/60 transition-shadow"
            aria-label="Account menu"
            aria-haspopup="menu"
            aria-expanded={showMenu}
            title={user?.email || 'Account'}
          >
            <span className="text-xs font-bold text-white">
              {user?.first_name?.[0]}{user?.last_name?.[0]}
            </span>
          </button>

          {showMenu && (
            <div role="menu"
              className="absolute right-0 top-11 w-64 bg-slate-900 border border-slate-700
                          rounded-xl shadow-2xl z-50 overflow-hidden">
              <div className="px-4 py-3 border-b border-slate-800">
                <p className="text-sm font-medium text-white truncate">
                  {[user?.first_name, user?.last_name].filter(Boolean).join(' ') || user?.username || 'Account'}
                </p>
                <p className="text-xs text-slate-400 truncate">{user?.email}</p>
                {user?.institution_name && (
                  <p className="text-[11px] text-slate-500 truncate mt-0.5">{user.institution_name}</p>
                )}
              </div>
              <button
                type="button"
                role="menuitem"
                onClick={() => openProfileModal('password')}
                className="w-full flex items-center gap-2 px-4 py-2.5 text-sm text-slate-300
                           hover:bg-slate-800 hover:text-white transition-colors text-left"
              >
                <UserCircleIcon className="w-4 h-4 text-slate-400" />
                Profile &amp; Security
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => openProfileModal('password')}
                className="w-full flex items-center gap-2 px-4 py-2.5 text-sm text-slate-300
                           hover:bg-slate-800 hover:text-white transition-colors text-left"
              >
                <KeyIcon className="w-4 h-4 text-slate-400" />
                Change password
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => openProfileModal('security')}
                className="w-full flex items-center justify-between gap-2 px-4 py-2.5 text-sm text-slate-300
                           hover:bg-slate-800 hover:text-white transition-colors text-left"
              >
                <span className="flex items-center gap-2">
                  <ShieldCheckIcon className="w-4 h-4 text-slate-400" />
                  Two-factor auth (MFA)
                </span>
                <span className={`text-[10px] px-1.5 py-0.5 rounded-full border ${
                  user?.mfa_enabled
                    ? 'border-green-700 text-green-400 bg-green-900/30'
                    : 'border-slate-700 text-slate-400 bg-slate-800'
                }`}>
                  {user?.mfa_enabled ? 'On' : 'Off'}
                </span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={handleSignOut}
                className="w-full flex items-center gap-2 px-4 py-2.5 text-sm text-slate-300
                           hover:bg-slate-800 hover:text-white transition-colors text-left
                           border-t border-slate-800"
              >
                <ArrowRightOnRectangleIcon className="w-4 h-4 text-slate-400" />
                Sign out
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Profile & Security modal (with Change Password wired to /auth/change-password/) */}
      {showProfileModal && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4"
          data-testid="profile-security-modal"
          onClick={closeProfileModal}
          role="dialog" aria-modal="true" aria-labelledby="pw-modal-title">
          <div className="w-full max-w-lg max-h-[90vh] overflow-y-auto bg-slate-900 border border-slate-700
                          rounded-xl shadow-2xl p-6 space-y-5"
            onClick={e => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 id="pw-modal-title" className="text-lg font-semibold text-white flex items-center gap-2">
                  <UserCircleIcon className="w-5 h-5 text-primary-400" /> Profile &amp; Security
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  {[user?.first_name, user?.last_name].filter(Boolean).join(' ') || user?.username} · {user?.email}
                  {user?.institution_name ? ` · ${user.institution_name}` : ''}
                </p>
              </div>
              <button type="button" onClick={closeProfileModal} disabled={pwBusy}
                className="text-slate-400 hover:text-white disabled:opacity-50"
                aria-label="Close">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            {/* Modal tabs */}
            <div className="flex gap-2 border-b border-slate-800 pb-2" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={profileTab === 'password'}
                onClick={() => setProfileTab('password')}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors flex items-center gap-1.5 ${
                  profileTab === 'password'
                    ? 'bg-slate-800 text-white'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <KeyIcon className="w-3.5 h-3.5" /> Change Password
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={profileTab === 'security'}
                onClick={() => setProfileTab('security')}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors flex items-center gap-1.5 ${
                  profileTab === 'security'
                    ? 'bg-slate-800 text-white'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <ShieldCheckIcon className="w-3.5 h-3.5" /> Two-Factor Auth
              </button>
            </div>

            {profileTab === 'security' ? (
              <MfaSettings
                compact
                onStatusChange={(next) => {
                  if (typeof next?.mfa_enabled === 'boolean') {
                    dispatch(setMfaEnabled(next.mfa_enabled));
                  }
                }}
              />
            ) : pwDone ? (
              <div className="space-y-4">
                <div className="flex items-start gap-3 text-green-400">
                  <CheckCircleIcon className="w-5 h-5 mt-0.5 shrink-0" />
                  <div className="text-sm">
                    <p className="font-medium text-white">Password changed</p>
                    <p className="text-slate-400 mt-1">
                      Your new password is active and fresh session tokens have been issued.
                    </p>
                  </div>
                </div>
                <div className="flex justify-end">
                  <button type="button" onClick={closeProfileModal} className="btn-primary text-sm">
                    Done
                  </button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleChangePassword} className="space-y-4" noValidate>
                {field('old_password', 'Current password', 'current-password')}
                {field('new_password', 'New password (min. 8 characters)', 'new-password')}
                {field('confirm_password', 'Confirm new password', 'new-password')}

                <label className="flex items-center gap-2 text-xs text-slate-400 cursor-pointer select-none">
                  <input type="checkbox" checked={showPw}
                    onChange={e => setShowPw(e.target.checked)} />
                  {showPw ? <EyeSlashIcon className="w-3.5 h-3.5" /> : <EyeIcon className="w-3.5 h-3.5" />}
                  Show passwords
                </label>

                {pwServerError && (
                  <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-sm text-red-300"
                    role="alert">
                    {pwServerError}
                  </div>
                )}

                <div className="flex justify-end gap-3 pt-1">
                  <button type="button" onClick={closeProfileModal} disabled={pwBusy}
                    className="btn-secondary text-sm">
                    Cancel
                  </button>
                  <button type="submit" disabled={pwBusy} className="btn-primary text-sm disabled:opacity-60">
                    {pwBusy ? 'Saving…' : 'Update password'}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
