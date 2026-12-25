import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  ShieldCheckIcon, ServerIcon, ExclamationTriangleIcon, ArrowPathIcon,
  CheckCircleIcon, NoSymbolIcon, BuildingOfficeIcon, KeyIcon,
  ClipboardDocumentCheckIcon, XMarkIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceSection } from '../common/WorkspaceHeader';

const fmtDateTime = (v) => {
  if (!v) return '—';
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString();
};

export default function PlatformHealthAndWebhooksPanel() {
  const [health, setHealth] = useState(null);
  const [deadLetters, setDeadLetters] = useState([]);
  const [dlSummary, setDlSummary] = useState(null);
  const [auditSummary, setAuditSummary] = useState(null);
  const [statusFilter, setStatusFilter] = useState('');
  const [sourceFilter, setSourceFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [resolving, setResolving] = useState(null); // { id, note }

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const dlParams = {};
      if (statusFilter) dlParams.status = statusFilter;
      if (sourceFilter) dlParams.source_type = sourceFilter;
      const [hRes, dlRes, aRes] = await Promise.allSettled([
        api.get('/platform/health/'),
        api.get('/platform/dead-letter/', { params: dlParams }),
        api.get('/platform/audit-summary/'),
      ]);
      if (hRes.status === 'fulfilled') setHealth(hRes.value.data?.data || hRes.value.data);
      if (dlRes.status === 'fulfilled') {
        const d = dlRes.value.data?.data || dlRes.value.data || {};
        setDeadLetters(d.results || []);
        setDlSummary(d.summary || null);
      }
      if (aRes.status === 'fulfilled') setAuditSummary(aRes.value.data?.data || aRes.value.data);
    } finally {
      setLoading(false);
    }
  }, [statusFilter, sourceFilter]);

  useEffect(() => { load(); }, [load]);

  const handleRetry = async (item) => {
    setBusyId(item.id);
    try {
      const r = await api.post(`/platform/dead-letter/${item.id}/retry/`);
      const d = r.data?.data || r.data;
      toast.success(
        d.dead_letter?.status === 'resolved'
          ? 'Delivery retried and resolved'
          : `Retry recorded (attempt #${d.dead_letter?.attempt_count || ''})`
      );
      load();
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Retry failed'));
    } finally {
      setBusyId(null);
    }
  };

  const handleResolve = async () => {
    if (!resolving) return;
    if ((resolving.note || '').trim().length < 3) {
      toast.error('Please enter a resolution note (min 3 characters).');
      return;
    }
    setBusyId(resolving.id);
    try {
      await api.post(`/platform/dead-letter/${resolving.id}/resolve/`, {
        resolution_note: resolving.note.trim(),
      });
      toast.success('Dead-letter entry marked resolved');
      setResolving(null);
      load();
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not resolve entry'));
    } finally {
      setBusyId(null);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;

  const metrics = health?.metrics || {};
  const services = health?.services || {};

  return (
    <div className="space-y-6">
      {/* Explicit No Silent Impersonation Policy Banner */}
      <div
        className="rounded-xl border border-primary-500/30 bg-primary-950/30 p-4 flex items-start gap-3"
        data-testid="no-impersonation-banner"
      >
        <NoSymbolIcon className="w-5 h-5 text-primary-400 mt-0.5 shrink-0" />
        <div className="text-sm">
          <p className="font-semibold text-white flex items-center gap-2">
            Security Policy: No Silent Impersonation
            <span className="text-xs px-2 py-0.5 rounded bg-green-500/20 text-green-300">
              Impersonation Disabled
            </span>
          </p>
          <p className="text-xs text-slate-300 mt-1">
            {health?.security_policy || (
              'Platform Super Admin operates exclusively through explicit, audited institution lifecycle, approval, hashed invite-code, and health controls.'
            )}
          </p>
        </div>
      </div>

      {/* Global Health KPIs */}
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-white flex items-center gap-2">
          <ServerIcon className="w-5 h-5 text-primary-400" />
          Global Platform Health &amp; Dead-Letter Webhook Monitor
        </h2>
        <button type="button" onClick={load} className="btn-secondary text-xs flex items-center gap-1.5">
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="card text-center">
          <p className="text-2xl font-bold text-white">{metrics.institutions_total ?? 0}</p>
          <p className="text-xs text-slate-400 mt-1 flex items-center justify-center gap-1">
            <BuildingOfficeIcon className="w-3.5 h-3.5" /> Total Institutions
          </p>
        </div>
        <div className="card text-center">
          <p className="text-2xl font-bold text-amber-400">{metrics.pending_applications ?? 0}</p>
          <p className="text-xs text-slate-400 mt-1 flex items-center justify-center gap-1">
            <ClipboardDocumentCheckIcon className="w-3.5 h-3.5" /> Pending Applications
          </p>
        </div>
        <div className="card text-center">
          <p className="text-2xl font-bold text-primary-400">{metrics.active_hashed_invite_codes ?? 0}</p>
          <p className="text-xs text-slate-400 mt-1 flex items-center justify-center gap-1">
            <KeyIcon className="w-3.5 h-3.5" /> Active Hashed Invite Codes
          </p>
        </div>
        <div className="card text-center">
          <p className={`text-2xl font-bold ${(dlSummary?.dead_letter ?? metrics.open_dead_letters ?? 0) > 0 ? 'text-red-400' : 'text-green-400'}`}>
            {dlSummary?.dead_letter ?? metrics.open_dead_letters ?? 0}
          </p>
          <p className="text-xs text-slate-400 mt-1 flex items-center justify-center gap-1">
            <ExclamationTriangleIcon className="w-3.5 h-3.5" /> Open Dead-Letter Webhooks
          </p>
        </div>
      </div>

      {/* Infrastructure Services Grid (SQLite/PostgreSQL parity) */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {[
          { key: 'database', label: 'Database', value: services.database?.engine || services.database?.vendor || '—', status: services.database?.status },
          { key: 'cache', label: 'Cache', value: services.cache?.backend || '—', status: services.cache?.status },
          { key: 'celery', label: 'Worker Queue', value: `${services.celery?.active_workers ?? 0} workers`, status: services.celery?.status },
          {
            key: 'backups',
            label: 'Backups',
            value: services.backups?.recorded_at
              ? `${services.backups.scope} · ${services.backups.age_hours}h ago`
              : 'none recorded',
            status: services.backups?.status,
          },
        ].map(s => (
          <div key={s.key} className="card flex items-center justify-between">
            <div>
              <p className="text-xs text-slate-400">{s.label}</p>
              <p className="text-sm font-semibold text-white mt-0.5">{s.value}</p>
            </div>
            <span className={
              s.status === 'ok' ? 'badge-success'
                : s.status === 'local_mode' ? 'badge-info'
                  : 'badge-warning'
            }>
              {s.status || 'unknown'}
            </span>
          </div>
        ))}
      </div>

      {/* Dead-Letter Webhook Monitor */}
      <WorkspaceSection>
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="font-semibold text-white flex items-center gap-2">
              <ExclamationTriangleIcon className="w-5 h-5 text-amber-400" />
              Dead-Letter Webhooks &amp; Failed Sync Deliveries
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Credentials and authorization headers are automatically redacted before storage.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <select
              value={statusFilter}
              onChange={e => setStatusFilter(e.target.value)}
              className="input text-xs w-36"
              aria-label="Filter dead-letter status"
            >
              <option value="">All statuses</option>
              <option value="dead_letter">Dead letter</option>
              <option value="retrying">Retrying</option>
              <option value="resolved">Resolved</option>
            </select>
            <select
              value={sourceFilter}
              onChange={e => setSourceFilter(e.target.value)}
              className="input text-xs w-40"
              aria-label="Filter dead-letter source"
            >
              <option value="">All sources</option>
              <option value="webhook">Webhook</option>
              <option value="attendance_push">Attendance push</option>
              <option value="sms_sync">SMS sync</option>
            </select>
          </div>
        </div>

        {deadLetters.length === 0 ? (
          <p className="text-sm text-slate-500 py-8 text-center flex items-center justify-center gap-2">
            <CheckCircleIcon className="w-4 h-4 text-green-400" /> No dead-letter webhook entries in this view.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-3">Institution</th>
                  <th className="pb-2 pr-3">Source / Event</th>
                  <th className="pb-2 pr-3">Error</th>
                  <th className="pb-2 pr-3">Attempts</th>
                  <th className="pb-2 pr-3">Status</th>
                  <th className="pb-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {deadLetters.map(item => (
                  <tr key={item.id} className="border-b border-slate-800/60 align-top">
                    <td className="py-2.5 pr-3 text-xs">
                      <p className="text-white font-medium">{item.institution_name}</p>
                      <p className="text-slate-400 font-mono">{item.institution_code}</p>
                    </td>
                    <td className="py-2.5 pr-3 text-xs">
                      <span className="badge-info mr-1.5">{item.source_type}</span>
                      <span className="text-slate-200">{item.event_type || '—'}</span>
                      <p className="text-slate-400 font-mono truncate max-w-xs mt-0.5">{item.endpoint || '—'}</p>
                    </td>
                    <td className="py-2.5 pr-3 text-xs max-w-sm">
                      <p className="text-red-300 break-words">{item.error_message}</p>
                      <p className="text-slate-500 mt-0.5">Last failed {fmtDateTime(item.last_failed_at)}</p>
                      {item.resolution_note && (
                        <p className="text-green-400 mt-0.5">Resolved: {item.resolution_note}</p>
                      )}
                    </td>
                    <td className="py-2.5 pr-3 text-xs text-slate-300">{item.attempt_count}</td>
                    <td className="py-2.5 pr-3 text-xs">
                      <span className={
                        item.status === 'resolved' ? 'badge-success'
                          : item.status === 'retrying' ? 'badge-warning'
                            : 'badge-danger'
                      }>
                        {item.status.replace(/_/g, ' ')}
                      </span>
                    </td>
                    <td className="py-2.5 text-right whitespace-nowrap space-x-1.5">
                      {item.status !== 'resolved' && (
                        <>
                          <button
                            type="button"
                            disabled={busyId === item.id}
                            onClick={() => handleRetry(item)}
                            className="btn-secondary text-xs px-2.5 py-1"
                          >
                            {busyId === item.id ? 'Retrying…' : 'Retry'}
                          </button>
                          <button
                            type="button"
                            disabled={busyId === item.id}
                            onClick={() => setResolving({ id: item.id, note: '' })}
                            className="btn-primary text-xs px-2.5 py-1"
                          >
                            Resolve
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {resolving && (
          <div className="mt-4 p-4 rounded-lg border border-primary-500/40 bg-slate-950/60 space-y-3">
            <div className="flex items-center justify-between">
              <p className="text-sm font-medium text-white">Mark dead-letter entry resolved</p>
              <button type="button" onClick={() => setResolving(null)} className="text-slate-400 hover:text-white" aria-label="Cancel">
                <XMarkIcon className="w-4 h-4" />
              </button>
            </div>
            <label htmlFor="dl-resolution-note" className="block text-xs text-slate-400">
              Resolution note
            </label>
            <input
              id="dl-resolution-note"
              className="input text-sm"
              placeholder="Resolution note (e.g. Upstream SMS endpoint restored and replayed)…"
              value={resolving.note}
              onChange={e => setResolving({ ...resolving, note: e.target.value })}
            />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setResolving(null)} className="btn-secondary text-xs">Cancel</button>
              <button
                type="button"
                disabled={busyId === resolving.id}
                onClick={handleResolve}
                className="btn-primary text-xs"
              >
                {busyId === resolving.id ? 'Saving…' : 'Confirm Resolution'}
              </button>
            </div>
          </div>
        )}
      </WorkspaceSection>

      {/* Platform Audit Trail (Explicit, No Silent Impersonation) */}
      <WorkspaceSection>
        <div className="flex items-center gap-2 mb-3">
          <ShieldCheckIcon className="w-5 h-5 text-primary-400" />
          <h3 className="font-semibold text-white">Recent Platform Audit Activity</h3>
          <span className="ml-auto text-xs text-green-400">
            Impersonation: {auditSummary?.impersonation_enabled ? 'Enabled' : 'Disabled'}
          </span>
        </div>
        {!auditSummary?.recent_actions?.length ? (
          <p className="text-sm text-slate-500 py-4 text-center">No platform audit events recorded yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-3">Time</th>
                  <th className="pb-2 pr-3">Actor</th>
                  <th className="pb-2 pr-3">Action</th>
                  <th className="pb-2">Resource</th>
                </tr>
              </thead>
              <tbody>
                {auditSummary.recent_actions.slice(0, 20).map(log => (
                  <tr key={log.id} className="border-b border-slate-800/50">
                    <td className="py-2 pr-3 text-xs text-slate-400 whitespace-nowrap">{fmtDateTime(log.created_at)}</td>
                    <td className="py-2 pr-3 text-xs text-slate-200">{log.actor_email || 'System'}</td>
                    <td className="py-2 pr-3 font-mono text-xs text-white">{log.action}</td>
                    <td className="py-2 text-xs text-slate-400">
                      {log.resource_type}{log.resource_id ? ` · ${log.resource_id.slice(0, 12)}` : ''}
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
