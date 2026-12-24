import React, { useEffect, useState } from 'react';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

export default function AdminAuditLogs() {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get('/admin-monitor/audit-logs/').then(r => setLogs(r.data.data?.results || [])).finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-white">Audit Logs</h1>
      {loading ? <LoadingSpinner className="h-48" /> : (
        <div className="card p-0 overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800">
                {['User', 'Action', 'Resource', 'IP Address', 'Timestamp'].map(h => (
                  <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {logs.map(log => (
                <tr key={log.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                  <td className="px-4 py-3 text-slate-300">{log.user_email || 'System'}</td>
                  <td className="px-4 py-3 text-white font-mono text-xs">{log.action}</td>
                  <td className="px-4 py-3 text-slate-400">{log.resource_type}</td>
                  <td className="px-4 py-3 text-slate-400 font-mono text-xs">{log.ip_address || '—'}</td>
                  <td className="px-4 py-3 text-slate-400 text-xs">
                    {new Date(log.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
