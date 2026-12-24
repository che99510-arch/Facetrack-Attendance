import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  VideoCameraIcon, UserGroupIcon, ExclamationTriangleIcon,
  ArrowPathIcon, CpuChipIcon, CheckCircleIcon
} from '@heroicons/react/24/outline';
import StatCard from '../../components/common/StatCard';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import api from '../../services/api';

// Quick actions available to school admins on the dashboard. Each maps to a
// real backend endpoint; the button shows a spinner while in flight, is
// disabled for the duration, and reports success or the server's error
// message. Previously the four buttons fired un-awaited requests whose
// failures (403/400/500) were completely invisible to the user.
const QUICK_ACTIONS = [
  {
    key: 'sync-students',
    label: 'Sync Students',
    endpoint: '/integration/sync-students/',
    successMessage: r => `Students synced (${r?.synced ?? r?.created ?? 0} updated)`,
  },
  {
    key: 'sync-courses',
    label: 'Sync Courses',
    endpoint: '/integration/sync-courses/',
    successMessage: r => `Courses synced (${r?.synced ?? r?.created ?? 0} updated)`,
  },
  {
    key: 'train-embeddings',
    label: 'Train All Embeddings',
    endpoint: '/embeddings/train/',
    successMessage: r => `Embedding training queued for ${r?.queued ?? r?.students ?? 'all'} students`,
  },
  {
    key: 'push-attendance',
    label: 'Push Pending Attendance',
    endpoint: '/integration/push-attendance/',
    successMessage: r => `Pushed ${r?.pushed ?? r?.synced ?? 0} attendance records`,
  },
];

function actionError(err, fallback) {
  return (
    err?.response?.data?.error?.message ||
    err?.response?.data?.detail ||
    fallback
  );
}

export default function AdminDashboard() {
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busyAction, setBusyAction] = useState(null);

  const loadStats = () =>
    api.get('/admin-monitor/dashboard/')
      .then(r => { setStats(r.data.data); setError(null); })
      .catch(err => {
        setError(actionError(err, 'Unable to load system statistics'));
      });

  useEffect(() => {
    loadStats().finally(() => setLoading(false));
  }, []);

  const runQuickAction = async (action) => {
    if (busyAction) return;
    setBusyAction(action.key);
    try {
      const r = await api.post(action.endpoint);
      const payload = r.data?.data || {};
      toast.success(action.successMessage(payload));
      // Refresh counters so the dashboard reflects the action immediately.
      loadStats();
    } catch (err) {
      toast.error(actionError(err, `${action.label} failed`));
    } finally {
      setBusyAction(null);
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">System Dashboard</h1>
        <p className="text-slate-400 text-sm mt-1">Real-time overview of FaceTrack operations</p>
      </div>

      {error && (
        <div className="card border border-red-500/40 text-red-300" role="alert">
          {error}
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
          Actions run immediately and report their result below.
        </p>
        <div className="flex flex-wrap gap-3">
          {QUICK_ACTIONS.map(action => {
            const isBusy = busyAction === action.key;
            return (
              <button
                key={action.key}
                type="button"
                onClick={() => runQuickAction(action)}
                disabled={!!busyAction}
                aria-busy={isBusy}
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
      </div>
    </div>
  );
}
