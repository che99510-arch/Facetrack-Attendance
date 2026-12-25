import React, { useCallback, useEffect, useState } from 'react';
import {
  ServerIcon, ClockIcon, DocumentMagnifyingGlassIcon, ArrowPathIcon,
  CheckCircleIcon, ExclamationTriangleIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceError, WorkspaceSection } from '../common/WorkspaceHeader';

export default function SystemHealthPanel() {
  const [health, setHealth] = useState(null);
  const [queue, setQueue] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [deadLetter, setDeadLetter] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [h, q, a, dl] = await Promise.allSettled([
      api.get('/admin-monitor/system-health/'),
      api.get('/admin-monitor/queue-status/'),
      api.get('/admin-monitor/recognition-analytics/'),
      api.get('/admin-monitor/dead-letter/'),
    ]);
    const hData = h.status === 'fulfilled' ? (h.value.data?.data || h.value.data) : null;
    const qData = q.status === 'fulfilled' ? (q.value.data?.data || q.value.data) : null;
    const aData = a.status === 'fulfilled' ? (a.value.data?.data || a.value.data) : null;
    const dlData = dl.status === 'fulfilled' ? (dl.value.data?.data || dl.value.data) : null;
    setHealth(hData);
    setQueue(qData);
    setAnalytics(aData);
    setDeadLetter(dlData);
    if (!hData && !qData && !aData) setError('Unable to load system health');
    setLoading(false);
  }, []);

  useEffect(() => { load(); }, [load]);

  if (loading) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <WorkspaceError message={error} />
        <button type="button" onClick={load} className="btn-secondary text-xs flex items-center gap-1.5 ml-auto">
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <HealthCard icon={ServerIcon} title="Service health" data={health?.components || health} />
        <HealthCard icon={ClockIcon} title="Queue status" data={queue?.queues || queue} />
        <HealthCard icon={DocumentMagnifyingGlassIcon} title="Recognition analytics" data={analytics} />
      </div>

      {/* Institution-scoped Dead-Letter Webhook Monitor */}
      <WorkspaceSection>
        <div className="flex items-center gap-2 mb-3">
          <ExclamationTriangleIcon className="w-5 h-5 text-amber-400" />
          <h2 className="font-semibold text-white">Dead-Letter Webhooks &amp; Sync Failures</h2>
          {deadLetter?.summary && (
            <div className="ml-auto flex items-center gap-2 text-xs">
              <span className="badge-warning">{deadLetter.summary.dead_letter ?? 0} open</span>
              <span className="badge-success">{deadLetter.summary.resolved ?? 0} resolved</span>
            </div>
          )}
        </div>
        {!deadLetter?.results?.length ? (
          <p className="text-sm text-slate-500 py-4 text-center flex items-center justify-center gap-2">
            <CheckCircleIcon className="w-4 h-4 text-green-400" /> No failed webhooks or dead-letter deliveries recorded.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-3">Source</th>
                  <th className="pb-2 pr-3">Event / Endpoint</th>
                  <th className="pb-2 pr-3">Error</th>
                  <th className="pb-2 pr-3">Attempts</th>
                  <th className="pb-2">Status</th>
                </tr>
              </thead>
              <tbody>
                {deadLetter.results.map(item => (
                  <tr key={item.id} className="border-b border-slate-800/60">
                    <td className="py-2.5 pr-3 text-xs text-slate-300">{item.source_type}</td>
                    <td className="py-2.5 pr-3 text-xs">
                      <p className="text-white">{item.event_type || '—'}</p>
                      <p className="text-slate-400 font-mono truncate max-w-xs">{item.endpoint || '—'}</p>
                    </td>
                    <td className="py-2.5 pr-3 text-xs text-red-300 max-w-sm truncate">{item.error_message}</td>
                    <td className="py-2.5 pr-3 text-xs text-slate-300">{item.attempt_count}</td>
                    <td className="py-2.5 text-xs">
                      <span className={item.status === 'resolved' ? 'badge-success' : 'badge-danger'}>
                        {item.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </WorkspaceSection>
    </div>
  );
}

function HealthCard({ icon: Icon, title, data }) {
  return (
    <WorkspaceSection>
      <div className="flex items-center gap-2 mb-3">
        <Icon className="w-5 h-5 text-primary-400" />
        <h2 className="font-semibold text-white">{title}</h2>
      </div>
      {!data ? (
        <p className="text-sm text-slate-500">No data available.</p>
      ) : (
        <dl className="space-y-2">
          {Object.entries(data).map(([k, v]) => (
            <div key={k} className="flex items-start justify-between gap-4 text-sm border-b border-slate-800/60 pb-1.5 last:border-0">
              <dt className="text-slate-400 capitalize">{k.replace(/_/g, ' ')}</dt>
              <dd className="text-white font-medium text-right break-all text-xs">
                {typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v)}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </WorkspaceSection>
  );
}
