import React, { useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { useNavigate, useSearchParams, Link } from 'react-router-dom';
import { login, completeMfa, clearError, clearMfaChallenge } from '../../store/slices/authSlice';
import { getDefaultRoute } from '../../utils/roleRoutes';
import { EyeIcon, EyeSlashIcon, ShieldCheckIcon } from '@heroicons/react/24/outline';

export default function LoginPage() {
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const nextParam = searchParams.get('next');
  const { loading, error, mfaRequired, challengeToken } = useSelector(s => s.auth);
  const [form, setForm] = useState({ email: '', password: '' });
  const [showPassword, setShowPassword] = useState(false);
  const [mfaCode, setMfaCode] = useState('');
  const [useRecovery, setUseRecovery] = useState(false);

  const handleChange = (e) => {
    dispatch(clearError());
    setForm(f => ({ ...f, [e.target.name]: e.target.value }));
  };

  // Deep links: /login?next=/app/devices → land there after sign-in, but
  // only for a same-origin path (never an external URL).
  const destinationFor = (role) =>
    (nextParam && nextParam.startsWith('/') && !nextParam.startsWith('//'))
      ? nextParam
      : getDefaultRoute(role);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const result = await dispatch(login(form));
    if (login.fulfilled.match(result) && !result.payload.mfaRequired) {
      navigate(destinationFor(result.payload.user.role), { replace: true });
    }
  };

  const handleMfaSubmit = async (e) => {
    e.preventDefault();
    const result = await dispatch(completeMfa({
      challengeToken, code: mfaCode.trim(), recovery: useRecovery,
    }));
    if (completeMfa.fulfilled.match(result)) {
      navigate(destinationFor(result.payload.user.role), { replace: true });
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
            ? 'Enter one of your recovery codes to finish signing in.'
            : 'Enter the 6-digit code from your authenticator app.'}
        </p>

        {error && (
          <div className="mb-4 p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm">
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
        <div className="mb-4 p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm">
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
          <div className="mt-1.5 text-right">
            <Link to="/forgot-password"
              className="text-xs text-slate-400 hover:text-primary-400">
              Forgot password?
            </Link>
          </div>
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

      <p className="text-center text-xs text-slate-500 mt-6">
        FaceTrack Attendance System v1.0
      </p>
      <p className="text-center text-xs text-slate-500 mt-2 space-x-2">
        <Link to="/privacy" className="hover:text-slate-300">Privacy</Link>
        <span>·</span>
        <Link to="/terms" className="hover:text-slate-300">Terms</Link>
        <span>·</span>
        <Link to="/biometric-consent" className="hover:text-slate-300">Biometric Consent</Link>
      </p>
      <p className="text-center text-sm text-slate-500 mt-3">
        New institution?{' '}
        <Link to="/register" className="text-primary-400 hover:underline">
          Register for a free trial
        </Link>
      </p>
    </div>
  );
}
