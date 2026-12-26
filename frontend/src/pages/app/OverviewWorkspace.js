import React, { useEffect, useState, useCallback } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useDispatch, useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  VideoCameraIcon, UserGroupIcon, ExclamationTriangleIcon,
  ArrowPathIcon, CpuChipIcon, CheckCircleIcon, ArrowRightIcon,
  ShieldCheckIcon, ChartBarIcon, ArrowDownTrayIcon,
} from '@heroicons/react/24/outline';
import {
  ResponsiveContainer, ComposedChart, BarChart, Area, Bar, Line, XAxis, YAxis,
  Tooltip, CartesianGrid, ReferenceLine, Legend, Cell,
} from 'recharts';
import api, { downloadFile, extractApiError, extractApiErrorSync } from '../../services/api';
import { setInstitutionApplication } from '../../store/slices/authSlice';
import StatCard from '../../components/common/StatCard';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import {
  WorkspaceHeader, WorkspaceTabs, WorkspaceSection, WorkspaceError,
} from '../../components/common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';
import {
  DEPT_CHART_COLORS, mergeDepartmentTrends, computeWeekDelta,
} from '../../utils/reporting';

/**
 * /app/overview — Workspace 1 of 5 (Stage 5 consolidation).
 *
 * Tabs:
 *   overview — KPIs, quick actions, attention queue (admins)
 *              / active sessions (lecturer, attendance officer)
 *   reports  — institution analytics + per-course report + CSV export
 *              (can_view_reports)
 */

const OPERATIONAL_STATUSES = ['active', 'trial_active', 'trial'];

const QUICK_ACTIONS = [
  {
    key: 'sync-students',
    label: 'Sync Students',
    endpoint: '/integration/sync-students/',
    perm: 'can_manage_integrations',
    successMessage: (r) => {
      if (r?.synced !== undefined || r?.created !== undefined) {
        return `Students synced (${r.synced ?? r.created ?? 0} updated)`;
      }
      return r?.message || 'Student synchronization queued';
    },
  },
  {
    key: 'sync-courses',
    label: 'Sync Courses',
    endpoint: '/integration/sync-courses/',
    perm: 'can_manage_integrations',
    successMessage: (r) => {
      if (r?.synced !== undefined || r?.created !== undefined) {
        return `Courses synced (${r.synced ?? r.created ?? 0} updated)`;
      }
      return r?.message || 'Course synchronization queued';
    },
  },
  {
    key: 'train-embeddings',
    label: 'Train All Embeddings',
    endpoint: '/embeddings/train/',
    perm: 'can_manage_compliance',
    successMessage: (r) => {
      if (r?.queued !== undefined || r?.students !== undefined) {
        return `Embedding training queued for ${r.queued ?? r.students} students`;
      }
      return r?.message || 'Full embedding training job queued';
    },
  },
  {
    key: 'push-attendance',
    label: 'Push Pending Attendance',
    endpoint: '/integration/push-attendance/',
    perm: 'can_manage_integrations',
    successMessage: (r) => {
      const count = r?.queued ?? r?.pushed ?? r?.synced ?? 0;
      return r?.message || `Pushed ${count} attendance records`;
    },
  },
];

function actionError(err, fallback) {
  return extractApiErrorSync(err, fallback);
}

const ADMIN_ROLES = ['super_admin', 'school_admin', 'department_admin'];

export default function OverviewWorkspace() {
  const { user } = useSelector(s => s.auth);
  const { tab: tabParam } = useParams();
  const navigate = useNavigate();
  const isAdminView = ADMIN_ROLES.includes(user?.role);
  const canViewReports = hasPermission(user, 'can_view_reports');

  const tabs = [
    { key: 'overview', label: 'Overview' },
    ...(canViewReports ? [{ key: 'reports', label: 'Reports' }] : []),
  ];
  const valid = tabs.some(t => t.key === tabParam);
  const tab = valid ? tabParam : 'overview';

  const changeTab = (key) => {
    navigate(key === 'overview' ? '/app/overview' : `/app/overview/${key}`, { replace: true });
  };

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        title="Overview"
        description={isAdminView
          ? 'Real-time overview of FaceTrack operations across your institution.'
          : 'Your active sessions and what needs your attention.'}
      />

      <WorkspaceTabs tabs={tabs} active={tab} onChange={changeTab} />

      {user?.role === 'department_admin' && (
        <div className="rounded-lg border border-sky-800 bg-sky-900/20 px-4 py-2.5 text-sm text-sky-200"
          data-testid="dept-scope-banner">
          Viewing <strong>{user.department_name || 'your department'}</strong>
          {' '}— all stats, sessions, and reports on this page are scoped to
          your department.
        </div>
      )}

      {tab === 'overview' && (isAdminView ? <AdminOverview /> : <LecturerOverview />)}
      {tab === 'reports' && canViewReports && <ReportsTab />}
    </div>
  );
}

/* ── Admin overview ─────────────────────────────────────────────── */

function AdminOverview() {
  const dispatch = useDispatch();
  const { user, institutionApplication } = useSelector(s => s.auth);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busyAction, setBusyAction] = useState(null);

  const loadStats = useCallback(() =>
    api.get('/admin-monitor/dashboard/')
      .then(r => { setStats(r.data.data); setError(null); })
      .catch(err => setError(actionError(err, 'Unable to load overview'))), []);

  useEffect(() => {
    loadStats().finally(() => setLoading(false));
    // Institution application status (registration lifecycle) — syncs into
    // Redux so InstitutionStatusBanner and Overview stay consistent.
    api.get('/register/application/')
      .then(r => {
        const payload = r.data?.data !== undefined ? r.data.data : r.data;
        dispatch(setInstitutionApplication(payload));
      })
      .catch(() => {});
  }, [loadStats, dispatch]);

  const runQuickAction = async (action) => {
    if (busyAction) return;
    setBusyAction(action.key);
    try {
      const r = await api.post(action.endpoint);
      toast.success(action.successMessage(r.data?.data || r.data || {}));
      loadStats();
    } catch (err) {
      toast.error(actionError(err, `${action.label} failed`));
    } finally {
      setBusyAction(null);
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  const visibleActions = QUICK_ACTIONS.filter(a => hasPermission(user, a.perm));

  // The institution is not operational yet (awaiting approval / suspended / rejected) —
  // say so plainly and disable write quick actions instead of letting them fail silently.
  const instStatus = (institutionApplication?.status || user?.institution_status || '').toLowerCase();
  const pendingApplication = Boolean(
    institutionApplication && institutionApplication.is_operational === false
    && !OPERATIONAL_STATUSES.includes(institutionApplication.status)
  );
  const isInstitutionRestricted = Boolean(
    user && user.role !== 'super_admin' && user.institution
    && (pendingApplication || (instStatus && !OPERATIONAL_STATUSES.includes(instStatus)))
  );

  return (
    <div className="space-y-6">
      <WorkspaceError message={error} />

      {pendingApplication && (
        <div className={`card flex items-start gap-3 ${
          institutionApplication.status === 'suspended'
            ? 'border-red-500/40 bg-red-500/5'
            : 'border-warning-500/40 bg-warning-500/5'
        }`}>
          <ExclamationTriangleIcon className={`w-5 h-5 mt-0.5 shrink-0 ${
            institutionApplication.status === 'suspended' ? 'text-red-400' : 'text-yellow-400'
          }`} />
          <div className="min-w-0">
            <p className="font-semibold text-white text-sm">
              {institutionApplication.status === 'suspended'
                ? 'Your institution is currently suspended'
                : institutionApplication.status === 'rejected'
                  ? 'Your institution application was not approved'
                  : 'Your institution is awaiting platform approval'}
            </p>
            <p className="text-xs text-slate-400 mt-1">
              {institutionApplication.status === 'suspended'
                ? 'Operational actions are paused while this institution is suspended. Contact support@facetrack.app.'
                : institutionApplication.status === 'rejected'
                  ? (institutionApplication.rejection_reason || 'Contact the platform administrator for details.')
                  : `Current status: ${String(institutionApplication.status || '').replace(/_/g, ' ')}. A platform administrator will review your application and activate your trial.`}
            </p>
            {institutionApplication.rejection_reason && institutionApplication.status === 'rejected' && (
              <p className="text-xs text-slate-400 mt-1">
                Reason: {institutionApplication.rejection_reason}
              </p>
            )}
          </div>
        </div>
      )}

      {/* KPI grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
        <StatCard title="Active Sessions" value={stats?.active_sessions}
          icon={VideoCameraIcon} color="green" subtitle="Currently running" />
        <StatCard title="Today's Sessions" value={stats?.today_sessions}
          icon={VideoCameraIcon} color="blue" subtitle="Scheduled today" />
        <StatCard title="Pending Verification" value={stats?.pending_approvals}
          icon={CheckCircleIcon} color="yellow" subtitle="Awaiting review" />
        <StatCard title="Unknown Faces" value={stats?.unreviewed_unknown_faces}
          icon={ExclamationTriangleIcon} color="red" subtitle="Unreviewed alerts" />
        <StatCard title="Sync Failures" value={stats?.sync_failures}
          icon={ArrowPathIcon} color="red" subtitle="Failed synchronizations" />
        <StatCard title="Total Students" value={stats?.total_students}
          icon={UserGroupIcon} color="blue" subtitle="Active students" />
        <StatCard title="Embedding Coverage" value={`${stats?.embedding_coverage ?? 0}%`}
          icon={CpuChipIcon} color="purple" subtitle={`${stats?.trained_students ?? 0} trained`} />
        <StatCard title="Weekly Attendance" value={stats?.weekly_approved_attendance}
          icon={CheckCircleIcon} color="green" subtitle="Approved this week" />
      </div>

      {visibleActions.length > 0 && (
        <WorkspaceSection
          title="Quick Actions"
          description={isInstitutionRestricted
            ? 'Write actions are disabled while your institution is not operational.'
            : 'Actions run immediately and report their result.'}
        >
          <div className="flex flex-wrap gap-3">
            {visibleActions.map(action => {
              const isBusy = busyAction === action.key;
              return (
                <button
                  key={action.key}
                  type="button"
                  onClick={() => runQuickAction(action)}
                  disabled={!!busyAction || isInstitutionRestricted}
                  aria-busy={isBusy}
                  title={isInstitutionRestricted ? 'Institution is not operational yet' : action.label}
                  className="btn-secondary text-sm flex items-center gap-2
                             disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  {isBusy && (
                    <span className="w-3.5 h-3.5 border-2 border-white border-t-transparent
                                     rounded-full animate-spin" />
                  )}
                  {isBusy ? `${action.label}…` : action.label}
                </button>
              );
            })}
          </div>
        </WorkspaceSection>
      )}

      {/* Attention queue — deep links into the relevant workspace tab */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <AttentionCard
          to="/app/sessions/verification"
          icon={CheckCircleIcon}
          label="Verification queue"
          value={stats?.pending_approvals ?? 0}
          hint="Low-confidence detections to review"
        />
        <AttentionCard
          to="/app/sessions/records"
          icon={ShieldCheckIcon}
          label="Unknown faces"
          value={stats?.unreviewed_unknown_faces ?? 0}
          hint="Unreviewed alerts awaiting triage"
        />
        <AttentionCard
          to="/app/devices/integrations"
          icon={ArrowPathIcon}
          label="Sync failures"
          value={stats?.sync_failures ?? 0}
          hint="Failed synchronizations to retry"
        />
      </div>
    </div>
  );
}

function AttentionCard({ to, icon: Icon, label, value, hint }) {
  return (
    <Link to={to}
      className="card hover:border-slate-700 transition-colors flex items-start gap-3">
      <div className="w-9 h-9 rounded-lg bg-slate-800 flex items-center justify-center flex-shrink-0">
        <Icon className="w-5 h-5 text-primary-400" />
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-white">{label}</p>
        <p className="text-2xl font-bold text-white mt-0.5">{value}</p>
        <p className="text-xs text-slate-500 mt-0.5">{hint}</p>
      </div>
      <ArrowRightIcon className="w-4 h-4 text-slate-600 flex-shrink-0 mt-1" />
    </Link>
  );
}

/* ── Lecturer / attendance-officer overview ─────────────────────── */

function LecturerOverview() {
  const [activeSessions, setActiveSessions] = useState([]);
  const [pendingCount, setPendingCount] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      api.get('/sessions/active/').then(r => r.data.data || []).catch(() => []),
      api.get('/attendance/pending-verification/')
        .then(r => r.data.data?.count ?? (r.data.data?.results || []).length)
        .catch(() => null),
    ]).then(([active, pending]) => {
      setActiveSessions(active);
      setPendingCount(pending);
    }).finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <StatCard title="Active Sessions" value={activeSessions.length}
          icon={VideoCameraIcon} color="green" subtitle="Currently running" />
        <StatCard title="Pending Verification" value={pendingCount ?? '—'}
          icon={CheckCircleIcon} color="yellow" subtitle="Awaiting your decision" />
      </div>

      <WorkspaceSection
        title="Active Sessions"
        description="Sessions currently capturing attendance."
        action={(
          <Link to="/app/sessions" className="text-sm text-primary-400 hover:text-primary-300">
            Go to Sessions
          </Link>
        )}
      >
        {activeSessions.length === 0 ? (
          <p className="text-sm text-slate-500 py-6 text-center">No sessions running right now.</p>
        ) : (
          <div className="space-y-3">
            {activeSessions.map(session => (
              <Link key={session.id} to={`/sessions/${session.id}`}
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
        )}
      </WorkspaceSection>
    </div>
  );
}

/* ── Reports tab ────────────────────────────────────────────────── */

function ReportsTab() {
  const [analytics, setAnalytics] = useState(null);
  const [trend, setTrend] = useState([]);
  const [deptPayload, setDeptPayload] = useState({ departments: [], minSessions: 3 });
  const [eligibilityTarget, setEligibilityTarget] = useState(75);
  const [courses, setCourses] = useState([]);
  const [selectedCourse, setSelectedCourse] = useState('');
  const [courseReport, setCourseReport] = useState(null);
  const [loadingAnalytics, setLoadingAnalytics] = useState(true);
  const [loadingCourse, setLoadingCourse] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.get('/reporting/analytics/')
      .then(r => { setAnalytics(r.data.data); setError(null); })
      .catch(err => setError(extractApiErrorSync(err, 'Failed to load analytics')))
      .finally(() => setLoadingAnalytics(false));

    api.get('/reporting/trends/weekly/', { params: { weeks: 8 } })
      .then(r => {
        const payload = r.data?.data ?? r.data;
        setTrend(payload?.trend || []);
      })
      .catch(() => {});

    api.get('/reporting/trends/departments/', { params: { weeks: 8 } })
      .then(r => {
        const payload = r.data?.data ?? r.data;
        setDeptPayload({
          departments: payload?.departments || [],
          minSessions: payload?.min_sessions || 3,
        });
      })
      .catch(() => {});

    api.get('/attendance/policies/')
      .then(r => {
        const list = r.data?.data?.results || r.data?.results || [];
        const def = list.find(p => !p.course) || list[0];
        if (def?.min_eligibility_percent != null) {
          setEligibilityTarget(Number(def.min_eligibility_percent));
        }
      })
      .catch(() => {});

    api.get('/courses/', { params: { page_size: 100 } })
      .then(r => {
        const payload = r.data?.data ?? r.data;
        setCourses(Array.isArray(payload) ? payload : (payload?.results || []));
      })
      .catch(() => {});
  }, []);

  const loadCourseReport = async (courseId) => {
    setSelectedCourse(courseId);
    if (!courseId) { setCourseReport(null); return; }
    setLoadingCourse(true);
    try {
      const r = await api.get(`/reporting/courses/${courseId}/`);
      const payload = r.data?.data ?? r.data;
      setCourseReport(Array.isArray(payload) ? payload : []);
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Failed to load course report'));
      setCourseReport(null);
    } finally {
      setLoadingCourse(false);
    }
  };

  const handleExport = async () => {
    if (!selectedCourse || exporting) return;
    setExporting(true);
    try {
      const course = courses.find(c => c.id === selectedCourse);
      const filename = `${course?.course_code || 'course'}_attendance.csv`;
      const savedName = await downloadFile(`/reporting/courses/${selectedCourse}/export/`, filename);
      toast.success(`Downloaded ${savedName}`);
    } catch (err) {
      const msg = await extractApiError(err, 'Export failed — please try again');
      toast.error(msg);
    } finally {
      setExporting(false);
    }
  };

  const overlayDepts = (deptPayload.departments || []).slice(0, 6);
  const chartRows = mergeDepartmentTrends(trend, overlayDepts);
  const weekDelta = computeWeekDelta(trend);
  const leagueChartData = (deptPayload.departments || []).map(dept => ({
    ...dept,
    label: dept.code || dept.name,
    fullName: dept.code ? `${dept.code} — ${dept.name}` : dept.name,
  }));
  const leagueBarColor = (dept) => (
    dept.rank === 1 ? '#fbbf24' : (dept.qualified ? '#38bdf8' : '#64748b')
  );

  if (loadingAnalytics) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-6">
      <WorkspaceError message={error} />

      {analytics && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[
            { label: 'Students', value: analytics.total_students },
            { label: 'Courses', value: analytics.total_courses },
            { label: 'Finalized Sessions', value: analytics.finalized_sessions },
            { label: 'Avg Attendance', value: `${analytics.platform_avg_attendance_pct}%` },
          ].map(s => (
            <div key={s.label} className="card text-center">
              <p className="text-2xl font-bold text-primary-400">{s.value ?? '—'}</p>
              <p className="text-xs text-slate-400 mt-1">{s.label}</p>
            </div>
          ))}
        </div>
      )}

      {chartRows.length > 0 && (
        <WorkspaceSection>
          <div className="flex items-center gap-4 mb-4">
            <ChartBarIcon className="w-5 h-5 text-primary-400" />
            <h3 className="font-semibold text-white flex-1">Weekly Attendance Trend</h3>
            {weekDelta && (
              <span data-testid="trend-wow-delta"
                className={`text-xs font-medium px-2 py-1 rounded ${
                  weekDelta.delta >= 0
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-red-500/15 text-red-300'
                }`}>
                {weekDelta.delta >= 0 ? '▲' : '▼'} {Math.abs(weekDelta.delta)} pts vs prior week
              </span>
            )}
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={chartRows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="trendFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#38bdf8" stopOpacity={0.35} />
                    <stop offset="100%" stopColor="#38bdf8" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis dataKey="week_label" tick={{ fill: '#94a3b8', fontSize: 12 }}
                  tickLine={false} axisLine={{ stroke: '#1e293b' }} />
                <YAxis yAxisId="pct" tick={{ fill: '#94a3b8', fontSize: 12 }} domain={[0, 100]}
                  tickLine={false} axisLine={false} tickFormatter={v => `${v}%`} />
                <YAxis yAxisId="vol" orientation="right" hide domain={[0, 'dataMax + 2']} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #1e293b', borderRadius: 8 }}
                  labelStyle={{ color: '#e2e8f0' }}
                  formatter={(value, name) => (
                    name === 'Sessions' ? [value, name] : [`${value}%`, name]
                  )}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <ReferenceLine yAxisId="pct" y={eligibilityTarget} stroke="#fbbf24"
                  strokeDasharray="6 4"
                  label={{ value: `Target ${eligibilityTarget}%`, fill: '#fbbf24', fontSize: 11, position: 'insideTopRight' }} />
                <Bar yAxisId="vol" dataKey="sessions" name="Sessions" fill="#334155"
                  radius={[4, 4, 0, 0]} maxBarSize={28} />
                <Area yAxisId="pct" type="monotone" dataKey="attendance_pct" name="Institution"
                  stroke="#38bdf8" strokeWidth={2.5} fill="url(#trendFill)"
                  dot={false} activeDot={{ r: 4 }} />
                {overlayDepts.map((dept, i) => (
                  <Line key={dept.id} yAxisId="pct" type="monotone" dataKey={dept.id}
                    name={dept.code || dept.name}
                    stroke={DEPT_CHART_COLORS[i % DEPT_CHART_COLORS.length]}
                    strokeWidth={1.75} dot={false} connectNulls />
                ))}
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </WorkspaceSection>
      )}

      {deptPayload.departments.length > 0 && (
        <WorkspaceSection>
          <div className="flex items-center gap-4 mb-1">
            <ChartBarIcon className="w-5 h-5 text-primary-400" />
            <h3 className="font-semibold text-white flex-1">Department League Table</h3>
          </div>
          <p className="text-xs text-slate-400 mb-4">
            Trailing 4 weeks · ranks departments with at least {deptPayload.minSessions} sessions;
            fewer sessions is provisional.
          </p>
          <div data-testid="dept-comparison-chart" className="mb-4"
            style={{ height: Math.max(120, leagueChartData.length * 44 + 40) }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={leagueChartData} layout="vertical"
                margin={{ top: 0, right: 24, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                <XAxis type="number" domain={[0, 100]} tick={{ fill: '#94a3b8', fontSize: 12 }}
                  tickLine={false} axisLine={{ stroke: '#1e293b' }}
                  tickFormatter={v => `${v}%`} />
                <YAxis type="category" dataKey="label" width={90}
                  tick={{ fill: '#e2e8f0', fontSize: 12 }} tickLine={false}
                  axisLine={{ stroke: '#1e293b' }} />
                <Tooltip content={({ active, payload }) => {
                  if (!active || !payload?.length) return null;
                  const d = payload[0].payload;
                  return (
                    <div className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs">
                      <div className="text-slate-200 font-semibold mb-1">{d.fullName}</div>
                      <div className="text-slate-400">Attendance: <span className="text-white">{d.attendance_pct}%</span></div>
                      <div className="text-slate-400">Sessions: <span className="text-white">{d.sessions}</span></div>
                      <div className="text-slate-400">Week delta: <span className="text-white">
                        {d.delta_pts == null ? '—' : `${d.delta_pts > 0 ? '+' : ''}${d.delta_pts} pts`}
                      </span></div>
                      {!d.qualified && <div className="text-sky-300 mt-1">Provisional</div>}
                    </div>
                  );
                }} />
                <ReferenceLine x={eligibilityTarget} stroke="#fbbf24" strokeDasharray="6 4"
                  label={{ value: `Target ${eligibilityTarget}%`, fill: '#fbbf24', fontSize: 11, position: 'insideTopRight' }} />
                <Bar dataKey="attendance_pct" name="Attendance" radius={[0, 4, 4, 0]}
                  maxBarSize={26}>
                  {leagueChartData.map(dept => (
                    <Cell key={dept.id} fill={leagueBarColor(dept)} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm" data-testid="dept-league-table">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-4">Rank</th>
                  <th className="pb-2 pr-4">Department</th>
                  <th className="pb-2 pr-4">Sessions</th>
                  <th className="pb-2 pr-4">Attendance</th>
                  <th className="pb-2">Trend (4 wks)</th>
                </tr>
              </thead>
              <tbody>
                {deptPayload.departments.map(dept => (
                  <tr key={dept.id} className={`border-b border-slate-800/50 ${dept.rank === 1 ? 'bg-amber-400/5' : ''}`}>
                    <td className="py-2 pr-4 text-white font-semibold">
                      {dept.rank ? (dept.rank === 1 ? '★ 1' : dept.rank) : '—'}
                    </td>
                    <td className="py-2 pr-4 text-white">
                      {dept.code ? `${dept.code} — ${dept.name}` : dept.name}
                    </td>
                    <td className="py-2 pr-4 text-slate-400">{dept.sessions}</td>
                    <td className="py-2 pr-4">
                      <div className="flex items-center gap-2">
                        <div className="w-24 h-2 rounded bg-slate-800 overflow-hidden">
                          <div className="h-full rounded bg-sky-400"
                            style={{ width: `${Math.min(100, dept.attendance_pct)}%` }} />
                        </div>
                        <span className="text-slate-200">{dept.attendance_pct}%</span>
                      </div>
                    </td>
                    <td className="py-2">
                      <div className="flex items-center gap-2">
                        {dept.delta_pts == null ? (
                          <span className="text-xs text-slate-500">—</span>
                        ) : (
                          <span className={`text-xs font-medium ${dept.delta_pts >= 0 ? 'text-emerald-300' : 'text-red-300'}`}>
                            {dept.delta_pts >= 0 ? '▲' : '▼'} {Math.abs(dept.delta_pts)} pts
                          </span>
                        )}
                        {!dept.qualified && <span className="badge-info">Provisional</span>}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </WorkspaceSection>
      )}

      <WorkspaceSection>
        <div className="flex items-center gap-4 mb-4">
          <ChartBarIcon className="w-5 h-5 text-primary-400" />
          <h3 className="font-semibold text-white flex-1">Course Report</h3>
          {selectedCourse && (
            <button onClick={handleExport} disabled={exporting}
              className="btn-secondary text-xs flex items-center gap-1 disabled:opacity-60">
              <ArrowDownTrayIcon className="w-3 h-3" />
              {exporting ? 'Exporting…' : 'Export CSV'}
            </button>
          )}
        </div>

        <select
          value={selectedCourse}
          onChange={e => loadCourseReport(e.target.value)}
          className="input max-w-xs"
        >
          <option value="">Select a course…</option>
          {courses.map(c => (
            <option key={c.id} value={c.id}>
              {c.course_code} — {c.course_title}
            </option>
          ))}
        </select>

        {loadingCourse && <LoadingSpinner className="h-24" />}

        {courseReport && !loadingCourse && (
          <div className="overflow-x-auto mt-4">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-4">Student</th>
                  <th className="pb-2 pr-4">ID</th>
                  <th className="pb-2 pr-4">Attended</th>
                  <th className="pb-2 pr-4">Avg %</th>
                  <th className="pb-2">Exam Eligible</th>
                </tr>
              </thead>
              <tbody>
                {courseReport.map(row => (
                  <tr key={row.student_id} className="border-b border-slate-800/50">
                    <td className="py-2 pr-4 text-white">{row.student_name}</td>
                    <td className="py-2 pr-4 text-slate-400">{row.student_number}</td>
                    <td className="py-2 pr-4 text-slate-400">
                      {row.attended}/{row.total_sessions}
                    </td>
                    <td className="py-2 pr-4 text-slate-400">{row.average_percentage}%</td>
                    <td className="py-2">
                      <span className={`badge-${row.is_exam_eligible ? 'success' : 'danger'}`}>
                        {row.is_exam_eligible ? 'Eligible' : 'Ineligible'}
                      </span>
                      {row.is_provisional && (
                        <span className="badge-info ml-2"
                          title={`${row.total_sessions} finalized sessions — eligibility firms up at 3+`}>
                          Provisional
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </WorkspaceSection>
    </div>
  );
}
