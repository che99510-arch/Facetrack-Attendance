import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  CalendarDaysIcon, ClockIcon, BellIcon, ArrowPathIcon,
  CheckCircleIcon, XCircleIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

/**
 * /student/attendance — the student's own attendance view.
 *
 * The backend exposes four student-scoped endpoints that previously had no
 * UI at all:
 *   GET  /student/attendance/         — attendance history (approved/synced)
 *   GET  /student/timetable/          — timetable for the student's courses
 *   GET  /student/active-sessions/    — live sessions right now
 *   GET  /student/notifications/      — notifications (mark read supported)
 */
const TABS = [
  { key: 'attendance', label: 'My Attendance', icon: CheckCircleIcon },
  { key: 'timetable', label: 'Timetable', icon: CalendarDaysIcon },
  { key: 'sessions', label: 'Live Sessions', icon: ClockIcon },
  { key: 'notifications', label: 'Notifications', icon: BellIcon },
];

function unwrap(res) {
  const body = res.data;
  return body && body.data !== undefined ? body.data : body;
}

function asList(data) {
  if (Array.isArray(data)) return data;
  if (data && Array.isArray(data.results)) return data.results;
  return [];
}

const STATUS_BADGE = {
  present: 'badge-success',
  late: 'badge-warning',
  absent: 'badge-danger',
  left_early: 'badge-warning',
  excused: 'badge-info',
  approved: 'badge-success',
  synchronized: 'badge-success',
};

export default function StudentAttendance() {
  const [tab, setTab] = useState('attendance');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [attendance, setAttendance] = useState([]);
  const [timetable, setTimetable] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [notifications, setNotifications] = useState([]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [a, t, s, n] = await Promise.all([
        api.get('/student/attendance/').catch(() => null),
        api.get('/student/timetable/').catch(() => null),
        api.get('/student/active-sessions/').catch(() => null),
        api.get('/student/notifications/').catch(() => null),
      ]);
      setAttendance(a ? asList(unwrap(a)) : []);
      setTimetable(t ? asList(unwrap(t)) : []);
      setSessions(s ? asList(unwrap(s)) : []);
      setNotifications(n ? asList(unwrap(n)) : []);
      setError(null);
    } catch (e) {
      setError(e?.response?.data?.error?.message || 'Failed to load your attendance data');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const markRead = async (id) => {
    try {
      await api.patch(`/student/notifications/${id}/read/`);
      setNotifications(prev => prev.map(n => (n.id === id ? { ...n, is_read: true } : n)));
    } catch {
      toast.error('Could not mark notification as read');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">My Attendance</h1>
          <p className="text-slate-400 text-sm mt-1">
            Your attendance history, timetable, live sessions and notifications.
          </p>
        </div>
        <button onClick={load} className="btn-secondary text-xs flex items-center gap-1.5">
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      <div className="flex flex-wrap gap-2">
        {TABS.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium flex items-center gap-1.5 transition-colors
              ${tab === key
                ? 'bg-primary-600 text-white'
                : 'bg-slate-800 text-slate-400 hover:text-white'}`}
          >
            <Icon className="w-4 h-4" /> {label}
          </button>
        ))}
      </div>

      {error && (
        <div className="card border border-red-500/40 text-red-400 text-sm">{error}</div>
      )}

      {loading ? (
        <LoadingSpinner className="h-48" />
      ) : (
        <>
          {tab === 'attendance' && (
            <div className="card p-0 overflow-hidden">
              {attendance.length === 0 ? (
                <Empty text="No attendance records yet." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-slate-800">
                        {['Date', 'Course', 'Status'].map(h => (
                          <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {attendance.map(r => (
                        <tr key={r.id} className="border-b border-slate-800/50">
                          <td className="px-4 py-3 text-slate-300">{r.session_date || r.date || '—'}</td>
                          <td className="px-4 py-3 text-white font-medium">
                            {r.course_code || r.course?.course_code || r.course_detail?.course_code || '—'}
                          </td>
                          <td className="px-4 py-3">
                            <span className={STATUS_BADGE[r.status] || 'badge-info'}>
                              {String(r.status || '').replace(/_/g, ' ')}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {tab === 'timetable' && (
            <div className="card p-0 overflow-hidden">
              {timetable.length === 0 ? (
                <Empty text="No timetable entries for your courses." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-slate-800">
                        {['Course', 'Day', 'Start', 'End', 'Classroom', 'Lecturer'].map(h => (
                          <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {timetable.map(t => (
                        <tr key={t.id} className="border-b border-slate-800/50">
                          <td className="px-4 py-3 text-white font-medium">
                            {t.course_detail?.course_code || t.course_code || '—'}
                          </td>
                          <td className="px-4 py-3 text-slate-300 capitalize">{t.day_of_week}</td>
                          <td className="px-4 py-3 text-slate-300">{t.start_time}</td>
                          <td className="px-4 py-3 text-slate-300">{t.end_time}</td>
                          <td className="px-4 py-3 text-slate-400">{t.classroom || '—'}</td>
                          <td className="px-4 py-3 text-slate-400">
                            {t.lecturer_detail?.full_name || '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {tab === 'sessions' && (
            <div className="space-y-3">
              {sessions.length === 0 ? (
                <div className="card"><Empty text="No live sessions right now." /></div>
              ) : sessions.map(s => (
                <div key={s.id} className="card flex items-center justify-between gap-4">
                  <div>
                    <p className="font-medium text-white">
                      {s.course_detail?.course_code} — {s.course_detail?.course_title}
                    </p>
                    <p className="text-xs text-slate-400 mt-0.5">
                      {s.session_date} · started {s.start_time || '—'}
                    </p>
                  </div>
                  <span className="badge-success">LIVE</span>
                </div>
              ))}
            </div>
          )}

          {tab === 'notifications' && (
            <div className="space-y-3">
              {notifications.length === 0 ? (
                <div className="card"><Empty text="No notifications." /></div>
              ) : notifications.map(n => (
                <div key={n.id} className={`card flex items-start justify-between gap-4 ${n.is_read ? 'opacity-60' : ''}`}>
                  <div>
                    <p className="font-medium text-white text-sm">{n.title || n.subject || 'Notification'}</p>
                    <p className="text-xs text-slate-400 mt-0.5">{n.message || n.body || ''}</p>
                    <p className="text-[11px] text-slate-500 mt-1">
                      {n.created_at ? new Date(n.created_at).toLocaleString() : ''}
                    </p>
                  </div>
                  {!n.is_read && (
                    <button onClick={() => markRead(n.id)} className="btn-secondary text-xs">
                      Mark read
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Empty({ text }) {
  return (
    <div className="text-center py-12 text-slate-500">
      <XCircleIcon className="w-8 h-8 mx-auto mb-2 opacity-30" />
      <p className="text-sm">{text}</p>
    </div>
  );
}
