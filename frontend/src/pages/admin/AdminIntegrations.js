import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { LinkIcon, ArrowPathIcon, CheckCircleIcon, XCircleIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

export default function AdminIntegrations() {
  const [connections, setConnections] = useState([]);
  const [syncing, setSyncing] = useState({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get('/integration/connections/')
      .then(r => setConnections(r.data.data?.results || []))
      .catch(() => toast.error('Failed to load connections'))
      .finally(() => setLoading(false));
  }, []);

  const checkHealth = async (id) => {
    try {
      const r = await api.get(`/integration/connections/${id}/health/`);
      setConnections(prev => prev.map(c => c.id === id
        ? { ...c, connection_status: r.data.data.connection_status } : c));
      toast.success(r.data.data.connected ? 'Connected' : 'Connection failed');
    } catch {
      toast.error('Health check failed');
    }
  };

  const triggerSync = async (id) => {
    setSyncing(prev => ({ ...prev, [id]: true }));
    try {
      await api.post(`/integration/connections/${id}/sync/`);
      toast.success('Full sync queued');
    } catch {
      toast.error('Sync failed to queue');
    } finally {
      setSyncing(prev => ({ ...prev, [id]: false }));
    }
  };

  const pushAttendance = async () => {
    try {
      const r = await api.post('/integration/push-attendance/');
      toast.success(`${r.data.data.queued} records queued for push`);
    } catch {
      toast.error('Push failed');
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">Integrations</h1>
          <p className="text-slate-400 text-sm mt-1">
            Manage connections to your School Management System.
          </p>
        </div>
        <button onClick={pushAttendance} className="btn-primary flex items-center gap-2">
          <ArrowPathIcon className="w-4 h-4" /> Push Pending Attendance
        </button>
      </div>

      {connections.length === 0 ? (
        <div className="card text-center py-12 text-slate-500">
          <LinkIcon className="w-10 h-10 mx-auto mb-3 opacity-30" />
          <p>No SMS connections configured.</p>
          <p className="text-xs mt-1">
            Contact your platform admin to set up a school system connection.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {connections.map(conn => (
            <div key={conn.id} className="card flex items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <LinkIcon className="w-8 h-8 text-primary-400 flex-shrink-0" />
                <div>
                  <p className="font-medium text-white">{conn.name}</p>
                  <p className="text-xs text-slate-400">
                    {conn.adapter_type} · {conn.base_url || 'in-process demo'}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-3">
                {conn.connection_status === 'active'
                  ? <CheckCircleIcon className="w-5 h-5 text-green-400" />
                  : conn.connection_status === 'error'
                    ? <XCircleIcon className="w-5 h-5 text-red-400" />
                    : <span className="w-5 h-5 rounded-full bg-slate-600" />}
                <button onClick={() => checkHealth(conn.id)}
                  className="btn-secondary text-xs">
                  Check
                </button>
                <button onClick={() => triggerSync(conn.id)}
                  disabled={syncing[conn.id]}
                  className="btn-primary text-xs flex items-center gap-1">
                  <ArrowPathIcon className={`w-3 h-3 ${syncing[conn.id] ? 'animate-spin' : ''}`} />
                  {syncing[conn.id] ? 'Syncing…' : 'Full Sync'}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Sync run history */}
      <SyncRunHistory />
    </div>
  );
}

function SyncRunHistory() {
  const [runs, setRuns] = useState([]);
  useEffect(() => {
    api.get('/integration/sync-runs/')
      .then(r => setRuns(r.data.data?.results || []))
      .catch(() => {});
  }, []);

  if (!runs.length) return null;

  return (
    <div className="card">
      <h3 className="font-semibold text-white mb-3">Recent Sync Runs</h3>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-slate-400 text-left border-b border-slate-800">
              <th className="pb-2 pr-4">Type</th>
              <th className="pb-2 pr-4">Status</th>
              <th className="pb-2 pr-4">Created</th>
              <th className="pb-2 pr-4">Updated</th>
              <th className="pb-2">Errors</th>
            </tr>
          </thead>
          <tbody>
            {runs.slice(0, 10).map(run => (
              <tr key={run.id} className="border-b border-slate-800/50">
                <td className="py-2 pr-4 text-white capitalize">{run.run_type?.replace('_', ' ')}</td>
                <td className="py-2 pr-4">
                  <span className={`badge-${
                    run.status === 'success' ? 'success' :
                    run.status === 'failed' ? 'danger' : 'warning'}`}>
                    {run.status}
                  </span>
                </td>
                <td className="py-2 pr-4 text-slate-400">{run.records_created}</td>
                <td className="py-2 pr-4 text-slate-400">{run.records_updated}</td>
                <td className="py-2 text-red-400">{run.records_failed || 0}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
