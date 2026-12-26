import React, { useEffect, useState, useCallback } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  CheckCircleIcon, XCircleIcon, UserIcon, ArrowPathIcon,
  VideoCameraIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import ConfidenceBadge from '../../components/common/ConfidenceBadge';
import AttendanceRecordsPanel from '../../components/attendance/AttendanceRecordsPanel';
import {
  WorkspaceHeader, WorkspaceTabs, WorkspaceSection, WorkspaceEmpty, WorkspaceError,
} from '../../components/common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';

/**
 * /app/sessions — Workspace 2 of 5 (Stage 5 consolidation).
 *
 * Tabs:
 *   sessions     — all sessions (admins) / my sessions (lecturer) + finalize
 *   verification — low-confidence observation queue (can_verify_attendance)
 *   records      — finalized attendance records + override drawer
 *                  (can_override_attendance)
 *
 * The active tab is mirrored in the URL (/app/sessions/verification).
 */

const STATUS_STYLE = {
  active: 'badge-success',
  scheduled: 'badge-info',
  closed: 'badge-warning',
  finalized: 'badge-success',
  approved: 'badge-success',
  cancelled: 'badge-danger',
  paused: 'badge-warning',
};

export default function SessionsWorkspace() {
  const { user } = useSelector(s => s.auth);
  const { tab: tabParam } = useParams();
  const navigate = useNavigate();
  const canVerify = hasPermission(user, 'can_verify_attendance');
  const canOverride = hasPermission(user, 'can_override_attendance');

  const tabs = [
    { key: 'sessions', label: 'Sessions' },
    ...(canVerify ? [{ key: 'verification', label: 'Verification Queue' }] : []),
    ...(canOverride ? [{ key: 'records', label: 'Attendance Records' }] : []),
  ];
  const valid = tabs.some(t => t.key === tabParam);
  // Derived from the URL — no local mirror, so deep links and the
  // browser back button always agree with the active tab.
  const tab = valid ? tabParam : 'sessions';

  const changeTab = (key) => {
    navigate(key === 'sessions' ? '/app/sessions' : `/app/sessions/${key}`, { replace: true });
  };

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        title="Sessions"
        description="Run and review attendance sessions, clear the verification queue, and correct records."
      />

      <WorkspaceTabs tabs={tabs} active={tab} onChange={changeTab} />

      {tab === 'sessions' && <SessionsTab />}
      {tab === 'verification' && canVerify && <VerificationTab />}
      {tab === 'records' && canOverride && (
        <WorkspaceSection title="Attendance Records"
          description="Every override keeps the original status and is written to the audit log.">
          <AttendanceRecordsPanel title="All Records" />
        </WorkspaceSection>
      )}
    </div>
  );
}

/* ── Sessions tab ───────────────────────────────────────────────── */

function SessionsTab() {
  const { user } = useSelector(s => s.auth);
  const canStart = hasPermission(user, 'can_start_sessions');
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusFilter, setStatusFilter] = useState('all');
  const [finalizing, setFinalizing] = useState({});
  const [running, setRunning] = useState({});
  const [extending, setExtending] = useState({});
  const [extendOpen, setExtendOpen] = useState(null);
  const [extendMinutes, setExtendMinutes] = useState({});
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [courses, setCourses] = useState([]);
  const [classrooms, setClassrooms] = useState([]);
  const [cameras, setCameras] = useState([]);
  const [form, setForm] = useState({
    course: '', classroom: '', camera_source: '', session_date: '', notes: '',
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = { page_size: 50 };
      if (statusFilter !== 'all') params.status = statusFilter;
      const r = await api.get('/sessions/', { params });
      setSessions(r.data.data?.results || []);
      setError(null);
    } catch (err) {
      setError(err?.response?.data?.error?.message || 'Failed to load sessions');
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!showForm) return;
    api.get('/courses/').then(r => setCourses(r.data.data?.results || [])).catch(() => {});
    api.get('/sessions/classrooms/').then(r => setClassrooms(r.data.data?.results || [])).catch(() => {});
    api.get('/cameras/').then(r => setCameras(r.data.data?.results || [])).catch(() => {});
  }, [showForm]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = { ...form };
      if (!payload.classroom) delete payload.classroom;
      if (!payload.camera_source) delete payload.camera_source;
      if (!payload.notes) delete payload.notes;
      if (!payload.session_date) delete payload.session_date;
      await api.post('/sessions/', payload);
      toast.success('Session scheduled');
      setForm({ course: '', classroom: '', camera_source: '', session_date: '', notes: '' });
      setShowForm(false);
      load();
    } catch (err) {
      const d = err?.response?.data?.error?.details;
      const first = d ? Object.values(d).flat()[0] : null;
      toast.error(first || err?.response?.data?.error?.message || 'Could not create session');
    } finally {
      setSaving(false);
    }
  };

  const handleStart = async (s) => {
    setRunning(prev => ({ ...prev, [s.id]: 'start' }));
    try {
      const body = s.camera_source ? { camera_source_id: s.camera_source } : {};
      await api.post(`/sessions/${s.id}/start/`, body);
      setSessions(prev => prev.map(x => (x.id === s.id ? { ...x, status: 'active' } : x)));
      toast.success('Session started');
    } catch (err) {
      toast.error(err?.response?.data?.error?.message
        || err?.response?.data?.detail || 'Could not start session');
    } finally {
      setRunning(prev => ({ ...prev, [s.id]: null }));
    }
  };

  const handleStop = async (s) => {
    setRunning(prev => ({ ...prev, [s.id]: 'stop' }));
    try {
      await api.post(`/sessions/${s.id}/stop/`);
      setSessions(prev => prev.map(x => (x.id === s.id ? { ...x, status: 'closed' } : x)));
      toast.success('Session stopped — ready to finalize');
    } catch (err) {
      toast.error(err?.response?.data?.error?.message
        || err?.response?.data?.detail || 'Could not stop session');
    } finally {
      setRunning(prev => ({ ...prev, [s.id]: null }));
    }
  };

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

  /**
   * Extend a scheduled/active session. The API takes an absolute ISO end_time
   * later than the current end (or scheduled end / start when unset), so we
   * compute it from the session's latest known boundary plus the chosen
   * minutes — never from the browser clock.
   */
  const handleExtend = async (s, minutes) => {
    const mins = Number(minutes);
    if (!Number.isFinite(mins) || mins <= 0) {
      toast.error('Enter minutes greater than 0');
      return;
    }
    const baseRaw = s.end_time || s.scheduled_end_time || s.start_time;
    const base = new Date(baseRaw);
    if (Number.isNaN(base.getTime())) {
      toast.error('Cannot determine the current end time for this session');
      return;
    }
    const newEnd = new Date(base.getTime() + mins * 60 * 1000);
    setExtending(prev => ({ ...prev, [s.id]: true }));
    try {
      const r = await api.post(`/sessions/${s.id}/extend/`, {
        end_time: newEnd.toISOString(),
      });
      const updated = r.data.data || {};
      setSessions(prev => prev.map(x => (x.id === s.id ? { ...x, ...updated } : x)));
      toast.success(`Extended by ${mins} min — now ends ${new Date(updated.end_time || newEnd).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`);
      setExtendOpen(null);
      setExtendMinutes(prev => ({ ...prev, [s.id]: '' }));
    } catch (err) {
      const status = err?.response?.status;
      const body = err?.response?.data;
      const detail = body?.error?.details?.detail
        || (typeof body?.detail === 'string' ? body.detail : null)
        || body?.error?.message;
      if (status === 403) toast.error('You do not have permission to extend this session.');
      else if (status === 404) toast.error(detail || 'Session not found or no longer extendable.');
      else if (status === 409) toast.error(detail || 'Session state changed — refresh and try again.');
      else toast.error(detail || 'Could not extend session');
    } finally {
      setExtending(prev => ({ ...prev, [s.id]: false }));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {['all', 'active', 'scheduled', 'closed', 'finalized'].map(s => (
          <button key={s} onClick={() => setStatusFilter(s)}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors capitalize
              ${statusFilter === s
                ? 'bg-primary-600 text-white'
                : 'bg-slate-800 text-slate-400 hover:text-white'}`}>
            {s}
          </button>
        ))}
        <div className="flex-1" />
        {canStart && (
          <button onClick={() => setShowForm(v => !v)} className="btn-primary text-xs flex items-center gap-1.5">
            {showForm ? 'Cancel' : '+ New Session'}
          </button>
        )}
        <button onClick={load} className="btn-secondary text-xs flex items-center gap-1.5">
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      {showForm && (
        <form onSubmit={handleCreate} className="card space-y-4">
          <h3 className="font-semibold text-white">Schedule a session</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="lg:col-span-2">
              <label className="block text-xs text-slate-400 mb-1" htmlFor="ses-course">Course</label>
              <select id="ses-course" required className="input text-sm"
                value={form.course}
                onChange={e => setForm(p => ({ ...p, course: e.target.value }))}>
                <option value="" disabled>Select course…</option>
                {courses.map(c => (
                  <option key={c.id} value={c.id}>{c.course_code} — {c.course_title}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="ses-date">Date</label>
              <input id="ses-date" type="date" className="input text-sm"
                value={form.session_date}
                onChange={e => setForm(p => ({ ...p, session_date: e.target.value }))} />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="ses-room">Classroom</label>
              <select id="ses-room" className="input text-sm"
                value={form.classroom}
                onChange={e => setForm(p => ({ ...p, classroom: e.target.value }))}>
                <option value="">— None —</option>
                {classrooms.map(c => (
                  <option key={c.id} value={c.id}>{c.code} — {c.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="ses-cam">Camera (optional)</label>
              <select id="ses-cam" className="input text-sm"
                value={form.camera_source}
                onChange={e => setForm(p => ({ ...p, camera_source: e.target.value }))}>
                <option value="">— None —</option>
                {cameras.map(c => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </div>
            <div className="lg:col-span-3">
              <label className="block text-xs text-slate-400 mb-1" htmlFor="ses-notes">Notes</label>
              <input id="ses-notes" className="input text-sm"
                placeholder="Optional"
                value={form.notes}
                onChange={e => setForm(p => ({ ...p, notes: e.target.value }))} />
            </div>
          </div>
          <div className="flex gap-3">
            <button type="submit" disabled={saving} className="btn-primary text-sm">
              {saving ? 'Scheduling…' : 'Schedule session'}
            </button>
            <button type="button" onClick={() => setShowForm(false)} className="btn-secondary text-sm">
              Cancel
            </button>
          </div>
        </form>
      )}

      <WorkspaceError message={error} />

      {loading ? <LoadingSpinner className="h-48" /> : sessions.length === 0 ? (
        <WorkspaceEmpty icon={VideoCameraIcon} title="No sessions found"
          hint="Sessions appear here once scheduled or started." />
      ) : (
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
                {sessions.map(s => (
                  <tr key={s.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                    <td className="px-4 py-3 font-medium text-white">
                      <Link to={`/sessions/${s.id}`} className="hover:text-primary-400">
                        {s.course_detail?.course_code}
                      </Link>
                      {(s.classroom_detail?.code || (typeof s.classroom === 'object' && s.classroom?.code)) && (
                        <span className="text-slate-500 text-xs ml-1">
                          · {s.classroom_detail?.code || s.classroom?.code}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-400">
                      {s.lecturer_detail?.full_name}
                    </td>
                    <td className="px-4 py-3 text-slate-400">
                      {s.session_date}
                      {(s.end_time || s.scheduled_end_time) && (
                        <span className="block text-xs text-slate-500">
                          ends {new Date(s.end_time || s.scheduled_end_time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                          {s.extension_count > 0 && (
                            <span className="text-amber-400/80"> · extended ×{s.extension_count}</span>
                          )}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span className={STATUS_STYLE[s.status] || 'badge-info'}>{s.status}</span>
                    </td>
                    <td className="px-4 py-3 text-slate-300">{s.total_registered}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2 flex-wrap">
                        <Link
                          to={`/sessions/${s.id}`}
                          className="btn-secondary text-xs flex items-center gap-1"
                          data-testid={`open-studio-${s.id}`}
                        >
                          <VideoCameraIcon className="w-3 h-3" />
                          {s.status === 'active' ? 'Live studio' : 'Open studio'}
                        </Link>
                        {canStart && (s.status === 'scheduled' || s.status === 'paused') && (
                          <button
                            onClick={() => handleStart(s)}
                            disabled={!!running[s.id]}
                            className="btn-primary text-xs flex items-center gap-1 disabled:opacity-50">
                            <VideoCameraIcon className="w-3 h-3" />
                            {running[s.id] === 'start' ? 'Starting…' : 'Start'}
                          </button>
                        )}
                        {canStart && s.status === 'active' && (
                          <button
                            onClick={() => handleStop(s)}
                            disabled={!!running[s.id]}
                            className="btn-secondary text-xs flex items-center gap-1 disabled:opacity-50">
                            {running[s.id] === 'stop' ? 'Stopping…' : 'Stop'}
                          </button>
                        )}
                        {canStart && (s.status === 'active' || s.status === 'scheduled') && (
                          <button
                            onClick={() => setExtendOpen(prev => (prev === s.id ? null : s.id))}
                            disabled={!!extending[s.id]}
                            className="btn-secondary text-xs flex items-center gap-1 disabled:opacity-50">
                            {extending[s.id] ? 'Extending…' : 'Extend'}
                          </button>
                        )}
                        {s.status === 'closed' && (
                          <button
                            onClick={() => handleFinalize(s.id)}
                            disabled={finalizing[s.id]}
                            className="btn-primary text-xs flex items-center gap-1">
                            <CheckCircleIcon className="w-3 h-3" />
                            {finalizing[s.id] ? 'Finalizing…' : 'Finalize'}
                          </button>
                        )}
                      </div>
                      {extendOpen === s.id && (
                        <div className="mt-2 flex flex-wrap items-center gap-1.5">
                          {[15, 30].map(m => (
                            <button key={m} type="button"
                              onClick={() => handleExtend(s, m)}
                              disabled={!!extending[s.id]}
                              className="btn-secondary text-xs px-2 py-1 disabled:opacity-50">
                              +{m}m
                            </button>
                          ))}
                          <input
                            type="number" min="1" max="600"
                            value={extendMinutes[s.id] || ''}
                            onChange={e => setExtendMinutes(prev => ({ ...prev, [s.id]: e.target.value }))}
                            placeholder="min"
                            aria-label="Custom minutes"
                            className="input text-xs w-16 py-1"
                            onKeyDown={e => {
                              if (e.key === 'Enter') {
                                e.preventDefault();
                                handleExtend(s, extendMinutes[s.id]);
                              }
                            }}
                          />
                          <button type="button"
                            onClick={() => handleExtend(s, extendMinutes[s.id])}
                            disabled={!!extending[s.id] || !extendMinutes[s.id]}
                            className="btn-primary text-xs px-2 py-1 disabled:opacity-50">
                            Apply
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

/* ── Verification queue tab ─────────────────────────────────────── */

function VerificationTab() {
  const [pending, setPending] = useState([]);
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState({});

  const loadPending = useCallback(async () => {
    try {
      const r = await api.get('/attendance/pending-verification/');
      setPending(r.data.data?.results || []);
    } catch {
      toast.error('Failed to load verification queue');
    } finally {
      setLoading(false);
    }
  }, []);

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

  if (loading) return <LoadingSpinner className="h-48" />;

  if (pending.length === 0) {
    return (
      <WorkspaceEmpty icon={CheckCircleIcon} title="No observations pending verification."
        hint="Low-confidence detections awaiting a decision appear here." />
    );
  }

  return (
    <WorkspaceSection
      title="Verification Queue"
      description="Each observation is an individual detection event — accepting it counts toward that student's presence intervals."
      action={<span className="text-xs text-slate-400">{pending.length} pending</span>}
    >
      <div className="space-y-3">
        {pending.map(obs => (
          <div key={obs.id}
            className="flex items-center justify-between gap-4 bg-slate-800 rounded-lg px-4 py-3">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-full bg-slate-700 flex items-center
                              justify-center flex-shrink-0">
                <UserIcon className="w-5 h-5 text-slate-400" />
              </div>
              <div>
                <p className="text-sm font-medium text-white">
                  {obs.student_detail?.full_name || obs.student}
                </p>
                <p className="text-xs text-slate-400">
                  {obs.student_detail?.student_id} · {new Date(obs.observed_at).toLocaleTimeString()}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <ConfidenceBadge score={obs.confidence_score} />
              <button onClick={() => verify(obs.id, true)} disabled={processing[obs.id]}
                title="Accept — count this detection"
                className="p-2 text-green-400 hover:bg-green-900/30 rounded transition-colors
                           disabled:opacity-50">
                <CheckCircleIcon className="w-5 h-5" />
              </button>
              <button onClick={() => verify(obs.id, false)} disabled={processing[obs.id]}
                title="Reject — discard this detection"
                className="p-2 text-red-400 hover:bg-red-900/30 rounded transition-colors
                           disabled:opacity-50">
                <XCircleIcon className="w-5 h-5" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </WorkspaceSection>
  );
}
