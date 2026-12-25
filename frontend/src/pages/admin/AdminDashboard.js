import React, { useEffect, useState, useCallback } from 'react';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  VideoCameraIcon, UserGroupIcon, ExclamationTriangleIcon,
  ArrowPathIcon, CpuChipIcon, CheckCircleIcon,
} from '@heroicons/react/24/outline';
import StatCard from '../../components/common/StatCard';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import InstitutionStatusBanner from '../../components/common/InstitutionStatusBanner';
import api, { extractApiErrorSync } from '../../services/api';
import { hasPermission } from '../../utils/roleRoutes';

const OPERATIONAL_STATUSES = ['active', 'trial_active', 'trial'];

// Quick actions available to school admins on the dashboard. Each maps to a
// real backend endpoint; the button shows a spinner while in flight, is
// disabled for the duration, and reports the server's real response or error.
const QUICK_ACTIONS = [
  {
    key: 'sync-students',
    label: 'Sync Students',
    endpoint: '/integration/sync-students/',
    perm: 'can_manage_integrations',
    successMessage: (r) => {
      if (r?.synced !== undefined || r?.created !== undefined) {
        return `Students synced (${r.synced ?? r.created ?? 0} updated)`;
      }
      return r?.message || 'Student synchronization queued';
    },
  },
  {
    key: 'sync-courses',
    label: 'Sync Courses',
    endpoint: '/integration/sync-courses/',
    perm: 'can_manage_integrations',
    successMessage: (r) => {
      if (r?.synced !== undefined || r?.created !== undefined) {
        return `Courses synced (${r.synced ?? r.created ?? 0} updated)`;
      }
      return r?.message || 'Course synchronization queued';
    },
  },
  {
    key: 'train-embeddings',
    label: 'Train All Embeddings',
    endpoint: '/embeddings/train/',
    perm: 'can_manage_compliance',
    successMessage: (r) => {
      if (r?.queued !== undefined || r?.students !== undefined) {
        return `Embedding training queued for ${r.queued ?? r.students} students`;
      }
      return r?.message || 'Full embedding training job queued';
    },
  },
  {
    key: 'push-attendance',
    label: 'Push Pending Attendance',
    endpoint: '/integration/push-attendance/',
    perm: 'can_manage_integrations',
    successMessage: (r) => {
      const count = r?.queued ?? r?.pushed ?? r?.synced ?? 0;
      return r?.message || `Pushed ${count} attendance records`;
    },
  },
];

export default function AdminDashboard() {
  const { user, institutionApplication } = useSelector(s => s.auth);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busyAction, setBusyAction] = useState(null);
  const [lastResult, setLastResult] = useState(null);

  const loadStats = useCallback(() =>
    api.get('/admin-monitor/dashboard/')
      .then(r => {
        const payload = r.data?.data !== undefined ? r.data.data : r.data;
        setStats(payload);
        setError(null);
      })
      .catch(err => {
        setError(extractApiErrorSync(err, 'Unable to load system statistics'));
      }), []);

  useEffect(() => {
    loadStats().finally(() => setLoading(false));
  }, [loadStats]);

  const runQuickAction = async (action) => {
    if (busyAction) return;
    setBusyAction(action.key);
    setLastResult(null);
    try {
      const r = await api.post(action.endpoint);
      const payload = r.data?.data || r.data || {};
      const msg = action.successMessage(payload);
      setLastResult({ ok: true, text: msg });
      toast.success(msg);
      loadStats();
    } catch (err) {
      const msg = extractApiErrorSync(err, `${action.label} failed`);
      setLastResult({ ok: false, text: msg });
      toast.error(msg);
    } finally {
      setBusyAction(null);
    }
  };

  const instStatus = (institutionApplication?.status || user?.institution_status || '').toLowerCase();
  const isInstitutionRestricted = Boolean(
    user && user.role !== 'super_admin' && user.institution
    && ((institutionApplication && institutionApplication.is_operational === false)
      || (instStatus && !OPERATIONAL_STATUSES.includes(instStatus)))
  );

  const visibleActions = QUICK_ACTIONS.filter(a => !a.perm || hasPermission(user, a.perm));

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">System Dashboard</h1>
        <p className="text-slate-400 text-sm mt-1">Real-time overview of FaceTrack operations</p>
      </div>

      <InstitutionStatusBanner />

      {error && (
        <div className="card border border-red-500/40 text-red-300" role="alert">
          <div className="flex items-center justify-between gap-3">
            <span>{error}</span>
            <button
              type="button"
              onClick={() => { setLoading(true); loadStats().finally(() => setLoading(false)); }}
              className="btn-secondary text-xs shrink-0"
            >
              Retry
            </button>
          </div>
        </div>
      )}

      {/* Stats grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
        <StatCard title="Active Sessions" value={stats?.active_sessions}
          icon={VideoCameraIcon} color="green"
          subtitle="Currently running" />
        <StatCard title="Today's Sessions" value={stats?.today_sessions}
          icon={VideoCameraIcon} color="blue"
          subtitle="Scheduled today" />
        <StatCard title="Pending Verification" value={stats?.pending_approvals}
          icon={CheckCircleIcon} color="yellow"
          subtitle="Awaiting lecturer review" />
        <StatCard title="Unknown Faces" value={stats?.unreviewed_unknown_faces}
          icon={ExclamationTriangleIcon} color="red"
          subtitle="Unreviewed alerts" />
        <StatCard title="Sync Failures" value={stats?.sync_failures}
          icon={ArrowPathIcon} color="red"
          subtitle="Failed synchronizations" />
        <StatCard title="Total Students" value={stats?.total_students}
          icon={UserGroupIcon} color="blue"
          subtitle="Active students" />
        <StatCard title="Embedding Coverage" value={`${stats?.embedding_coverage ?? 0}%`}
          icon={CpuChipIcon} color="purple"
          subtitle={`${stats?.trained_students ?? 0} trained`} />
        <StatCard title="Weekly Attendance" value={stats?.weekly_approved_attendance}
          icon={CheckCircleIcon} color="green"
          subtitle="Approved this week" />
      </div>

      {/* Quick actions */}
      <div className="card">
        <h3 className="font-semibold text-white mb-1">Quick Actions</h3>
        <p className="text-xs text-slate-400 mb-4">
          {isInstitutionRestricted
            ? 'Write actions are disabled until your institution is operational.'
            : 'Actions run immediately and report their result below.'}
        </p>
        {visibleActions.length > 0 ? (
          <div className="flex flex-wrap gap-3">
            {visibleActions.map(action => {
              const isBusy = busyAction === action.key;
              return (
                <button
                  key={action.key}
                  type="button"
                  onClick={() => runQuickAction(action)}
                  disabled={!!busyAction || isInstitutionRestricted}
                  aria-busy={isBusy}
                  title={isInstitutionRestricted ? 'Institution is not operational yet' : action.label}
                  className="btn-secondary text-sm flex items-center gap-2 disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  {isBusy && (
                    <span className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  )}
                  {isBusy ? `${action.label}…` : action.label}
                </button>
              );
            })}
          </div>
        ) : (
          <p className="text-xs text-slate-500">No quick actions available for your role.</p>
        )}
        {lastResult && (
          <p
            role="status"
            className={`text-xs mt-3 ${lastResult.ok ? 'text-green-400' : 'text-red-400'}`}
          >
            {lastResult.text}
          </p>
        )}
      </div>
    </div>
  );
}
