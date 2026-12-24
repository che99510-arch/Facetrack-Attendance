import React, { useEffect, useState } from 'react';
import { CheckCircleIcon, XCircleIcon, ArrowPathIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

function StatusBadge({ status }) {
  if (status === 'ok') return (
    <span className="flex items-center gap-1 text-green-400 text-sm">
      <CheckCircleIcon className="w-4 h-4" /> OK
    </span>
  );
  return (
    <span className="flex items-center gap-1 text-red-400 text-sm">
      <XCircleIcon className="w-4 h-4" /> {status}
    </span>
  );
}

export default function AdminSystemHealth() {
  const [health, setHealth] = useState(null);
  const [queues, setQueues] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [loading, setLoading] = useState(true);

  const fetchAll = () => {
    setLoading(true);
    Promise.all([
      api.get('/admin-monitor/system-health/'),
      api.get('/admin-monitor/queue-status/'),
      api.get('/admin-monitor/recognition-analytics/'),
    ]).then(([h, q, a]) => {
      setHealth(h.data.data);
      setQueues(q.data.data);
      setAnalytics(a.data.data);
    }).finally(() => setLoading(false));
  };

  useEffect(() => { fetchAll(); }, []);

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-white">System Health</h1>
        <button onClick={fetchAll} className="btn-secondary flex items-center gap-2 text-sm">
          <ArrowPathIcon className="w-4 h-4" /> Refresh
        </button>
      </div>

      {/* Service Status */}
      <div className="card">
        <h3 className="font-semibold text-white mb-4">Service Status</h3>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {health?.components && Object.entries(health.components).map(([name, info]) => (
            <div key={name} className="bg-slate-800 rounded-lg p-4">
              <p className="text-slate-400 text-sm capitalize mb-2">{name}</p>
              <StatusBadge status={info.status} />
              {info.active_workers !== undefined && (
                <p className="text-xs text-slate-500 mt-1">{info.active_workers} workers</p>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Queue Status */}
      <div className="card">
        <h3 className="font-semibold text-white mb-4">Queue Depths</h3>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          {queues?.queues && Object.entries(queues.queues).map(([name, info]) => (
            <div key={name} className="bg-slate-800 rounded-lg p-4 text-center">
              <p className="text-2xl font-bold text-white">{info.pending_tasks}</p>
              <p className="text-slate-400 text-xs mt-1 capitalize">{name}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Recognition Analytics */}
      {analytics && (
        <div className="card">
          <h3 className="font-semibold text-white mb-4">Recognition Analytics (7 days)</h3>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <div className="bg-slate-800 rounded-lg p-4 text-center">
              <p className="text-2xl font-bold text-white">{analytics.total_recognitions}</p>
              <p className="text-slate-400 text-xs mt-1">Total</p>
            </div>
            <div className="bg-slate-800 rounded-lg p-4 text-center">
              <p className="text-2xl font-bold text-green-400">{analytics.high_confidence}</p>
              <p className="text-slate-400 text-xs mt-1">High Confidence</p>
            </div>
            <div className="bg-slate-800 rounded-lg p-4 text-center">
              <p className="text-2xl font-bold text-yellow-400">{analytics.low_confidence}</p>
              <p className="text-slate-400 text-xs mt-1">Low Confidence</p>
            </div>
            <div className="bg-slate-800 rounded-lg p-4 text-center">
              <p className="text-2xl font-bold text-red-400">{analytics.unknown_faces}</p>
              <p className="text-slate-400 text-xs mt-1">Unknown</p>
            </div>
          </div>
          <div className="mt-4 flex gap-6 text-sm text-slate-400">
            <span>Recognition rate: <strong className="text-white">{analytics.recognition_rate}%</strong></span>
            <span>Avg processing: <strong className="text-white">{analytics.avg_processing_ms}ms</strong></span>
          </div>
        </div>
      )}
    </div>
  );
}
