import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { CheckCircleIcon } from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

const STATUS_STYLE = {
  active: 'badge-success',
  scheduled: 'badge-info',
  closed: 'badge-warning',
  finalized: 'badge-success',
  cancelled: 'badge-danger',
  paused: 'badge-warning',
};

export default function AdminSessions() {
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [finalizing, setFinalizing] = useState({});

  useEffect(() => {
    api.get('/sessions/', { params: { page_size: 50 } })
      .then(r => setSessions(r.data.data?.results || []))
      .catch(err => toast.error(extractApiErrorSync(err, 'Failed to load sessions')))
      .finally(() => setLoading(false));
  }, []);

  const handleFinalize = async (sessionId) => {
    setFinalizing(prev => ({ ...prev, [sessionId]: true }));
    try {
      const r = await api.post(`/attendance/sessions/${sessionId}/finalize/`);
      setSessions(prev => prev.map(s =>
        s.id === sessionId ? { ...s, status: 'finalized' } : s));
      const d = r.data.data;
      toast.success(`Finalized: ${d.records_created} created, ${d.records_updated} updated`);
    } catch (e) {
      toast.error(extractApiErrorSync(e, 'Finalization failed'));
    } finally {
      setFinalizing(prev => ({ ...prev, [sessionId]: false }));
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">All Sessions</h1>
        <p className="text-slate-400 text-sm mt-1">
          Manage attendance sessions. Finalize a closed session to compute attendance records.
        </p>
      </div>

      <div className="card p-0 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800">
                {['Course', 'Lecturer', 'Date', 'Status', 'Registered', 'Actions'].map(h => (
                  <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sessions.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    No sessions found.
                  </td>
                </tr>
              )}
              {sessions.map(s => (
                <tr key={s.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                  <td className="px-4 py-3 font-medium text-white">
                    {s.course_detail?.course_code}
                    {(s.classroom_detail?.code || (typeof s.classroom === 'object' && s.classroom?.code)) && (
                      <span className="text-slate-500 text-xs ml-1">
                        · {s.classroom_detail?.code || s.classroom?.code}
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-slate-400">
                    {s.lecturer_detail?.full_name}
                  </td>
                  <td className="px-4 py-3 text-slate-400">{s.session_date}</td>
                  <td className="px-4 py-3">
                    <span className={STATUS_STYLE[s.status] || 'badge-info'}>
                      {s.status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-slate-300">{s.total_registered}</td>
                  <td className="px-4 py-3">
                    {s.status === 'closed' && (
                      <button
                        onClick={() => handleFinalize(s.id)}
                        disabled={finalizing[s.id]}
                        className="btn-primary text-xs flex items-center gap-1">
                        <CheckCircleIcon className="w-3 h-3" />
                        {finalizing[s.id] ? 'Finalizing…' : 'Finalize'}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
