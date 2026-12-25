import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

export default function LecturerSessions() {
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState('all');

  useEffect(() => {
    setLoading(true);
    setError(null);
    const params = filter !== 'all' ? { status: filter } : {};
    api.get('/sessions/', { params })
      .then(r => setSessions(r.data.data?.results || []))
      .catch(err => setError(extractApiErrorSync(err, 'Failed to load sessions')))
      .finally(() => setLoading(false));
  }, [filter]);

  const statusColor = {
    active: 'success', scheduled: 'info', closed: 'warning',
    finalized: 'success', approved: 'success', cancelled: 'danger',
  };

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-white">My Sessions</h1>

      {/* Filter tabs */}
      <div className="flex gap-2 flex-wrap">
        {['all', 'active', 'scheduled', 'closed', 'approved'].map(s => (
          <button key={s} onClick={() => setFilter(s)}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors capitalize
              ${filter === s
                ? 'bg-primary-600 text-white'
                : 'bg-slate-800 text-slate-400 hover:text-white'}`}>
            {s}
          </button>
        ))}
      </div>

      {error && (
        <div className="card border border-red-500/40 text-red-300 text-sm" role="alert">
          {error}
        </div>
      )}

      {loading ? <LoadingSpinner className="h-48" /> : (
        <div className="space-y-3">
          {sessions.length === 0 ? (
            <div className="card text-center py-12 text-slate-500">No sessions found</div>
          ) : sessions.map(session => {
            const attendedCount = session.total_approved
              || Math.round(((session.attendance_rate || 0) / 100) * (session.total_registered || 0));
            return (
              <Link key={session.id} to={`/sessions/${session.id}`}
                className="card flex items-center justify-between hover:border-slate-700 transition-colors">
                <div>
                  <div className="flex items-center gap-3">
                    <p className="font-semibold text-white">{session.course_detail?.course_code}</p>
                    <span className={`badge-${statusColor[session.status] || 'info'}`}>
                      {session.status}
                    </span>
                  </div>
                  <p className="text-sm text-slate-400 mt-1">{session.course_detail?.course_title}</p>
                  <p className="text-xs text-slate-500 mt-1">
                    {session.session_date} · {session.trigger_type}
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-lg font-bold text-white">{session.attendance_rate}%</p>
                  <p className="text-xs text-slate-400">
                    {attendedCount}/{session.total_registered}
                  </p>
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
