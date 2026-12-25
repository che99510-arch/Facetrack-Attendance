import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useDispatch, useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  KeyIcon, CheckCircleIcon, ArrowRightIcon, ExclamationTriangleIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import { setInstitutionApplication } from '../../store/slices/authSlice';
import LoadingSpinner from '../../components/common/LoadingSpinner';

const INSTITUTION_TYPES = [
  'University', 'Polytechnic', 'College of Education', 'Secondary School',
  'Vocational / Training Institute', 'Other',
];

function extractTokenFromInput(raw) {
  const trimmed = (raw || '').trim();
  if (!trimmed) return '';
  if (trimmed.includes('/invite/')) {
    const after = trimmed.split('/invite/')[1] || '';
    return after.split(/[/?#]/)[0] || '';
  }
  if (trimmed.includes('/register/invitation/')) {
    const after = trimmed.split('/register/invitation/')[1] || '';
    return after.split(/[/?#]/)[0] || '';
  }
  return trimmed;
}

/**
 * /invite and /invite/:token — unified Invite Code & Invitation redemption.
 *
 * Handles:
 *  1. /invite (no token) — paste an invite code or full invite link (plus instant
 *     activation shortcut if signed in as a pending school_admin).
 *  2. /invite/:token (staff membership invitation) — accepts an Invitation token.
 *  3. /invite/:token (hashed single-use institution invite code) — activates
 *     either a signed-in pending school_admin's institution OR registers a new
 *     institution directly into TRIAL_ACTIVE / ACTIVE.
 */
export default function InvitePage() {
  const { token } = useParams();
  const navigate = useNavigate();
  const dispatch = useDispatch();
  const { isAuthenticated, user } = useSelector(s => s.auth);

  // Manual code entry (when visiting /invite without :token)
  const [manualCode, setManualCode] = useState('');

  // Token lookup state: 'idle' | 'loading' | 'staff-invite' | 'institution-code' | 'invalid'
  const [mode, setMode] = useState(token ? 'loading' : 'idle');
  const [staffInvite, setStaffInvite] = useState(null);
  const [codeInfo, setCodeInfo] = useState(null);
  const [lookupError, setLookupError] = useState('');

  // Staff invite acceptance form
  const [staffForm, setStaffForm] = useState({
    first_name: '', last_name: '', password: '', confirm_password: '',
  });

  // Institution invite registration form
  const [instForm, setInstForm] = useState({
    institution_name: '', institution_code: '', institution_type: 'University',
    country: '', first_name: '', last_name: '', email: '',
    password: '', confirm_password: '',
  });

  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState('');
  const [completed, setCompleted] = useState(null);

  useEffect(() => {
    if (!token) {
      setMode('idle');
      setStaffInvite(null);
      setCodeInfo(null);
      setLookupError('');
      setFormError('');
      setCompleted(null);
      return undefined;
    }

    let cancelled = false;
    setMode('loading');
    setLookupError('');
    setFormError('');
    setCompleted(null);

    (async () => {
      // 1. Try staff membership invitation first
      try {
        const r = await api.get(`/register/invitations/${encodeURIComponent(token)}/`);
        if (!cancelled) {
          setStaffInvite(r.data?.data || r.data);
          setMode('staff-invite');
          return;
        }
      } catch (_) {
        // Not a staff invitation token — fall through to institution invite code check
      }

      // 2. Try hashed single-use institution invite code
      try {
        const r2 = await api.get(`/register/invite-codes/${encodeURIComponent(token)}/`);
        if (!cancelled) {
          setCodeInfo(r2.data?.data || r2.data);
          setMode('institution-code');
        }
      } catch (err) {
        if (!cancelled) {
          setLookupError(extractApiErrorSync(
            err,
            'This invite link or code is invalid, expired, or has already been used.'
          ));
          setMode('invalid');
        }
      }
    })();

    return () => { cancelled = true; };
  }, [token]);

  const handleManualSubmit = (e) => {
    e.preventDefault();
    const cleaned = extractTokenFromInput(manualCode);
    if (!cleaned) {
      setFormError('Enter an invite code or paste your invitation link.');
      return;
    }
    setFormError('');
    navigate(`/invite/${encodeURIComponent(cleaned)}`);
  };

  const handleStaffAccept = async (e) => {
    e.preventDefault();
    if (staffInvite && !staffInvite.already_registered && staffForm.password !== staffForm.confirm_password) {
      setFormError('Passwords do not match.');
      return;
    }
    setSubmitting(true);
    setFormError('');
    try {
      const r = await api.post(`/register/invitations/${encodeURIComponent(token)}/accept/`, {
        first_name: staffForm.first_name.trim(),
        last_name: staffForm.last_name.trim(),
        password: staffForm.password,
      });
      const payload = r.data?.data || r.data;
      setCompleted({
        type: 'staff',
        email: payload.email || staffInvite?.email,
        institution_name: payload.institution_name || staffInvite?.institution_name,
        role: payload.role || staffInvite?.role,
      });
      toast.success('Invitation accepted');
    } catch (err) {
      setFormError(extractApiErrorSync(err, 'Could not accept the invitation.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleRedeemForSignedInAdmin = async () => {
    setSubmitting(true);
    setFormError('');
    try {
      const r = await api.post('/register/invite-codes/redeem/', { invite_code: token });
      const payload = r.data?.data || r.data;
      if (payload.application) {
        dispatch(setInstitutionApplication(payload.application));
      }
      toast.success(payload.message || 'Your institution is now active!');
      navigate('/app/overview', { replace: true });
    } catch (err) {
      setFormError(extractApiErrorSync(err, 'Could not redeem invite code.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegisterWithInvite = async (e) => {
    e.preventDefault();
    if (instForm.password !== instForm.confirm_password) {
      setFormError('Passwords do not match.');
      return;
    }
    setSubmitting(true);
    setFormError('');
    try {
      const r = await api.post('/register/', {
        institution_name: instForm.institution_name.trim(),
        institution_code: instForm.institution_code.trim(),
        institution_type: instForm.institution_type,
        country: instForm.country.trim(),
        first_name: instForm.first_name.trim(),
        last_name: instForm.last_name.trim(),
        email: instForm.email.trim(),
        password: instForm.password,
        invite_code: token,
      });
      const payload = r.data?.data || r.data;
      setCompleted({
        type: 'institution',
        email: payload.email || instForm.email.trim(),
        institution_name: payload.institution_name || instForm.institution_name.trim(),
        status: payload.lifecycle_stage || payload.status,
      });
      toast.success('Institution activated!');
    } catch (err) {
      setFormError(extractApiErrorSync(err, 'Could not activate institution with this invite code.'));
    } finally {
      setSubmitting(false);
    }
  };

  if (mode === 'loading') {
    return <LoadingSpinner className="h-48" />;
  }

  if (completed) {
    return (
      <div className="card text-center space-y-4">
        <div className="w-16 h-16 bg-green-900/40 border border-green-500 rounded-full
                        flex items-center justify-center mx-auto">
          <CheckCircleIcon className="w-8 h-8 text-green-400" />
        </div>
        {completed.type === 'institution' ? (
          <>
            <span className="inline-block text-xs font-semibold px-2.5 py-0.5 rounded-full
                             bg-green-900/40 border border-green-700 text-green-300">
              {completed.status}
            </span>
            <h2 className="text-xl font-bold text-white">Institution activated</h2>
            <p className="text-slate-400 text-sm">
              <strong className="text-white">{completed.institution_name}</strong> is ready.
              Sign in now to complete mandatory TOTP two-factor authentication.
            </p>
          </>
        ) : (
          <>
            <h2 className="text-xl font-bold text-white">Invitation accepted</h2>
            <p className="text-slate-400 text-sm">
              Your account is linked to <strong className="text-white">{completed.institution_name}</strong>.
              Sign in to continue.
            </p>
          </>
        )}
        <button
          type="button"
          onClick={() => navigate(`/login?email=${encodeURIComponent(completed.email || '')}`)}
          className="btn-primary w-full"
        >
          Sign in <ArrowRightIcon className="w-4 h-4 inline ml-1" />
        </button>
      </div>
    );
  }

  if (mode === 'invalid') {
    return (
      <div className="card text-center space-y-4">
        <div className="w-14 h-14 bg-red-900/40 border border-red-500/60 rounded-full
                        flex items-center justify-center mx-auto">
          <ExclamationTriangleIcon className="w-7 h-7 text-red-400" />
        </div>
        <h2 className="text-xl font-bold text-white">Invite unavailable</h2>
        <p className="text-slate-400 text-sm">{lookupError}</p>
        <div className="flex flex-col gap-2 pt-1">
          <Link to="/invite" className="btn-secondary w-full text-sm">
            Try another invite code
          </Link>
          <Link to="/request-access" className="btn-primary w-full text-sm">
            Request institutional access
          </Link>
          <Link to="/login" className="text-xs text-slate-400 hover:text-white mt-1">
            Back to sign in
          </Link>
        </div>
      </div>
    );
  }

  // ── Case 1: Manual invite code entry (/invite) ──────────────────────────
  if (mode === 'idle') {
    return (
      <div className="card space-y-5">
        <div>
          <div className="w-10 h-10 rounded-xl bg-primary-600/20 border border-primary-500/40
                          flex items-center justify-center mb-3">
            <KeyIcon className="w-5 h-5 text-primary-400" />
          </div>
          <h1 className="text-xl font-bold text-white">Redeem an invite code</h1>
          <p className="text-sm text-slate-400 mt-1">
            Enter a single-use institution invite code or paste a staff invitation link.
          </p>
        </div>

        {isAuthenticated && user?.role === 'school_admin' && !user?.institution_status?.includes('active') && (
          <div className="p-3 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-300
                          flex items-center justify-between gap-2">
            <span>
              Signed in as <strong className="text-white">{user.institution_name || user.email}</strong>
              {' '}({user.institution_status || 'pending'}).
            </span>
            <Link to="/onboarding/pending" className="text-primary-400 hover:underline shrink-0">
              Onboarding status →
            </Link>
          </div>
        )}

        {formError && (
          <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm" role="alert">
            {formError}
          </div>
        )}

        <form onSubmit={handleManualSubmit} className="space-y-4">
          <div>
            <label className="label" htmlFor="invite-code-input">Invite code or link</label>
            <input
              id="invite-code-input"
              className="input font-mono text-sm"
              required
              value={manualCode}
              onChange={(e) => setManualCode(e.target.value)}
              placeholder="Paste invite code or https://.../invite/..."
            />
          </div>
          <button type="submit" className="btn-primary w-full">
            Continue
          </button>
        </form>

        <div className="pt-3 border-t border-slate-800 text-center text-xs text-slate-400 space-y-1.5">
          <p>
            Don&apos;t have an invite code?{' '}
            <Link to="/request-access" className="text-primary-400 hover:underline">
              Request access
            </Link>
          </p>
          <p>
            Already registered?{' '}
            <Link to="/login" className="text-primary-400 hover:underline">
              Sign in
            </Link>
          </p>
        </div>
      </div>
    );
  }

  // ── Case 2: Staff membership invitation (/invite/:token) ─────────────────
  if (mode === 'staff-invite' && staffInvite) {
    return (
      <div className="space-y-5 w-full max-w-md">
        <div>
          <h1 className="text-2xl font-bold text-white">Accept your invitation</h1>
          <p className="text-slate-400 text-sm mt-1">
            You have been invited to join <strong className="text-white">{staffInvite.institution_name}</strong>{' '}
            as <strong className="text-white">{(staffInvite.role || '').replace(/_/g, ' ')}</strong>.
          </p>
        </div>

        {formError && (
          <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm" role="alert">
            {formError}
          </div>
        )}

        <form onSubmit={handleStaffAccept} className="card space-y-4">
          <div>
            <label className="label" htmlFor="staff-inv-email">Email</label>
            <input id="staff-inv-email" className="input opacity-70" value={staffInvite.email} readOnly />
          </div>
          {!staffInvite.already_registered && (
            <>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="label" htmlFor="staff-inv-first">First Name</label>
                  <input id="staff-inv-first" className="input" value={staffForm.first_name}
                    onChange={(e) => setStaffForm(f => ({ ...f, first_name: e.target.value }))} />
                </div>
                <div>
                  <label className="label" htmlFor="staff-inv-last">Last Name</label>
                  <input id="staff-inv-last" className="input" value={staffForm.last_name}
                    onChange={(e) => setStaffForm(f => ({ ...f, last_name: e.target.value }))} />
                </div>
              </div>
              <div>
                <label className="label" htmlFor="staff-inv-pw">Password</label>
                <input id="staff-inv-pw" className="input" type="password" minLength={8} required
                  value={staffForm.password}
                  onChange={(e) => setStaffForm(f => ({ ...f, password: e.target.value }))} />
              </div>
              <div>
                <label className="label" htmlFor="staff-inv-pw2">Confirm Password</label>
                <input id="staff-inv-pw2" className="input" type="password" required
                  value={staffForm.confirm_password}
                  onChange={(e) => setStaffForm(f => ({ ...f, confirm_password: e.target.value }))} />
              </div>
            </>
          )}
          {staffInvite.already_registered && (
            <p className="text-xs text-slate-400">
              An account already exists for this email — accepting will link it to {staffInvite.institution_name}.
            </p>
          )}
          <button type="submit" disabled={submitting} className="btn-primary w-full">
            {submitting ? 'Accepting…' : 'Accept Invitation'}
          </button>
        </form>
      </div>
    );
  }

  // ── Case 3: Valid hashed single-use institution invite code ──────────────
  const targetLabel = codeInfo?.activation_target === 'active' ? 'ACTIVE' : 'TRIAL_ACTIVE (30-day pilot)';
  const canRedeemSignedIn = (
    isAuthenticated
    && user?.role === 'school_admin'
    && user?.institution
    && !['active', 'trial', 'trial_active'].includes((user?.institution_status || '').toLowerCase())
    && !['suspended', 'archived'].includes((user?.institution_status || '').toLowerCase())
  );

  if (canRedeemSignedIn) {
    return (
      <div className="card space-y-5">
        <div>
          <span className="inline-block text-xs font-semibold px-2.5 py-0.5 rounded-full
                           bg-green-900/40 border border-green-700 text-green-300 mb-2">
            Valid single-use code → {targetLabel}
          </span>
          <h1 className="text-xl font-bold text-white">Activate your institution</h1>
          <p className="text-sm text-slate-400 mt-1">
            Signed in as <strong className="text-white">{user.email}</strong>. Redeeming this
            code will immediately activate <strong className="text-white">{user.institution_name || 'your institution'}</strong>{' '}
            to <strong className="text-green-300">{targetLabel}</strong>.
          </p>
        </div>

        {formError && (
          <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm" role="alert">
            {formError}
          </div>
        )}

        <button
          type="button"
          onClick={handleRedeemForSignedInAdmin}
          disabled={submitting}
          className="btn-primary w-full"
        >
          {submitting ? 'Activating…' : `Activate ${user.institution_name || 'Institution'} Now`}
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-5 w-full max-w-md">
      <div>
        <span className="inline-block text-xs font-semibold px-2.5 py-0.5 rounded-full
                         bg-green-900/40 border border-green-700 text-green-300 mb-2">
          Verified single-use invite → {targetLabel}
        </span>
        <h1 className="text-2xl font-bold text-white">Activate your institution</h1>
        <p className="text-slate-400 text-sm mt-1">
          {codeInfo?.institution_hint
            ? `Issued for ${codeInfo.institution_hint}. `
            : ''}
          Complete your details below to activate immediately without manual approval.
        </p>
      </div>

      {formError && (
        <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm" role="alert">
          {formError}
        </div>
      )}

      <form onSubmit={handleRegisterWithInvite} className="space-y-4">
        <div className="card space-y-4">
          <div>
            <label className="label" htmlFor="inv-inst-name">Institution Name</label>
            <input id="inv-inst-name" className="input" required value={instForm.institution_name}
              onChange={(e) => setInstForm(f => ({ ...f, institution_name: e.target.value }))}
              placeholder={codeInfo?.institution_hint || 'University of Example'} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label" htmlFor="inv-inst-code">Institution Code</label>
              <input id="inv-inst-code" className="input" required maxLength={16}
                value={instForm.institution_code}
                onChange={(e) => setInstForm(f => ({ ...f, institution_code: e.target.value }))}
                placeholder="UOEX" />
            </div>
            <div>
              <label className="label" htmlFor="inv-inst-type">Type</label>
              <select id="inv-inst-type" className="input" value={instForm.institution_type}
                onChange={(e) => setInstForm(f => ({ ...f, institution_type: e.target.value }))}>
                {INSTITUTION_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </div>
          </div>
          <div>
            <label className="label" htmlFor="inv-country">Country</label>
            <input id="inv-country" className="input" value={instForm.country}
              onChange={(e) => setInstForm(f => ({ ...f, country: e.target.value }))}
              placeholder="Cameroon" />
          </div>
        </div>

        <div className="card space-y-4">
          <h2 className="text-sm font-semibold text-slate-300 uppercase tracking-wider">
            School Admin Account
          </h2>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label" htmlFor="inv-first">First Name</label>
              <input id="inv-first" className="input" value={instForm.first_name}
                onChange={(e) => setInstForm(f => ({ ...f, first_name: e.target.value }))} />
            </div>
            <div>
              <label className="label" htmlFor="inv-last">Last Name</label>
              <input id="inv-last" className="input" value={instForm.last_name}
                onChange={(e) => setInstForm(f => ({ ...f, last_name: e.target.value }))} />
            </div>
          </div>
          <div>
            <label className="label" htmlFor="inv-email">Work Email</label>
            <input id="inv-email" className="input" type="email" required value={instForm.email}
              onChange={(e) => setInstForm(f => ({ ...f, email: e.target.value }))}
              placeholder="admin@university.edu" />
          </div>
          <div>
            <label className="label" htmlFor="inv-pw">Password</label>
            <input id="inv-pw" className="input" type="password" minLength={8} required
              value={instForm.password}
              onChange={(e) => setInstForm(f => ({ ...f, password: e.target.value }))} />
          </div>
          <div>
            <label className="label" htmlFor="inv-pw2">Confirm Password</label>
            <input id="inv-pw2" className="input" type="password" required
              value={instForm.confirm_password}
              onChange={(e) => setInstForm(f => ({ ...f, confirm_password: e.target.value }))} />
          </div>
        </div>

        <button type="submit" disabled={submitting} className="btn-primary w-full">
          {submitting ? 'Activating…' : `Activate Institution (${targetLabel})`}
        </button>
      </form>
    </div>
  );
}
