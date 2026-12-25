import React, { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import {
  CheckCircleIcon, EnvelopeIcon, KeyIcon, ArrowRightIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';

const INSTITUTION_TYPES = [
  'University', 'Polytechnic', 'College of Education', 'Secondary School',
  'Vocational / Training Institute', 'Other',
];

/**
 * /request-access (canonical) and /register (backwards-compatible alias).
 *
 * Two-track institutional onboarding:
 *  - Track 1 (Standard Request Access): PENDING_EMAIL -> email verify -> PENDING_APPROVAL
 *  - Track 2 (Single-use hashed Invite Code): validates code and activates TRIAL_ACTIVE / ACTIVE immediately
 */
export default function RegisterPage() {
  const [searchParams] = useSearchParams();
  const initialInvite = searchParams.get('invite_code') || '';

  const [form, setForm] = useState({
    institution_name: '',
    institution_code: '',
    institution_type: 'University',
    country: '',
    first_name: '',
    last_name: '',
    email: '',
    password: '',
    confirm_password: '',
    notes: '',
    invite_code: initialInvite,
  });
  const [showInviteField, setShowInviteField] = useState(Boolean(initialInvite));
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [resendBusy, setResendBusy] = useState(false);
  const [resendMsg, setResendMsg] = useState('');

  const set = (field) => (e) =>
    setForm((prev) => ({ ...prev, [field]: e.target.value }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (form.password !== form.confirm_password) {
      toast.error('Passwords do not match');
      return;
    }
    setLoading(true);
    try {
      const r = await api.post('/register/', {
        institution_name: form.institution_name.trim(),
        institution_code: form.institution_code.trim(),
        institution_type: form.institution_type,
        country: form.country.trim(),
        first_name: form.first_name.trim(),
        last_name: form.last_name.trim(),
        email: form.email.trim(),
        password: form.password,
        notes: form.notes.trim(),
        invite_code: form.invite_code.trim(),
      });
      const payload = r.data?.data || r.data;
      setResult(payload);
      if (payload.track === 'invite' && payload.is_operational) {
        toast.success('Institution activated — sign in to complete MFA setup.');
      } else {
        toast.success('Application submitted — check your email to verify.');
      }
    } catch (err) {
      const details = err.response?.data?.error?.details || err.response?.data;
      if (details && typeof details === 'object' && !details.error) {
        const msgs = Object.values(details).flat().filter((m) => typeof m === 'string');
        if (msgs.length) {
          msgs.slice(0, 3).forEach((msg) => toast.error(msg));
        } else {
          toast.error(extractApiErrorSync(err, 'Registration failed'));
        }
      } else {
        toast.error(extractApiErrorSync(err, 'Registration failed'));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleResend = async () => {
    setResendBusy(true);
    setResendMsg('');
    try {
      const r = await api.post('/register/resend-verification/', { email: form.email.trim() });
      const payload = r.data?.data || r.data;
      setResendMsg(payload.message || 'If a pending application exists, a new verification link has been sent.');
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not resend verification email.'));
    } finally {
      setResendBusy(false);
    }
  };

  if (result) {
    const isInviteActivated = result.track === 'invite' && result.is_operational;
    if (isInviteActivated) {
      return (
        <div className="text-center space-y-5">
          <div className="w-16 h-16 bg-green-900/40 border border-green-500 rounded-full
                          flex items-center justify-center mx-auto">
            <CheckCircleIcon className="w-8 h-8 text-green-400" />
          </div>
          <div>
            <span className="inline-block text-xs font-semibold px-2.5 py-0.5 rounded-full
                             bg-green-900/40 border border-green-700 text-green-300 mb-2">
              {result.lifecycle_stage || result.status}
            </span>
            <h2 className="text-xl font-bold text-white">Your institution is active</h2>
            <p className="text-slate-400 text-sm mt-2 max-w-sm mx-auto">
              <strong className="text-white">{result.institution_name}</strong> was activated using
              your single-use invite code
              {result.trial_ends_at ? ' (30-day pilot active).' : '.'} Sign in to configure
              mandatory two-factor authentication and open your dashboard.
            </p>
          </div>
          <Link
            to={`/login?email=${encodeURIComponent(result.email || form.email)}`}
            className="btn-primary inline-flex items-center justify-center gap-2 w-full"
          >
            Sign in &amp; set up MFA <ArrowRightIcon className="w-4 h-4" />
          </Link>
        </div>
      );
    }

    return (
      <div className="space-y-5 text-center">
        <div className="w-16 h-16 bg-primary-900/40 border border-primary-500 rounded-full
                        flex items-center justify-center mx-auto">
          <EnvelopeIcon className="w-8 h-8 text-primary-300" />
        </div>
        <div>
          <span className="inline-block text-xs font-semibold px-2.5 py-0.5 rounded-full
                           bg-amber-900/40 border border-amber-700 text-amber-300 mb-2">
            Status: {result.lifecycle_stage || 'PENDING_EMAIL'}
          </span>
          <h2 className="text-xl font-bold text-white">Verify your email</h2>
          <p className="text-slate-400 text-sm mt-2 max-w-sm mx-auto">
            We sent a single-use verification link to <strong className="text-white">{result.email || form.email}</strong>.
          </p>
        </div>

        <ol className="text-left text-xs text-slate-300 space-y-2 bg-slate-900 border border-slate-800 rounded-xl p-4">
          <li className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-full bg-amber-500/20 text-amber-300 font-semibold flex items-center justify-center text-[11px]">1</span>
            <span><strong className="text-white">PENDING_EMAIL</strong> — Click the link sent to your inbox.</span>
          </li>
          <li className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-full bg-slate-800 text-slate-400 font-semibold flex items-center justify-center text-[11px]">2</span>
            <span><strong className="text-white">PENDING_APPROVAL</strong> — Confirm your institutional domain (or redeem an invite code).</span>
          </li>
          <li className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-full bg-slate-800 text-slate-400 font-semibold flex items-center justify-center text-[11px]">3</span>
            <span><strong className="text-white">TRIAL / ACTIVE</strong> — Platform admin approves &amp; activates your pilot.</span>
          </li>
        </ol>

        <div className="space-y-2.5">
          <Link to={`/login?email=${encodeURIComponent(result.email || form.email)}`}
            className="btn-primary w-full block text-center text-sm">
            Go to Sign In / Onboarding Status
          </Link>
          <button
            type="button"
            onClick={handleResend}
            disabled={resendBusy}
            className="btn-secondary w-full text-sm disabled:opacity-60"
          >
            {resendBusy ? 'Sending…' : 'Resend verification email'}
          </button>
          {resendMsg && <p className="text-xs text-slate-400" role="status">{resendMsg}</p>}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6 w-full max-w-md">
      <div>
        <h1 className="text-2xl font-bold text-white">Request institutional access</h1>
        <p className="text-slate-400 text-sm mt-1">
          Submit an access request for your institution. Verify your email, then a platform
          administrator reviews your request — or enter a single-use invite code to activate immediately.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Institution details */}
        <div className="card space-y-4">
          <h2 className="text-sm font-semibold text-slate-300 uppercase tracking-wider">
            Institution
          </h2>
          <div>
            <label className="label" htmlFor="reg-inst-name">Institution Name</label>
            <input id="reg-inst-name" className="input" required value={form.institution_name}
                   onChange={set('institution_name')}
                   placeholder="University of Example" />
          </div>
          <div>
            <label className="label" htmlFor="reg-inst-code">Institution Code</label>
            <input id="reg-inst-code" className="input" required value={form.institution_code}
                   onChange={set('institution_code')}
                   placeholder="UOEX" maxLength={16} />
            <p className="text-xs text-slate-500 mt-1">
              Short unique abbreviation, e.g. UNIZIK, LASU, UB
            </p>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label" htmlFor="reg-inst-type">Institution Type</label>
              <select id="reg-inst-type" className="input" value={form.institution_type}
                      onChange={set('institution_type')}>
                {INSTITUTION_TYPES.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="reg-country">Country</label>
              <input id="reg-country" className="input" value={form.country}
                     onChange={set('country')} placeholder="Cameroon" />
            </div>
          </div>
        </div>

        {/* Admin account */}
        <div className="card space-y-4">
          <h2 className="text-sm font-semibold text-slate-300 uppercase tracking-wider">
            Your School Admin Account
          </h2>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label" htmlFor="reg-first">First Name</label>
              <input id="reg-first" className="input" value={form.first_name}
                     onChange={set('first_name')} placeholder="Ada" />
            </div>
            <div>
              <label className="label" htmlFor="reg-last">Last Name</label>
              <input id="reg-last" className="input" value={form.last_name}
                     onChange={set('last_name')} placeholder="Lovelace" />
            </div>
          </div>
          <div>
            <label className="label" htmlFor="reg-email">Work Email</label>
            <input id="reg-email" className="input" type="email" required value={form.email}
                   onChange={set('email')} placeholder="admin@university.edu" />
          </div>
          <div>
            <label className="label" htmlFor="reg-password">Password</label>
            <input id="reg-password" className="input" type="password" required minLength={8}
                   value={form.password} onChange={set('password')}
                   placeholder="At least 8 characters" />
          </div>
          <div>
            <label className="label" htmlFor="reg-confirm">Confirm Password</label>
            <input id="reg-confirm" className="input" type="password" required value={form.confirm_password}
                   onChange={set('confirm_password')} placeholder="Repeat password" />
          </div>
        </div>

        {/* Optional invite code (Track 2) */}
        <div className="card space-y-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
              <KeyIcon className="w-4 h-4 text-primary-400" />
              Single-Use Invite Code (optional)
            </span>
            <button
              type="button"
              onClick={() => setShowInviteField(v => !v)}
              className="text-xs text-primary-400 hover:text-primary-300"
            >
              {showInviteField ? 'Hide' : 'I have a code'}
            </button>
          </div>
          {showInviteField && (
            <div>
              <label className="label" htmlFor="reg-invite-code">Invite / Referral Code</label>
              <input
                id="reg-invite-code"
                className="input font-mono text-sm"
                value={form.invite_code}
                onChange={set('invite_code')}
                placeholder="Paste your single-use invite code"
              />
              <p className="text-xs text-slate-400 mt-1">
                Providing a valid single-use code activates your institution immediately into
                a 30-day trial or active workspace instead of waiting for manual approval.
              </p>
            </div>
          )}
        </div>

        {/* Optional notes */}
        <div className="card space-y-3">
          <label className="label" htmlFor="reg-notes">Notes for the review team (optional)</label>
          <textarea id="reg-notes" className="input" rows={2} value={form.notes}
                    onChange={set('notes')}
                    placeholder="Number of lecture halls, student cohort size, or existing SMS" />
        </div>

        <button type="submit" disabled={loading} className="btn-primary w-full">
          {loading
            ? 'Submitting…'
            : form.invite_code.trim()
              ? 'Activate Institution with Invite Code'
              : 'Request Access'}
        </button>
      </form>

      <div className="text-center text-sm text-slate-500 space-y-2">
        <p>
          Already have an account?{' '}
          <Link to="/login" className="text-primary-400 hover:underline">Log in</Link>
        </p>
        <p className="text-xs">
          Have an invitation link or code?{' '}
          <Link to="/invite" className="text-primary-400 hover:underline">
            Redeem invite code
          </Link>
        </p>
      </div>
    </div>
  );
}
