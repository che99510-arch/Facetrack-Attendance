import React, { useEffect, useState } from 'react';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import StatCard from '../../components/common/StatCard';
import { ArrowPathIcon, CheckCircleIcon, XCircleIcon } from '@heroicons/react/24/outline';
import toast from 'react-hot-toast';

export default function AdminSyncLogs() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const fetchData = () => {
    setLoading(true);
    api.get('/integration/sync-status/').then(r => setData(r.data.data)).finally(() => setLoading(false));
  };

  useEffect(() => { fetchData(); }, []);

  const handlePushAll = async () => {
    try {
      const r = await api.post('/integration/push-attendance/');
      toast.success(`${r.data.data.queued} records queued for sync`);
    } catch { toast.error('Failed to queue sync'); }
  };

  if (loading) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-white">Synchronization Logs</h1>
        <div className="flex gap-2">
          <button onClick={fetchData} className="btn-secondary text-sm flex items-center gap-2">
            <ArrowPathIcon className="w-4 h-4" /> Refresh
          </button>
          <button onClick={handlePushAll} className="btn-primary text-sm">Push Pending</button>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <StatCard title="Total" value={data?.total} icon={ArrowPathIcon} color="blue" />
        <StatCard title="Success" value={data?.success} icon={CheckCircleIcon} color="green" />
        <StatCard title="Failed" value={data?.failed} icon={XCircleIcon} color="red" />
        <StatCard title="Pending" value={data?.pending} icon={ArrowPathIcon} color="yellow" />
      </div>

      {data?.recent_failures?.length > 0 && (
        <div className="card">
          <h3 className="font-semibold text-white mb-4">Recent Failures</h3>
          <div className="space-y-2">
            {data.recent_failures.map(log => (
              <div key={log.id} className="bg-red-900/20 border border-red-900/50 rounded-lg px-4 py-3">
                <div className="flex items-center justify-between">
                  <span className="text-white text-sm font-medium">
                    {log.student_id} — {log.course_code}
                  </span>
                  <span className="text-xs text-slate-400">Attempt {log.attempt_count}</span>
                </div>
                <p className="text-red-400 text-xs mt-1">{log.error_message}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
