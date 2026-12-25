import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import api, { extractApiErrorSync } from '../../services/api';
import { ShieldCheckIcon } from '@heroicons/react/24/outline';

/**
 * MFA enrolment / management panel (Stage 3 + Phase 2 Profile Modal support).
 * - Shows current MFA state
 * - Starts enrolment → QR code + manual secret → confirm with 6-digit code
 * - Displays one-time recovery codes
 * - Disable / regenerate recovery codes (password re-entry required)
 */
export default function MfaSettings({ compact = false, onStatusChange }) {
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [step, setStep] = useState('idle'); // idle | enrol | recovery
  const [enrolment, setEnrolment] = useState(null);
  const [code, setCode] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState([]);
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);

  const loadStatus = async () => {
    try {
      const { data } = await api.get('/auth/mfa/status/');
      const next = data.data || data;
      setStatus(next);
      if (onStatusChange) onStatusChange(next);
    } catch (_) {
      const fallback = { mfa_enabled: false, mfa_required: false, recovery_codes_remaining: 0 };
      setStatus(fallback);
      if (onStatusChange) onStatusChange(fallback);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { loadStatus(); }, []);

  const beginEnrol = async () => {
    setBusy(true);
    try {
      const { data } = await api.post('/auth/mfa/enrol/');
      setEnrolment(data.data || data);
      setStep('enrol');
    } catch (err) {
      toast.error(err.response?.data?.error?.message
        || err.response?.data?.detail || 'Could not start enrolment.');
    } finally {
      setBusy(false);
    }
  };

  const confirmEnrol = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { data } = await api.post('/auth/mfa/enrol/confirm/', { code });
      const payload = data.data || data;
      setRecoveryCodes(payload.recovery_codes || []);
      setStep('recovery');
      setCode('');
      toast.success('Two-factor authentication enabled.');
      loadStatus();
    } catch (err) {
      toast.error(err.response?.data?.error?.message
        || err.response?.data?.detail || 'Invalid code.');
    } finally {
      setBusy(false);
    }
  };

  const disableMfa = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.post('/auth/mfa/disable/', { password });
      setPassword('');
      toast.success('Two-factor authentication disabled.');
      setStep('idle');
      loadStatus();
    } catch (err) {
      toast.error(err.response?.data?.error?.message
        || err.response?.data?.detail || 'Could not disable MFA.');
    } finally {
      setBusy(false);
    }
  };

  const regenerate = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { data } = await api.post('/auth/mfa/recovery-codes/', { password });
      setRecoveryCodes((data.data || data).recovery_codes || []);
      setPassword('');
      setStep('recovery');
      toast.success('Recovery codes regenerated.');
      loadStatus();
    } catch (err) {
      toast.error(err.response?.data?.error?.message
        || err.response?.data?.detail || 'Could not regenerate codes.');
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className={compact ? 'text-xs text-slate-400 py-2' : 'card text-sm text-slate-400'}>
        Loading MFA status…
      </div>
    );
  }

  return (
    <div className={compact ? 'rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-4' : 'card space-y-4'}>
      <div className="flex items-center gap-2">
        <ShieldCheckIcon className={`w-5 h-5 ${status?.mfa_enabled ? 'text-green-400' : 'text-slate-400'}`} />
        <h3 className="text-sm font-semibold text-slate-200">Two-factor authentication</h3>
        <span className={`ml-auto text-xs px-2 py-0.5 rounded-full border ${
          status?.mfa_enabled
            ? 'bg-green-900/30 border-green-700 text-green-400'
            : 'bg-slate-800 border-slate-700 text-slate-400'}`}>
          {status?.mfa_enabled ? 'Enabled' : 'Disabled'}
        </span>
      </div>

      {status?.mfa_required && !status?.mfa_enabled && (
        <p className="text-xs text-amber-400">
          Two-factor authentication is required for your role. Please enable it now.
        </p>
      )}

      {step === 'idle' && (
        <>
          {!status?.mfa_enabled ? (
            <button type="button" onClick={beginEnrol} disabled={busy}
              className="btn-primary text-sm">
              {busy ? 'Preparing…' : 'Enable two-factor authentication'}
            </button>
          ) : (
            <div className="space-y-3">
              <p className="text-xs text-slate-400">
                Recovery codes remaining: {status.recovery_codes_remaining}
              </p>
              <form onSubmit={regenerate} className="flex gap-2">
                <input type="password" className="input" placeholder="Confirm password"
                       value={password} onChange={(e) => setPassword(e.target.value)} required />
                <button type="submit" disabled={busy} className="btn-secondary text-sm whitespace-nowrap">
                  New recovery codes
                </button>
              </form>
              <form onSubmit={disableMfa} className="flex gap-2">
                <input type="password" className="input" placeholder="Confirm password to disable"
                       value={password} onChange={(e) => setPassword(e.target.value)} required />
                <button type="submit" disabled={busy}
                  className="text-sm px-3 py-2 rounded-lg border border-red-700 text-red-400 hover:bg-red-900/20 whitespace-nowrap">
                  Disable MFA
                </button>
              </form>
            </div>
          )}
        </>
      )}

      {step === 'enrol' && enrolment && (
        <div className="space-y-4">
          <p className="text-xs text-slate-400">
            Scan this QR code with your authenticator app, then enter the 6-digit code it shows.
          </p>
          <div className="flex justify-center">
            <img src={enrolment.qr_code} alt="MFA QR code" className="w-44 h-44 rounded-lg bg-white p-2" />
          </div>
          <div className="text-xs text-slate-500 break-all">
            Or enter this key manually: <code className="text-slate-300">{enrolment.secret}</code>
          </div>
          <form onSubmit={confirmEnrol} className="flex gap-2">
            <input className="input tracking-widest" maxLength={6} inputMode="numeric"
                   placeholder="000000" value={code}
                   onChange={(e) => setCode(e.target.value)} required />
            <button type="submit" disabled={busy} className="btn-primary text-sm whitespace-nowrap">
              Confirm
            </button>
          </form>
          <button type="button" onClick={() => { setStep('idle'); setEnrolment(null); }}
            className="text-xs text-slate-400 hover:text-white">
            Cancel
          </button>
        </div>
      )}

      {step === 'recovery' && (
        <div className="space-y-3">
          <p className="text-xs text-amber-400">
            Save these recovery codes somewhere safe. Each can be used once and will
            not be shown again.
          </p>
          <div className="grid grid-cols-2 gap-1 font-mono text-xs text-slate-200
                          bg-slate-900 border border-slate-700 rounded-lg p-3">
            {recoveryCodes.map((c) => <span key={c}>{c}</span>)}
          </div>
          <button type="button" onClick={() => { setStep('idle'); setRecoveryCodes([]); }}
            className="btn-primary text-sm">
            I have saved my codes
          </button>
        </div>
      )}
    </div>
  );
}
