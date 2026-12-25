import React, { useCallback, useEffect, useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { Link, useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import {
  ClockIcon, CheckCircleIcon, ArrowPathIcon, EnvelopeIcon, KeyIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import { logout, setInstitutionApplication } from '../../store/slices/authSlice';
import InstitutionStatusBanner from '../../components/common/InstitutionStatusBanner';
import MfaSetupGate from '../../components/common/MfaSetupGate';
import LoadingSpinner from '../../components/common/LoadingSpinner';

const STAGE_COPY = {
  pending_email: {
    title: 'Verify your email address',
    description:
      'We sent a single-use verification link to your work email. Click that link to move your institution to PENDING_APPROVAL — or redeem a single-use invite code below for instant activation.',
    badge: 'PENDING_EMAIL',
    badgeClass: 'bg-amber-900/40 border-amber-700 text-amber-300',
  },
  pending_approval: {
    title: 'Awaiting platform approval',
    description:
      'Your email has been verified. A platform administrator reviews new institutions before activation. You can also enter a single-use invite code below to activate immediately.',
    badge: 'PENDING_APPROVAL',
    badgeClass: 'bg-amber-900/40 border-amber-700 text-amber-300',
  },
  proof_verified: {
    title: 'Proof verified — awaiting activation',
    description:
      'Your institutional proof has been accepted. A platform administrator will activate your 30-day pilot shortly.',
    badge: 'PROOF_VERIFIED',
    badgeClass: 'bg-blue-900/40 border-blue-700 text-blue-300',
  },
  rejected: {
    title: 'Application rejected',
    description:
      'This access request was not approved. Contact support or your platform administrator if you believe this is an error.',
    badge: 'REJECTED',
    badgeClass: 'bg-red-900/40 border-red-700 text-red-300',
  },
  suspended: {
    title: 'Institution suspended',
    description:
      'Access for this institution is currently suspended. Please contact your platform administrator.',
    badge: 'SUSPENDED',
    badgeClass: 'bg-red-900/40 border-red-700 text-red-300',
  },
  expired: {
    title: 'Trial expired',
    description:
      'Your institution trial has ended. Please contact your platform administrator to renew access.',
    badge: 'EXPIRED',
    badgeClass: 'bg-amber-900/40 border-amber-700 text-amber-300',
  },
};

/**
 * /onboarding/pending (canonical) and /pending-approval (backwards-compatible alias).
 *
 * Shows live onboarding lifecycle status (PENDING_EMAIL -> PENDING_APPROVAL -> TRIAL_ACTIVE/ACTIVE),
 * supports non-enumerating verification resend, and lets a pending school_admin redeem a
 * single-use hashed invite code to activate immediately.
 */
export default function PendingApprovalPage() {
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const { user, institutionApplication, isMfaSetupRequired } = useSelector(s => s.auth);

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [resending, setResending] = useState(false);
  const [resendNotice, setResendNotice] = useState('');
  const [inviteCode, setInviteCode] = useState('');
  const [redeeming, setRedeeming] = useState(false);
  const [error, setError] = useState('');

  const loadStatus = useCallback(async (isManual = false) => {
    if (isManual) setRefreshing(true);
    setError('');
    try {
      const r = await api.get('/register/application/');
      const payload = r.data?.data || r.data;
      dispatch(setInstitutionApplication(payload));
      if (payload.is_operational) {
        dispatch(setInstitutionApplication(payload));
        toast.success(`Your institution is now ${payload.lifecycle_stage || payload.status}!`);
        navigate('/app/overview', { replace: true });
      }
    } catch (err) {
      setError(extractApiErrorSync(err, 'Could not refresh onboarding status.'));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [dispatch, navigate]);

  useEffect(() => {
    loadStatus(false);
  }, [loadStatus]);

  const handleResendVerification = async () => {
    const targetEmail = institutionApplication?.email || user?.email;
    if (!targetEmail) return;
    setResending(true);
    setResendNotice('');
    try {
      const r = await api.post('/register/resend-verification/', { email: targetEmail });
      const payload = r.data?.data || r.data;
      setResendNotice(payload.message || 'If a pending application exists for this email, a verification link has been sent.');
    } catch (err) {
      setError(extractApiErrorSync(err, 'Could not resend verification email.'));
    } finally {
      setResending(false);
    }
  };

  const handleRedeemInvite = async (e) => {
    e.preventDefault();
    if (!inviteCode.trim()) return;
    setRedeeming(true);
    setError('');
    try {
      const r = await api.post('/register/invite-codes/redeem/', { invite_code: inviteCode.trim() });
      const payload = r.data?.data || r.data;
      if (payload.application) {
        dispatch(setInstitutionApplication(payload.application));
      }
      toast.success(payload.message || 'Institution activated!');
      navigate('/app/overview', { replace: true });
    } catch (err) {
      setError(extractApiErrorSync(err, 'Could not redeem invite code.'));
    } finally {
      setRedeeming(false);
    }
  };

  const handleLogout = async () => {
    await dispatch(logout());
    navigate('/login', { replace: true });
  };

  if (loading && !institutionApplication) {
    return (
      <div className="min-h-screen bg-slate-950 flex items-center justify-center">
        <LoadingSpinner />
      </div>
    );
  }

  const rawStage = (institutionApplication?.lifecycle_stage || user?.institution_status || 'pending_approval').toLowerCase();
  const stage = STAGE_COPY[rawStage] ? rawStage : 'pending_approval';
  const copy = STAGE_COPY[stage];
  const app = institutionApplication || {
    institution_name: user?.institution_name,
    status: user?.institution_status,
    lifecycle_stage: copy.badge,
    email: user?.email,
    email_verified: stage !== 'pending_email',
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 px-4 py-10 flex flex-col items-center justify-center">
      <MfaSetupGate />
      {!isMfaSetupRequired && (
        <div className="w-full max-w-xl space-y-5">
          <div className="flex items-center justify-between">
            <Link to="/" className="text-xs text-slate-400 hover:text-white">
              ← FaceTrack Home
            </Link>
            <div className="flex items-center gap-3 text-xs">
              <button
                type="button"
                onClick={() => loadStatus(true)}
                disabled={refreshing}
                className="text-slate-300 hover:text-white inline-flex items-center gap-1 disabled:opacity-50"
              >
                <ArrowPathIcon className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
                Refresh status
              </button>
              <button
                type="button"
                onClick={handleLogout}
                className="text-slate-400 hover:text-white"
              >
                Sign out
              </button>
            </div>
          </div>

          <InstitutionStatusBanner status={app.status} institutionName={app.institution_name} />

          <div className="card space-y-5">
            <div className="flex items-start gap-3">
              <div className="w-11 h-11 rounded-xl bg-primary-600/20 border border-primary-500/40
                              flex items-center justify-center shrink-0">
                <ClockIcon className="w-6 h-6 text-primary-400" />
              </div>
              <div className="min-w-0">
                <span className={`inline-block text-xs font-semibold px-2.5 py-0.5 rounded-full border mb-1.5 ${copy.badgeClass}`}>
                  {copy.badge}
                </span>
                <h1 className="text-xl font-bold text-white">{copy.title}</h1>
                <p className="text-sm text-slate-400 mt-1">{copy.description}</p>
              </div>
            </div>

            {error && (
              <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm" role="alert">
                {error}
              </div>
            )}

            {/* Institution metadata */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs bg-slate-950 border border-slate-800 rounded-xl p-4">
              <div>
                <span className="text-slate-500 block">Institution</span>
                <span className="text-white font-medium">{app.institution_name || '—'}</span>
                {app.institution_code && (
                  <span className="ml-1.5 text-slate-400 font-mono">({app.institution_code})</span>
                )}
              </div>
              <div>
                <span className="text-slate-500 block">School Admin Email</span>
                <span className="text-white font-medium break-all">{app.email || user?.email || '—'}</span>
              </div>
              <div>
                <span className="text-slate-500 block">Email Verification</span>
                <span className={app.email_verified ? 'text-green-400 font-medium inline-flex items-center gap-1' : 'text-amber-300 font-medium'}>
                  {app.email_verified ? (
                    <><CheckCircleIcon className="w-3.5 h-3.5" /> Verified</>
                  ) : 'Pending email confirmation'}
                </span>
              </div>
              <div>
                <span className="text-slate-500 block">Current Stage</span>
                <span className="text-slate-200 font-medium">{app.lifecycle_stage || copy.badge}</span>
              </div>
            </div>

            {/* Track 1: Pending email verification action */}
            {stage === 'pending_email' && (
              <div className="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-3">
                <div className="flex items-center gap-2 text-sm font-medium text-white">
                  <EnvelopeIcon className="w-4 h-4 text-primary-400" />
                  Didn&apos;t receive the verification email?
                </div>
                <p className="text-xs text-slate-400">
                  We send a fresh single-use link with a non-enumerating response.
                </p>
                <button
                  type="button"
                  onClick={handleResendVerification}
                  disabled={resending}
                  className="btn-secondary text-xs"
                >
                  {resending ? 'Sending…' : 'Resend verification email'}
                </button>
                {resendNotice && (
                  <p className="text-xs text-green-300" role="status">{resendNotice}</p>
                )}
              </div>
            )}

            {/* Track 2: Redeem single-use hashed invite code to activate immediately */}
            {['pending_email', 'pending_approval', 'proof_verified'].includes(stage) && (
              <form onSubmit={handleRedeemInvite} className="p-4 rounded-xl bg-slate-900 border border-primary-500/30 space-y-3">
                <div className="flex items-center gap-2 text-sm font-medium text-white">
                  <KeyIcon className="w-4 h-4 text-primary-400" />
                  Have a single-use invite code?
                </div>
                <p className="text-xs text-slate-400">
                  Redeeming a valid single-use code activates your institution immediately into a 30-day pilot or active workspace.
                </p>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    className="input font-mono text-sm flex-1"
                    value={inviteCode}
                    onChange={(e) => setInviteCode(e.target.value)}
                    placeholder="Paste single-use invite code"
                    aria-label="Single-use invite code"
                  />
                  <button
                    type="submit"
                    disabled={redeeming || !inviteCode.trim()}
                    className="btn-primary text-sm whitespace-nowrap disabled:opacity-60"
                  >
                    {redeeming ? 'Activating…' : 'Activate now'}
                  </button>
                </div>
              </form>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800 text-xs text-slate-400">
              <Link to="/invite" className="text-primary-400 hover:underline">
                Open invite redemption page
              </Link>
              <Link to="/profile" className="text-slate-300 hover:text-white">
                Account &amp; security settings
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
