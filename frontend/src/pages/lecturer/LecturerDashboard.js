import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { VideoCameraIcon, CheckCircleIcon, ClockIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import StatCard from '../../components/common/StatCard';
import LoadingSpinner from '../../components/common/LoadingSpinner';

export default function LecturerDashboard() {
  const { user } = useSelector(s => s.auth);
  const [activeSessions, setActiveSessions] = useState([]);
  const [recentSessions, setRecentSessions] = useState([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      api.get('/sessions/active/'),
      api.get('/sessions/', { params: { page_size: 5 } }),
      api.get('/attendance/pending/'),
    ]).then(([active, recent, pending]) => {
      setActiveSessions(active.data.data || []);
      setRecentSessions(recent.data.data?.results || []);
      setPendingCount(pending.data.data?.count || 0);
    }).finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">
          Welcome, {user?.first_name || 'Lecturer'}
        </h1>
        <p className="text-slate-400 text-sm mt-1">Manage your attendance sessions</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard title="Active Sessions" value={activeSessions.length}
          icon={VideoCameraIcon} color="green" subtitle="Currently running" />
        <StatCard title="Pending Approvals" value={pendingCount}
          icon={CheckCircleIcon} color="yellow" subtitle="Awaiting your review" />
        <StatCard title="Recent Sessions" value={recentSessions.length}
          icon={ClockIcon} color="blue" subtitle="Last 5 sessions" />
      </div>

      {/* Active sessions */}
      {activeSessions.length > 0 && (
        <div className="card">
          <h3 className="font-semibold text-white mb-4 flex items-center gap-2">
            <span className="w-2 h-2 bg-green-400 rounded-full live-pulse" />
            Active Sessions
          </h3>
          <div className="space-y-3">
            {activeSessions.map(session => (
              <Link key={session.id} to={`/lecturer/sessions/${session.id}`}
                className="flex items-center justify-between bg-slate-800 hover:bg-slate-700
                           rounded-lg px-4 py-3 transition-colors">
                <div>
                  <p className="font-medium text-white">{session.course_detail?.course_code}</p>
                  <p className="text-sm text-slate-400">{session.course_detail?.course_title}</p>
                </div>
                <div className="text-right">
                  <p className="text-sm text-green-400 font-medium">LIVE</p>
                  <p className="text-xs text-slate-400">
                    {session.total_recognized}/{session.total_registered} recognized
                  </p>
                </div>
              </Link>
            ))}
          </div>
        </div>
      )}

      {/* Recent sessions */}
      <div className="card">
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-semibold text-white">Recent Sessions</h3>
          <Link to="/lecturer/sessions" className="text-sm text-primary-400 hover:text-primary-300">
            View all
          </Link>
        </div>
        <div className="space-y-2">
          {recentSessions.map(session => (
            <Link key={session.id} to={`/lecturer/sessions/${session.id}`}
              className="flex items-center justify-between bg-slate-800 hover:bg-slate-700
                         rounded-lg px-4 py-3 transition-colors">
              <div>
                <p className="font-medium text-white text-sm">{session.course_detail?.course_code}</p>
                <p className="text-xs text-slate-400">{session.session_date}</p>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-xs text-slate-400">
                  {session.attendance_rate}% attendance
                </span>
                <span className={`badge-${
                  session.status === 'approved' ? 'success' :
                  session.status === 'active' ? 'info' : 'warning'
                }`}>
                  {session.status}
                </span>
              </div>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
