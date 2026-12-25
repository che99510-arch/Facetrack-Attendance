import React, { useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { useNavigate, useSearchParams, Link } from 'react-router-dom';
import { login, completeMfa, clearError, clearMfaChallenge } from '../../store/slices/authSlice';
import { getDefaultRoute, isAllowedNextPath } from '../../utils/roleRoutes';
import { isRememberDeviceEnabled } from '../../services/api';
import { EyeIcon, EyeSlashIcon, ShieldCheckIcon } from '@heroicons/react/24/outline';

const NON_OPERATIONAL_INSTITUTION_STATUSES = new Set([
  'intake', 'pending_verification', 'pending_approval',
  'proof_verified', 'rejected', 'suspended', 'expired',
]);

export default function LoginPage() {
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const nextParam = searchParams.get('next');
  const emailParam = searchParams.get('email') || '';
  const { loading, error, mfaRequired, challengeToken, pendingRemember, pendingEmail } = useSelector(s => s.auth);

  const rememberedEmail = typeof window !== 'undefined'
    ? (localStorage.getItem('facetrack_remembered_email') || '')
    : '';

  const [form, setForm] = useState({
    email: emailParam || rememberedEmail,
    password: '',
    remember: isRememberDeviceEnabled(),
  });
  const [showPassword, setShowPassword] = useState(false);
  const [mfaCode, setMfaCode] = useState('');
  const [useRecovery, setUseRecovery] = useState(false);

  const handleChange = (e) => {
    const { name, value, type, checked } = e.target;
    dispatch(clearError());
    setForm(f => ({ ...f, [name]: type === 'checkbox' ? checked : value }));
  };

  // Deep links: /login?next=/app/devices → land there after sign-in only when
  // the signed-in user is allowed to access that path. Non-operational school_admins
  // route cleanly to /onboarding/pending; all other roles use getDefaultRoute(user).
  const destinationFor = (signedInUser) => {
    if (isAllowedNextPath(signedInUser, nextParam)) {
      return nextParam;
    }
    if (
      signedInUser?.role === 'school_admin'
      && signedInUser?.institution
      && NON_OPERATIONAL_INSTITUTION_STATUSES.has(
        (signedInUser.institution_status || '').toLowerCase()
      )
    ) {
      return '/onboarding/pending';
    }
    return getDefaultRoute(signedInUser);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    const result = await dispatch(login({
      email: form.email.trim(),
      password: form.password,
      remember: form.remember,
    }));
    if (login.fulfilled.match(result) && !result.payload.mfaRequired) {
      navigate(destinationFor(result.payload.user), { replace: true });
    }
  };

  const handleMfaSubmit = async (e) => {
    e.preventDefault();
    const result = await dispatch(completeMfa({
      challengeToken,
      code: mfaCode.trim(),
      recovery: useRecovery,
      remember: pendingRemember,
      email: pendingEmail || form.email.trim(),
    }));
    if (completeMfa.fulfilled.match(result)) {
      navigate(destinationFor(result.payload.user), { replace: true });
    }
  };

  const cancelMfa = () => {
    dispatch(clearMfaChallenge());
    dispatch(clearError());
    setMfaCode('');
    setUseRecovery(false);
  };

  if (mfaRequired) {
    return (
      <div className="card">
        <div className="flex items-center gap-2 mb-2">
          <ShieldCheckIcon className="w-6 h-6 text-primary-400" />
          <h2 className="text-xl font-semibold text-white">Two-factor verification</h2>
        </div>
        <p className="text-sm text-slate-400 mb-5">
          {useRecovery
            ? 'Enter one of your single-use recovery codes to finish signing in.'
            : 'Enter the 6-digit code from your authenticator app.'}
        </p>

        {error && (
          <div className="mb-4 p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleMfaSubmit} className="space-y-4">
          <div>
            <label className="label" htmlFor="mfa-code">
              {useRecovery ? 'Recovery code' : 'Authentication code'}
            </label>
            <input
              id="mfa-code"
              name="mfa-code"
              type="text"
              inputMode={useRecovery ? 'text' : 'numeric'}
              autoComplete="one-time-code"
              autoFocus
              required
              className="input tracking-widest"
              placeholder={useRecovery ? 'xxxxxxxxxx' : '000000'}
              maxLength={useRecovery ? 32 : 6}
              value={mfaCode}
              onChange={(e) => { dispatch(clearError()); setMfaCode(e.target.value); }}
            />
          </div>
          <button type="submit" disabled={loading}
            className="btn-primary w-full flex items-center justify-center gap-2">
            {loading ? (
              <>
                <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                Verifying...
              </>
            ) : 'Verify and sign in'}
          </button>
        </form>

        <div className="flex items-center justify-between mt-4 text-xs">
          <button type="button" onClick={() => { setUseRecovery(!useRecovery); setMfaCode(''); dispatch(clearError()); }}
            className="text-slate-400 hover:text-primary-400">
            {useRecovery ? 'Use authenticator app instead' : 'Use a recovery code instead'}
          </button>
          <button type="button" onClick={cancelMfa}
            className="text-slate-400 hover:text-white">
            Back to login
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="card">
      <h2 className="text-xl font-semibold text-white mb-6">Sign in to your account</h2>

      {error && (
        <div className="mb-4 p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm" role="alert">
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="label" htmlFor="email">Email address</label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            required
            className="input"
            placeholder="you@university.edu"
            value={form.email}
            onChange={handleChange}
          />
        </div>

        <div>
          <label className="label" htmlFor="password">Password</label>
          <div className="relative">
            <input
              id="password"
              name="password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              required
              className="input pr-10"
              placeholder="••••••••"
              value={form.password}
              onChange={handleChange}
            />
            <button
              type="button"
              onClick={() => setShowPassword(!showPassword)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
              aria-label={showPassword ? 'Hide password' : 'Show password'}
            >
              {showPassword
                ? <EyeSlashIcon className="w-5 h-5" />
                : <EyeIcon className="w-5 h-5" />}
            </button>
          </div>
        </div>

        <div className="flex items-center justify-between gap-2 pt-0.5">
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer select-none">
            <input
              id="remember"
              name="remember"
              type="checkbox"
              checked={form.remember}
              onChange={handleChange}
              className="rounded border-slate-700 bg-slate-900 text-primary-600 focus:ring-primary-500"
            />
            Remember me for 30 days
          </label>
          <Link to="/forgot-password"
            className="text-xs text-slate-400 hover:text-primary-400">
            Forgot password?
          </Link>
        </div>

        <button
          type="submit"
          disabled={loading}
          className="btn-primary w-full flex items-center justify-center gap-2 mt-2"
        >
          {loading ? (
            <>
              <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
              Signing in...
            </>
          ) : 'Sign in'}
        </button>
      </form>

      <div className="mt-5 pt-4 border-t border-slate-800/80 space-y-2 text-center text-xs text-slate-400">
        <p>
          New institution?{' '}
          <Link to="/request-access" className="text-primary-400 hover:underline font-medium">
            Request access
          </Link>
          {' · '}
          <Link to="/invite" className="text-primary-300 hover:underline">
            Have an invite code?
          </Link>
        </p>
        <p className="text-slate-500 space-x-2 pt-1">
          <Link to="/privacy" className="hover:text-slate-300">Privacy</Link>
          <span>·</span>
          <Link to="/terms" className="hover:text-slate-300">Terms</Link>
          <span>·</span>
          <Link to="/biometric-consent" className="hover:text-slate-300">Biometric Consent</Link>
        </p>
      </div>
    </div>
  );
}
