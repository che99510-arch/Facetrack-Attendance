import React, { useEffect, useState } from 'react';
import { useParams, useSearchParams, Link, useNavigate } from 'react-router-dom';
import { CheckCircleIcon } from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

/**
 * /register/verify/:token — two-track email verification.
 *
 * - Track 1 (default): verifies email -> PENDING_APPROVAL (with optional domain/referral proof)
 * - Track 2 (optional single-use hashed invite code): activates institution directly into
 *   TRIAL_ACTIVE / ACTIVE
 */
export default function VerifyEmailPage() {
  const { token } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [state, setState] = useState('loading'); // loading | success | error
  const [detail, setDetail] = useState({});
  const [proofMethod, setProofMethod] = useState('email_domain');
  const [referralCode, setReferralCode] = useState('');
  const [proofState, setProofState] = useState('idle'); // idle | submitting | done | error
  const [proofError, setProofError] = useState('');
  const [inviteCode, setInviteCode] = useState(searchParams.get('invite_code') || '');
  const [redeemBusy, setRedeemBusy] = useState(false);

  useEffect(() => {
    let active = true;
    const initialCode = searchParams.get('invite_code') || '';
    setState('loading');
    const req = initialCode
      ? api.post(`/register/verify/${token}/`, { invite_code: initialCode })
      : api.get(`/register/verify/${token}/`);
    req
      .then((r) => {
        if (!active) return;
        const payload = r.data?.data || r.data || {};
        setDetail(payload);
        setState('success');
      })
      .catch((err) => {
        if (!active) return;
        setState('error');
        setDetail({
          message: extractApiErrorSync(err, 'Verification failed. The link may be invalid or expired.'),
        });
      });
    return () => { active = false; };
  }, [token, searchParams]);

  const submitProof = async (e) => {
    e.preventDefault();
    setProofState('submitting');
    setProofError('');
    try {
      await api.post('/register/proof/', {
        institution_id: detail.institution_id,
        method: proofMethod,
        code: proofMethod === 'referral_code' ? referralCode : undefined,
      });
      setProofState('done');
    } catch (err) {
      setProofState('error');
      setProofError(extractApiErrorSync(err, 'Proof verification failed'));
    }
  };

  const handleActivateWithInvite = async (e) => {
    e.preventDefault();
    if (!inviteCode.trim()) return;
    setRedeemBusy(true);
    setProofError('');
    try {
      const r = await api.post(`/register/verify/${token}/`, { invite_code: inviteCode.trim() });
      setDetail(r.data?.data || r.data || {});
      setProofState('idle');
    } catch (err) {
      setProofError(extractApiErrorSync(err, 'Invalid, expired, or already used invite code.'));
    } finally {
      setRedeemBusy(false);
    }
  };

  if (state === 'loading') {
    return <LoadingSpinner className="h-48" />;
  }

  if (state === 'error') {
    return (
      <div className="text-center space-y-4">
        <div className="w-16 h-16 bg-red-900/40 border border-red-500 rounded-full
                        flex items-center justify-center mx-auto">
          <svg className="w-8 h-8 text-red-400" fill="none" viewBox="0 0 24 24"
               stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                  d="M6 18L18 6M6 6l12 12" />
          </svg>
        </div>
        <h2 className="text-xl font-bold text-white">Verification Failed</h2>
        <p className="text-slate-400 text-sm">{detail.message}</p>
        <div className="flex items-center justify-center gap-3 text-sm">
          <Link to="/request-access" className="text-primary-400 hover:underline">
            Request access again
          </Link>
          <span className="text-slate-600">·</span>
          <Link to="/login" className="text-primary-400 hover:underline">
            Back to login
          </Link>
        </div>
      </div>
    );
  }

  // Track 2: Activated immediately via single-use invite code!
  if (detail.track === 'invite' && detail.is_operational) {
    return (
      <div className="text-center space-y-4">
        <div className="w-16 h-16 bg-green-900/40 border border-green-500 rounded-full
                        flex items-center justify-center mx-auto">
          <CheckCircleIcon className="w-8 h-8 text-green-400" />
        </div>
        <div>
          <span className="inline-block text-xs font-semibold px-2.5 py-0.5 rounded-full
                           bg-green-900/40 border border-green-700 text-green-300 mb-2">
            {detail.lifecycle_stage || detail.status}
          </span>
          <h2 className="text-xl font-bold text-white">Email verified &amp; institution activated</h2>
          <p className="text-slate-400 text-sm max-w-sm mx-auto mt-2">
            <strong className="text-white">{detail.institution_name}</strong> is active.
            Sign in to set up mandatory TOTP two-factor authentication and open your dashboard.
          </p>
        </div>
        <button type="button" onClick={() => navigate('/login')}
          className="btn-primary w-full">
          Sign in &amp; complete MFA setup
        </button>
      </div>
    );
  }

  if (proofState === 'done') {
    return (
      <div className="text-center space-y-4">
        <div className="w-16 h-16 bg-green-900/40 border border-green-500 rounded-full
                        flex items-center justify-center mx-auto">
          <CheckCircleIcon className="w-8 h-8 text-green-400" />
        </div>
        <h2 className="text-xl font-bold text-white">Institution proof submitted</h2>
        <p className="text-slate-400 text-sm max-w-sm mx-auto">
          Your institution is now verified and awaiting approval by a platform administrator.
        </p>
        <div className="flex flex-col gap-2.5 pt-2">
          <button type="button" onClick={() => navigate('/onboarding/pending')}
            className="btn-primary w-full">
            View onboarding status
          </button>
          <button type="button" onClick={() => navigate('/login')}
            className="btn-secondary w-full text-sm">
            Go to Login
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5 w-full max-w-md">
      <div className="text-center space-y-2">
        <div className="w-16 h-16 bg-green-900/40 border border-green-500 rounded-full
                        flex items-center justify-center mx-auto">
          <CheckCircleIcon className="w-8 h-8 text-green-400" />
        </div>
        <span className="inline-block text-xs font-semibold px-2.5 py-0.5 rounded-full
                         bg-amber-900/40 border border-amber-700 text-amber-300">
          Status: PENDING_APPROVAL
        </span>
        <h2 className="text-xl font-bold text-white">Email verified</h2>
        <p className="text-slate-400 text-sm">
          Your application is now <strong className="text-slate-200">PENDING_APPROVAL</strong>.
          Confirm your institutional domain below, or enter a single-use invite code to activate immediately.
        </p>
      </div>

      {proofError && (
        <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm" role="alert">
          {proofError}
        </div>
      )}

      {/* Optional instant activation via single-use hashed invite code */}
      <form onSubmit={handleActivateWithInvite} className="card space-y-3 border-primary-500/30">
        <h3 className="text-sm font-semibold text-white">Have a single-use invite code?</h3>
        <p className="text-xs text-slate-400">
          Activate immediately into a 30-day trial or active workspace without waiting for manual review.
        </p>
        <div className="flex gap-2">
          <input
            className="input font-mono text-sm flex-1"
            value={inviteCode}
            onChange={(e) => setInviteCode(e.target.value)}
            placeholder="Paste single-use invite code"
            aria-label="Single-use invite code"
          />
          <button
            type="submit"
            disabled={redeemBusy || !inviteCode.trim()}
            className="btn-primary text-sm whitespace-nowrap disabled:opacity-60"
          >
            {redeemBusy ? 'Activating…' : 'Activate'}
          </button>
        </div>
      </form>

      <form onSubmit={submitProof} className="card space-y-4">
        <h3 className="text-sm font-semibold text-slate-300 uppercase tracking-wider">
          Confirm your institution (optional)
        </h3>

        <label className="flex items-start gap-3 cursor-pointer">
          <input type="radio" name="proof" value="email_domain"
                 checked={proofMethod === 'email_domain'}
                 onChange={() => setProofMethod('email_domain')} className="mt-1" />
          <span>
            <span className="block text-sm text-white">Institutional email domain</span>
            <span className="block text-xs text-slate-500">
              We use the domain of the email you just verified (free mail domains require review or a code).
            </span>
          </span>
        </label>

        <label className="flex items-start gap-3 cursor-pointer">
          <input type="radio" name="proof" value="referral_code"
                 checked={proofMethod === 'referral_code'}
                 onChange={() => setProofMethod('referral_code')} className="mt-1" />
          <span>
            <span className="block text-sm text-white">Referral code</span>
            <span className="block text-xs text-slate-500">
              Use a code provided by your FaceTrack representative as institutional proof.
            </span>
          </span>
        </label>

        {proofMethod === 'referral_code' && (
          <div>
            <label className="label" htmlFor="proof-ref-code">Referral code</label>
            <input id="proof-ref-code" className="input" value={referralCode}
                   onChange={(e) => setReferralCode(e.target.value)}
                   placeholder="Paste your referral code" required />
          </div>
        )}

        <button type="submit" disabled={proofState === 'submitting'}
          className="btn-secondary w-full">
          {proofState === 'submitting' ? 'Verifying…' : 'Submit institutional proof'}
        </button>
      </form>

      <p className="text-center text-xs text-slate-500">
        Track your review status anytime at{' '}
        <Link to="/onboarding/pending" className="text-primary-400 hover:underline">
          /onboarding/pending
        </Link>{' '}
        or <Link to="/login" className="text-primary-400 hover:underline">sign in</Link>.
      </p>
    </div>
  );
}
