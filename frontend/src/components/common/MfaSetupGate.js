import React, { useCallback, useEffect, useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  ShieldCheckIcon, ClipboardDocumentIcon, ArrowRightOnRectangleIcon,
  KeyIcon, ExclamationTriangleIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import { logout, setMfaEnabled, isMfaSetupRequired } from '../../store/slices/authSlice';
import { ROLE_LABELS } from '../../utils/roleRoutes';

/**
 * MfaSetupGate — enforces mandatory TOTP MFA enrolment on first login for
 * Platform Admin (super_admin) and School Admin (school_admin) accounts.
 *
 * Cannot be dismissed or bypassed until the authenticator app is verified
 * via POST /api/v1/auth/mfa/enrol/confirm/ and the user confirms saving the
 * one-time recovery codes.
 */
export default function MfaSetupGate({ children }) {
  const dispatch = useDispatch();
  const { user } = useSelector(s => s.auth);
  const setupRequired = isMfaSetupRequired(user);

  const [step, setStep] = useState('loading'); // loading | enrol | recovery | error
  const [enrolment, setEnrolment] = useState(null);
  const [code, setCode] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copiedSecret, setCopiedSecret] = useState(false);
  const [copiedCodes, setCopiedCodes] = useState(false);

  const startEnrolment = useCallback(async () => {
    setBusy(true);
    setError('');
    setStep('loading');
    try {
      const { data } = await api.post('/auth/mfa/enrol/');
      const payload = data.data || data;
      setEnrolment(payload);
      setStep('enrol');
    } catch (err) {
      setError(extractApiErrorSync(err, 'Could not start TOTP MFA enrolment. Please retry.'));
      setStep('error');
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (setupRequired && step === 'loading' && !enrolment && !busy && !error) {
      startEnrolment();
    }
  }, [setupRequired, step, enrolment, busy, error, startEnrolment]);

  const handleConfirm = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const { data } = await api.post('/auth/mfa/enrol/confirm/', { code: code.trim() });
      const payload = data.data || data;
      setRecoveryCodes(payload.recovery_codes || []);
      setCode('');
      setStep('recovery');
      toast.success('Two-factor authentication enabled.');
    } catch (err) {
      setError(extractApiErrorSync(err, 'Invalid 6-digit code. Check your authenticator app and try again.'));
    } finally {
      setBusy(false);
    }
  };

  const handleCopySecret = async () => {
    if (!enrolment?.secret) return;
    try {
      await navigator.clipboard?.writeText(enrolment.secret);
      setCopiedSecret(true);
      setTimeout(() => setCopiedSecret(false), 2000);
      toast.success('Secret key copied');
    } catch (_) {
      toast.error('Could not copy secret key');
    }
  };

  const handleCopyCodes = async () => {
    if (!recoveryCodes.length) return;
    try {
      await navigator.clipboard?.writeText(recoveryCodes.join('\n'));
      setCopiedCodes(true);
      setTimeout(() => setCopiedCodes(false), 2000);
      toast.success('Recovery codes copied');
    } catch (_) {
      toast.error('Could not copy recovery codes');
    }
  };

  const handleFinish = () => {
    dispatch(setMfaEnabled(true));
    toast.success('MFA verified — welcome to FaceTrack');
  };

  const handleSignOut = async () => {
    await dispatch(logout());
  };

  if (!setupRequired) {
    return children;
  }

  const roleLabel = ROLE_LABELS[user?.role] || user?.role?.replace(/_/g, ' ') || 'Administrator';

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-4" data-testid="mfa-setup-gate">
      <div className="w-full max-w-lg bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl p-6 sm:p-8 space-y-5">
        {/* Header */}
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="w-11 h-11 rounded-xl bg-primary-600/20 border border-primary-500/40
                            flex items-center justify-center shrink-0">
              <ShieldCheckIcon className="w-6 h-6 text-primary-400" />
            </div>
            <div>
              <span className="inline-block text-[11px] font-semibold uppercase tracking-wider
                               text-amber-300 bg-amber-900/30 border border-amber-700/60
                               rounded-full px-2.5 py-0.5 mb-1">
                Required on first admin login
              </span>
              <h1 className="text-xl font-bold text-white">Set up Two-Factor Authentication</h1>
              <p className="text-xs text-slate-400 mt-0.5">
                {roleLabel} · {user?.email}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleSignOut}
            className="btn-secondary text-xs flex items-center gap-1.5 shrink-0"
          >
            <ArrowRightOnRectangleIcon className="w-4 h-4" /> Sign out
          </button>
        </div>

        <p className="text-sm text-slate-300 leading-relaxed">
          Platform Admin and School Admin accounts require an authenticator app (TOTP)
          to protect institutional biometric and attendance records. Complete setup once
          to unlock your workspace.
        </p>

        {error && (
          <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-300 text-sm
                          flex items-start gap-2" role="alert">
            <ExclamationTriangleIcon className="w-5 h-5 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        {step === 'loading' && (
          <div className="py-8 text-center space-y-3">
            <div className="w-8 h-8 border-2 border-primary-500 border-t-transparent
                            rounded-full animate-spin mx-auto" />
            <p className="text-sm text-slate-400">Generating your secure TOTP secret…</p>
          </div>
        )}

        {step === 'error' && (
          <div className="space-y-3">
            <button type="button" onClick={startEnrolment} disabled={busy} className="btn-primary w-full">
              {busy ? 'Retrying…' : 'Retry MFA Setup'}
            </button>
          </div>
        )}

        {step === 'enrol' && enrolment && (
          <div className="space-y-5">
            <div className="flex flex-col sm:flex-row items-center gap-5 p-4 rounded-xl
                            bg-slate-950/70 border border-slate-800">
              <img
                src={enrolment.qr_code}
                alt="Scan with your authenticator app"
                className="w-40 h-40 rounded-lg bg-white p-2 shrink-0"
              />
              <div className="space-y-2 min-w-0 flex-1">
                <p className="text-sm font-medium text-white">1. Scan QR code</p>
                <p className="text-xs text-slate-400">
                  Open Google Authenticator, Authy, 1Password, or Microsoft Authenticator
                  and scan this code.
                </p>
                <div className="pt-1">
                  <p className="text-[11px] text-slate-500 mb-1">Or enter this key manually:</p>
                  <div className="flex items-center gap-2">
                    <code className="px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700
                                     text-primary-300 text-xs font-mono break-all flex-1">
                      {enrolment.secret}
                    </code>
                    <button
                      type="button"
                      onClick={handleCopySecret}
                      className="btn-secondary text-xs px-2.5 py-1.5 flex items-center gap-1 shrink-0"
                    >
                      <ClipboardDocumentIcon className="w-4 h-4" />
                      {copiedSecret ? 'Copied' : 'Copy'}
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <form onSubmit={handleConfirm} className="space-y-3">
              <div>
                <label htmlFor="mfa-setup-code" className="label flex items-center gap-1.5">
                  <KeyIcon className="w-4 h-4 text-primary-400" />
                  2. Enter the 6-digit verification code
                </label>
                <input
                  id="mfa-setup-code"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  autoFocus
                  required
                  maxLength={6}
                  className="input tracking-[0.35em] text-center text-lg font-mono"
                  placeholder="000000"
                  value={code}
                  onChange={(e) => { setError(''); setCode(e.target.value); }}
                />
              </div>
              <button
                type="submit"
                disabled={busy || code.trim().length < 6}
                className="btn-primary w-full flex items-center justify-center gap-2 disabled:opacity-60"
              >
                {busy ? (
                  <>
                    <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                    Verifying…
                  </>
                ) : 'Verify and Enable MFA'}
              </button>
            </form>
          </div>
        )}

        {step === 'recovery' && (
          <div className="space-y-4">
            <div className="p-3 bg-green-900/30 border border-green-700 rounded-lg text-green-300 text-sm">
              Two-factor authentication is now active on your account.
            </div>
            <p className="text-sm text-amber-300">
              Save these 10 single-use recovery codes somewhere safe. If you lose your
              authenticator device, each code can be used once to sign in.
            </p>
            <div className="grid grid-cols-2 gap-2 font-mono text-xs text-slate-200
                            bg-slate-950 border border-slate-700 rounded-lg p-4">
              {recoveryCodes.map((c) => (
                <span key={c} className="px-2 py-1 rounded bg-slate-900/80 text-center">{c}</span>
              ))}
            </div>
            <div className="flex flex-col sm:flex-row gap-2.5">
              <button
                type="button"
                onClick={handleCopyCodes}
                className="btn-secondary text-sm flex-1 flex items-center justify-center gap-2"
              >
                <ClipboardDocumentIcon className="w-4 h-4" />
                {copiedCodes ? 'Codes Copied' : 'Copy Recovery Codes'}
              </button>
              <button
                type="button"
                onClick={handleFinish}
                className="btn-primary text-sm flex-1"
              >
                I have saved my codes — Continue
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
