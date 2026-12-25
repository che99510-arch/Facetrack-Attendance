import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useDispatch, useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  ClockIcon, NoSymbolIcon, ExclamationTriangleIcon, ArrowPathIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import { setInstitutionApplication } from '../../store/slices/authSlice';

const OPERATIONAL_STATUSES = ['active', 'trial_active', 'trial'];
const PENDING_STATUSES = ['pending_email', 'pending_approval', 'pending_verification', 'intake', 'proof_verified', 'approved'];

const STATUS_LABELS = {
  intake: 'Application Intake',
  pending_email: 'Pending Email Verification',
  pending_verification: 'Pending Email Verification',
  pending_approval: 'Pending Approval',
  proof_verified: 'Proof Verified — Awaiting Approval',
  approved: 'Approved — Awaiting Trial Activation',
  rejected: 'Application Rejected',
  suspended: 'Institution Suspended',
  expired: 'Trial Expired',
  archived: 'Archived',
};

/**
 * Persistent banner displayed inside the authenticated shell whenever the
 * signed-in user's institution is in PENDING_APPROVAL, SUSPENDED, REJECTED,
 * or EXPIRED state. Never triggers a redirect loop — users keep full access
 * to navigation, account settings, and sign-out while seeing clear status
 * and a one-click refresh action.
 */
export default function InstitutionStatusBanner() {
  const dispatch = useDispatch();
  const { user, institutionApplication } = useSelector(s => s.auth);
  const [refreshing, setRefreshing] = useState(false);

  if (!user || user.role === 'super_admin' || !user.institution) {
    return null;
  }

  const status = (institutionApplication?.status || user.institution_status || '').toLowerCase();
  const isOperational = institutionApplication
    ? institutionApplication.is_operational
    : OPERATIONAL_STATUSES.includes(status);

  if (!status || isOperational || OPERATIONAL_STATUSES.includes(status)) {
    return null;
  }

  const isSuspended = status === 'suspended';
  const isPending = PENDING_STATUSES.includes(status);
  const isRejected = status === 'rejected';
  const isExpired = status === 'expired' || status === 'archived';
  const institutionName = institutionApplication?.institution_name || user.institution_name || 'Your institution';

  const handleRefresh = async () => {
    if (refreshing) return;
    setRefreshing(true);
    try {
      const r = await api.get('/register/application/');
      const payload = r.data?.data || r.data;
      dispatch(setInstitutionApplication(payload));
      if (payload?.is_operational) {
        toast.success('Your institution is now active!');
      } else {
        const label = STATUS_LABELS[payload?.status] || payload?.status || 'pending';
        toast(`Current status: ${label}`);
      }
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not refresh institution status'));
    } finally {
      setRefreshing(false);
    }
  };

  if (isSuspended) {
    return (
      <div
        role="alert"
        data-testid="institution-status-banner"
        data-status="suspended"
        className="mb-6 rounded-xl border border-red-500/50 bg-red-950/40 px-4 py-3.5
                   flex flex-col sm:flex-row sm:items-center gap-3"
      >
        <div className="flex items-start gap-3 flex-1 min-w-0">
          <NoSymbolIcon className="w-5 h-5 text-red-400 mt-0.5 shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-semibold text-red-200">
              {institutionName} is currently suspended
            </p>
            <p className="text-xs text-red-300/90 mt-0.5">
              Access to operational actions is paused while this institution is suspended.
              Contact FaceTrack support at{' '}
              <a href="mailto:support@facetrack.app" className="underline hover:text-white">
                support@facetrack.app
              </a>{' '}
              for assistance.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing}
            className="btn-secondary text-xs flex items-center gap-1.5 disabled:opacity-60"
          >
            <ArrowPathIcon className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            {refreshing ? 'Checking…' : 'Check status'}
          </button>
          <Link
            to="/onboarding/pending"
            className="text-xs font-medium text-red-200 hover:text-white px-2.5 py-1.5
                       rounded-lg border border-red-500/40 hover:bg-red-900/40 transition-colors"
          >
            View details
          </Link>
        </div>
      </div>
    );
  }

  if (isPending) {
    return (
      <div
        role="status"
        data-testid="institution-status-banner"
        data-status="pending_approval"
        className="mb-6 rounded-xl border border-amber-500/50 bg-amber-950/30 px-4 py-3.5
                   flex flex-col sm:flex-row sm:items-center gap-3"
      >
        <div className="flex items-start gap-3 flex-1 min-w-0">
          <ClockIcon className="w-5 h-5 text-amber-400 mt-0.5 shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-semibold text-amber-200">
              {institutionName} — {STATUS_LABELS[status] || 'Pending Approval'}
            </p>
            <p className="text-xs text-amber-300/90 mt-0.5">
              Your institution is awaiting platform approval before operational actions are enabled.
              You can review your application progress below.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing}
            className="btn-secondary text-xs flex items-center gap-1.5 disabled:opacity-60"
          >
            <ArrowPathIcon className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            {refreshing ? 'Checking…' : 'Refresh status'}
          </button>
          <Link
            to="/invite"
            className="text-xs font-medium text-amber-200 hover:text-white px-2.5 py-1.5
                       rounded-lg border border-amber-500/40 hover:bg-amber-900/40 transition-colors"
          >
            Invite code
          </Link>
          <Link
            to="/onboarding/pending"
            className="text-xs font-medium text-amber-200 hover:text-white px-2.5 py-1.5
                       rounded-lg border border-amber-500/40 hover:bg-amber-900/40 transition-colors"
          >
            View details
          </Link>
        </div>
      </div>
    );
  }

  if (isRejected || isExpired) {
    return (
      <div
        role="alert"
        data-testid="institution-status-banner"
        data-status={status}
        className="mb-6 rounded-xl border border-red-500/40 bg-red-950/30 px-4 py-3.5
                   flex flex-col sm:flex-row sm:items-center gap-3"
      >
        <div className="flex items-start gap-3 flex-1 min-w-0">
          <ExclamationTriangleIcon className="w-5 h-5 text-red-400 mt-0.5 shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-semibold text-red-200">
              {institutionName} — {STATUS_LABELS[status] || status}
            </p>
            <p className="text-xs text-red-300/90 mt-0.5">
              {isRejected
                ? (institutionApplication?.rejection_reason || 'Contact the platform administrator for details.')
                : 'Operational access is currently restricted. Contact FaceTrack support to restore access.'}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing}
            className="btn-secondary text-xs flex items-center gap-1.5 disabled:opacity-60"
          >
            <ArrowPathIcon className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            {refreshing ? 'Checking…' : 'Check status'}
          </button>
          <Link
            to="/onboarding/pending"
            className="text-xs font-medium text-red-200 hover:text-white px-2.5 py-1.5
                       rounded-lg border border-red-500/40 hover:bg-red-900/40 transition-colors"
          >
            View details
          </Link>
        </div>
      </div>
    );
  }

  return null;
}
