import React, { useCallback, useEffect, useState } from 'react';
import { ShieldCheckIcon, ArrowPathIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

export default function PlatformAuditLogs() {
  const [logs, setLogs] = useState([]);
  const [impersonationEnabled, setImpersonationEnabled] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await api.get('/platform/audit-summary/');
      const d = r.data?.data || r.data || {};
      setLogs(d.recent_actions || []);
      setImpersonationEnabled(!!d.impersonation_enabled);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <ShieldCheckIcon className="w-7 h-7 text-primary-400" /> Platform Audit Trail
          </h1>
          <p className="text-slate-400 text-sm mt-1">
            Global immutable log of Super Admin governance, approvals, invite codes, and dead-letter actions (impersonation: {impersonationEnabled ? 'Enabled' : 'Disabled'}).
          </p>
        </div>
        <button type="button" onClick={load} className="btn-secondary text-sm flex items-center gap-1.5">
          <ArrowPathIcon className="w-4 h-4" /> Refresh
        </button>
      </div>

      {loading ? <LoadingSpinner className="h-48" /> : (
        <div className="card p-0 overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800">
                {['Time', 'Actor', 'Role', 'Action', 'Resource', 'IP'].map(h => (
                  <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {logs.map(log => (
                <tr key={log.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                  <td className="px-4 py-3 text-slate-400 text-xs whitespace-nowrap">
                    {log.created_at ? new Date(log.created_at).toLocaleString() : '—'}
                  </td>
                  <td className="px-4 py-3 text-slate-300">{log.actor_email || 'System'}</td>
                  <td className="px-4 py-3 text-slate-400 text-xs">{log.actor_role || '—'}</td>
                  <td className="px-4 py-3 text-white font-mono text-xs">{log.action}</td>
                  <td className="px-4 py-3 text-slate-400 text-xs">
                    {log.resource_type}{log.resource_id ? ` · ${log.resource_id.slice(0, 12)}` : ''}
                  </td>
                  <td className="px-4 py-3 text-slate-400 font-mono text-xs">{log.ip_address || '—'}</td>
                </tr>
              ))}
              {logs.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-slate-500">No platform audit logs recorded yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
