import React, { useEffect, useState, useCallback } from 'react';
import toast from 'react-hot-toast';
import { CheckCircleIcon, XCircleIcon, UserIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import ConfidenceBadge from '../../components/common/ConfidenceBadge';
import LoadingSpinner from '../../components/common/LoadingSpinner';

/**
 * Verification Queue — lecturer reviews low-confidence observations.
 * Replaces the old "Approvals" approval-workflow page.
 * Calls the new PATCH /attendance/observations/{id}/verify/ endpoint.
 */
export default function LecturerApprovals() {
  const [pending, setPending] = useState([]);
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState({});
  const [sessionFilter, setSessionFilter] = useState('');

  const loadPending = useCallback(async () => {
    const params = sessionFilter ? { session: sessionFilter } : {};
    try {
      const r = await api.get('/attendance/pending-verification/', { params });
      setPending(r.data.data?.results || []);
    } catch {
      toast.error('Failed to load verification queue');
    } finally {
      setLoading(false);
    }
  }, [sessionFilter]);

  useEffect(() => { loadPending(); }, [loadPending]);

  const verify = async (obsId, accepted) => {
    setProcessing(prev => ({ ...prev, [obsId]: true }));
    try {
      await api.post(`/attendance/observations/${obsId}/verify/`, { accepted });
      setPending(prev => prev.filter(o => o.id !== obsId));
      toast.success(accepted ? 'Observation accepted' : 'Observation rejected');
    } catch {
      toast.error('Verification failed');
    } finally {
      setProcessing(prev => ({ ...prev, [obsId]: false }));
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Verification Queue</h1>
        <p className="text-slate-400 text-sm mt-1">
          Low-confidence detections awaiting your decision. Each observation is
          an individual detection event — accepting it counts toward that student's
          presence intervals.
        </p>
      </div>

      {pending.length === 0 ? (
        <div className="card text-center py-12 text-slate-500">
          <CheckCircleIcon className="w-10 h-10 mx-auto mb-3 opacity-30" />
          <p>No observations pending verification.</p>
        </div>
      ) : (
        <div className="card">
          <div className="flex items-center justify-between mb-4">
            <span className="text-sm text-slate-400">
              {pending.length} observation{pending.length !== 1 ? 's' : ''} pending
            </span>
          </div>

          <div className="space-y-3">
            {pending.map(obs => (
              <div key={obs.id}
                className="flex items-center justify-between gap-4
                           bg-slate-800 rounded-lg px-4 py-3">
                <div className="flex items-center gap-3">
                  <div className="w-9 h-9 rounded-full bg-slate-700
                                  flex items-center justify-center flex-shrink-0">
                    <UserIcon className="w-5 h-5 text-slate-400" />
                  </div>
                  <div>
                    <p className="text-sm font-medium text-white">
                      {obs.student_detail?.full_name || obs.student}
                    </p>
                    <p className="text-xs text-slate-400">
                      {obs.student_detail?.student_id} ·{' '}
                      {new Date(obs.observed_at).toLocaleTimeString()}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <ConfidenceBadge score={obs.confidence_score} />
                  <button
                    onClick={() => verify(obs.id, true)}
                    disabled={processing[obs.id]}
                    title="Accept — count this detection"
                    className="p-2 text-green-400 hover:bg-green-900/30
                               rounded transition-colors disabled:opacity-50">
                    <CheckCircleIcon className="w-5 h-5" />
                  </button>
                  <button
                    onClick={() => verify(obs.id, false)}
                    disabled={processing[obs.id]}
                    title="Reject — discard this detection"
                    className="p-2 text-red-400 hover:bg-red-900/30
                               rounded transition-colors disabled:opacity-50">
                    <XCircleIcon className="w-5 h-5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
