import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  ResponsiveContainer, BarChart, Bar, PieChart, Pie, Cell,
  XAxis, YAxis, Tooltip, CartesianGrid, Legend,
} from 'recharts';
import {
  ChartBarIcon, ArrowDownTrayIcon, ArrowPathIcon, XMarkIcon,
  AcademicCapIcon, BuildingOfficeIcon, UserIcon, MagnifyingGlassIcon,
  CheckCircleIcon, ExclamationCircleIcon,
} from '@heroicons/react/24/outline';
import api, { downloadFile, extractApiError, extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceError, WorkspaceSection } from '../common/WorkspaceHeader';

const CHART_COLORS = ['#38bdf8', '#22c55e', '#f59e0b', '#a78bfa', '#f43f5e', '#2dd4bf'];

const unwrap = (res) => res?.data?.data ?? res?.data;

export default function ComplianceReportsPanel() {
  const [overview, setOverview] = useState(null);
  const [students, setStudents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [exportingSummary, setExportingSummary] = useState(false);

  // Drill-down drawers
  const [deptDrawer, setDeptDrawer] = useState(null); // { dept, courses, loading }
  const [courseDrawer, setCourseDrawer] = useState(null); // { course, rows, loading, exporting }
  const [studentDrawer, setStudentDrawer] = useState(null); // { student, rows, loading }
  const [studentSearch, setStudentSearch] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ovRes, stRes] = await Promise.allSettled([
        api.get('/reporting/overview/'),
        api.get('/students/', { params: { page_size: 200 } }),
      ]);
      if (ovRes.status === 'fulfilled') {
        setOverview(unwrap(ovRes.value));
      } else {
        setError(extractApiErrorSync(ovRes.reason, 'Failed to load compliance reports'));
      }
      if (stRes.status === 'fulfilled') {
        const sd = unwrap(stRes.value);
        setStudents(Array.isArray(sd) ? sd : (sd?.results || []));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadData(); }, [loadData]);

  const openDepartmentDrilldown = async (dept) => {
    setDeptDrawer({ dept, courses: [], loading: true });
    try {
      const r = await api.get(`/reporting/departments/${dept.id}/`);
      setDeptDrawer({ dept, courses: unwrap(r) || [], loading: false });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not load department drill-down'));
      setDeptDrawer({ dept, courses: [], loading: false });
    }
  };

  const openCourseDrilldown = async (course) => {
    setCourseDrawer({ course, rows: [], loading: true, exporting: false });
    try {
      const r = await api.get(`/reporting/courses/${course.id}/eligibility/`);
      setCourseDrawer({ course, rows: unwrap(r) || [], loading: false, exporting: false });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not load course eligibility drill-down'));
      setCourseDrawer({ course, rows: [], loading: false, exporting: false });
    }
  };

  const openStudentDrilldown = async (student) => {
    setStudentDrawer({ student, rows: [], loading: true });
    try {
      const r = await api.get(`/reporting/students/${student.id}/`);
      setStudentDrawer({ student, rows: unwrap(r) || [], loading: false });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not load student attendance drill-down'));
      setStudentDrawer({ student, rows: [], loading: false });
    }
  };

  const handleExportSummaryCSV = async () => {
    setExportingSummary(true);
    try {
      const saved = await downloadFile('/reporting/export/summary/', 'eligibility_summary.csv');
      toast.success(`Downloaded ${saved}`);
    } catch (err) {
      toast.error(await extractApiError(err, 'Export failed'));
    } finally {
      setExportingSummary(false);
    }
  };

  const handleExportCourseCSV = async (course) => {
    if (!course) return;
    setCourseDrawer(prev => (prev ? { ...prev, exporting: true } : prev));
    try {
      const saved = await downloadFile(
        `/reporting/courses/${course.id}/export/`,
        `${course.course_code || 'course'}_attendance.csv`
      );
      toast.success(`Downloaded ${saved}`);
    } catch (err) {
      toast.error(await extractApiError(err, 'Course export failed'));
    } finally {
      setCourseDrawer(prev => (prev ? { ...prev, exporting: false } : prev));
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} />;

  const kpis = overview?.kpis || {};
  const departments = overview?.departments || [];
  const courses = overview?.courses || [];
  const trend = overview?.trend || [];

  const pieEligibilityData = [
    { name: 'Exam Eligible', value: kpis.total_eligible ?? 0, color: '#22c55e' },
    { name: 'Ineligible', value: kpis.total_ineligible ?? 0, color: '#f43f5e' },
  ];
  const hasEligibilityData = pieEligibilityData.some(d => d.value > 0);

  const filteredStudents = students.filter(s => {
    const q = studentSearch.trim().toLowerCase();
    if (!q) return true;
    return `${s.full_name} ${s.student_id}`.toLowerCase().includes(q);
  });

  return (
    <div className="space-y-6">
      {/* Header bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-white flex items-center gap-2">
            <ChartBarIcon className="w-5 h-5 text-primary-400" />
            Attendance Analytics &amp; Exam Eligibility Reports
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Interactive Recharts visualizations with department, course, and student drill-downs.
            Threshold: <span className="text-white font-medium">{overview?.eligibility_threshold_pct ?? 75}%</span>.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button type="button" onClick={loadData} className="btn-secondary text-xs flex items-center gap-1.5">
            <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
          </button>
          <button
            type="button"
            onClick={handleExportSummaryCSV}
            disabled={exportingSummary}
            className="btn-primary text-xs flex items-center gap-1.5 disabled:opacity-60"
          >
            <ArrowDownTrayIcon className="w-3.5 h-3.5" />
            {exportingSummary ? 'Exporting…' : 'Export Eligibility CSV'}
          </button>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="card text-center">
          <p className="text-2xl font-bold text-primary-400">{kpis.average_attendance_pct ?? 0}%</p>
          <p className="text-xs text-slate-400 mt-1">Institution Avg Attendance</p>
        </div>
        <div className="card text-center">
          <p className="text-2xl font-bold text-green-400">{kpis.eligibility_rate_pct ?? 0}%</p>
          <p className="text-xs text-slate-400 mt-1">
            Exam Eligibility ({kpis.total_eligible ?? 0} / {(kpis.total_eligible ?? 0) + (kpis.total_ineligible ?? 0)})
          </p>
        </div>
        <div className="card text-center">
          <p className="text-2xl font-bold text-white">{kpis.total_courses ?? 0}</p>
          <p className="text-xs text-slate-400 mt-1">Active Courses ({kpis.total_departments ?? 0} depts)</p>
        </div>
        <div className="card text-center">
          <p className="text-2xl font-bold text-sky-300">{kpis.anonymized_historical_records ?? 0}</p>
          <p className="text-xs text-slate-400 mt-1">Anonymized Historical Records Kept</p>
        </div>
      </div>

      {/* Recharts Row 1: Department BarChart + Eligibility PieChart */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <WorkspaceSection className="lg:col-span-2">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold text-white text-sm">Department Attendance &amp; Eligibility (click bar to drill down)</h3>
            <span className="text-xs text-slate-400">{departments.length} departments</span>
          </div>
          {departments.length === 0 ? (
            <p className="text-sm text-slate-500 py-10 text-center">No department attendance data recorded yet.</p>
          ) : (
            <div className="h-64 w-full" data-testid="dept-recharts-container">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={departments}
                  margin={{ top: 8, right: 16, left: 0, bottom: 8 }}
                  onClick={(state) => {
                    const idx = state?.activeTooltipIndex;
                    if (idx !== undefined && departments[idx]) {
                      openDepartmentDrilldown(departments[idx]);
                    }
                  }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
                  <YAxis stroke="#94a3b8" domain={[0, 100]} fontSize={12} unit="%" />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: 8 }}
                    formatter={(val, name) => [`${val}%`, name]}
                  />
                  <Legend />
                  <Bar dataKey="average_percentage" name="Avg Attendance %" fill="#38bdf8" radius={[4, 4, 0, 0]} cursor="pointer" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {departments.map(d => (
              <button
                key={d.id}
                type="button"
                onClick={() => openDepartmentDrilldown(d)}
                className="btn-secondary text-xs flex items-center gap-1.5"
              >
                <BuildingOfficeIcon className="w-3.5 h-3.5 text-primary-400" />
                {d.name} ({d.average_percentage}%)
              </button>
            ))}
          </div>
        </WorkspaceSection>

        <WorkspaceSection>
          <h3 className="font-semibold text-white text-sm mb-3">Overall Exam Eligibility</h3>
          {!hasEligibilityData ? (
            <p className="text-sm text-slate-500 py-10 text-center">No finalized student grades yet.</p>
          ) : (
            <div className="h-64 w-full" data-testid="eligibility-pie-container">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={pieEligibilityData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={48}
                    outerRadius={78}
                    paddingAngle={3}
                  >
                    {pieEligibilityData.map((entry, i) => (
                      <Cell key={entry.name} fill={entry.color || CHART_COLORS[i % CHART_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: 8 }} />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </WorkspaceSection>
      </div>

      {/* Recharts Row 2: Course Eligibility BarChart + Daily Trend */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <WorkspaceSection>
          <h3 className="font-semibold text-white text-sm mb-3">Course Eligibility Breakdown (click bar to drill down)</h3>
          {courses.length === 0 ? (
            <p className="text-sm text-slate-500 py-10 text-center">No courses available.</p>
          ) : (
            <div className="h-64 w-full" data-testid="course-eligibility-chart">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={courses}
                  margin={{ top: 8, right: 16, left: 0, bottom: 8 }}
                  onClick={(state) => {
                    const idx = state?.activeTooltipIndex;
                    if (idx !== undefined && courses[idx]) {
                      openCourseDrilldown(courses[idx]);
                    }
                  }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="course_code" stroke="#94a3b8" fontSize={12} />
                  <YAxis stroke="#94a3b8" allowDecimals={false} fontSize={12} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: 8 }} />
                  <Legend />
                  <Bar dataKey="eligible_count" name="Eligible" fill="#22c55e" radius={[4, 4, 0, 0]} cursor="pointer" />
                  <Bar dataKey="ineligible_count" name="Ineligible" fill="#f43f5e" radius={[4, 4, 0, 0]} cursor="pointer" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </WorkspaceSection>

        <WorkspaceSection>
          <h3 className="font-semibold text-white text-sm mb-3">Recent Daily Attendance Trend (14 days)</h3>
          {trend.length === 0 ? (
            <p className="text-sm text-slate-500 py-10 text-center">No finalized sessions in the last 14 days.</p>
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={trend} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" domain={[0, 100]} unit="%" fontSize={12} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: 8 }} />
                  <Bar dataKey="average_percentage" name="Daily Avg %" fill="#a78bfa" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </WorkspaceSection>
      </div>

      {/* Courses & Students Drill-Down Tables */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <WorkspaceSection title="Courses Eligibility Index" description="Click any course row to open student eligibility drill-down.">
          <div className="overflow-x-auto mt-2">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-3">Course</th>
                  <th className="pb-2 pr-3">Avg %</th>
                  <th className="pb-2 pr-3">Eligible</th>
                  <th className="pb-2 text-right">Drill-down</th>
                </tr>
              </thead>
              <tbody>
                {courses.map(c => (
                  <tr key={c.id} className="border-b border-slate-800/60">
                    <td className="py-2 pr-3">
                      <p className="text-white font-medium">{c.course_code}</p>
                      <p className="text-xs text-slate-400">{c.course_title}</p>
                    </td>
                    <td className="py-2 pr-3 text-slate-200">{c.average_percentage}%</td>
                    <td className="py-2 pr-3 text-xs">
                      <span className="text-green-400">{c.eligible_count}</span>
                      <span className="text-slate-500"> / {c.total_students}</span>
                    </td>
                    <td className="py-2 text-right">
                      <button
                        type="button"
                        onClick={() => openCourseDrilldown(c)}
                        className="btn-secondary text-xs px-2.5 py-1"
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
                {courses.length === 0 && (
                  <tr><td colSpan={4} className="py-6 text-center text-slate-500">No courses.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </WorkspaceSection>

        <WorkspaceSection title="Student Attendance Drill-Down" description="Search and inspect per-course eligibility for any student.">
          <div className="relative mt-2 mb-3">
            <MagnifyingGlassIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
            <input
              className="input pl-9 text-sm"
              placeholder="Filter students by name or ID…"
              value={studentSearch}
              onChange={e => setStudentSearch(e.target.value)}
              aria-label="Filter students for attendance drill-down"
            />
          </div>
          <div className="divide-y divide-slate-800 max-h-64 overflow-y-auto">
            {filteredStudents.slice(0, 30).map(st => (
              <div key={st.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                <div>
                  <p className="text-white font-medium">{st.full_name}</p>
                  <p className="text-xs text-slate-400 font-mono">{st.student_id}</p>
                </div>
                <button
                  type="button"
                  onClick={() => openStudentDrilldown(st)}
                  className="btn-secondary text-xs px-2.5 py-1"
                >
                  View eligibility
                </button>
              </div>
            ))}
            {filteredStudents.length === 0 && (
              <p className="text-sm text-slate-500 py-6 text-center">No students found.</p>
            )}
          </div>
        </WorkspaceSection>
      </div>

      {/* Department Drill-Down Drawer */}
      {deptDrawer && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/50" onClick={() => setDeptDrawer(null)}>
          <aside
            className="w-full max-w-xl bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5"
            onClick={e => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-label="Department drill-down"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <BuildingOfficeIcon className="w-5 h-5 text-primary-400" />
                  {deptDrawer.dept.name}
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Avg {deptDrawer.dept.average_percentage}% · {deptDrawer.dept.course_count} courses · {deptDrawer.dept.student_count} students
                </p>
              </div>
              <button type="button" onClick={() => setDeptDrawer(null)} className="text-slate-400 hover:text-white" aria-label="Close">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>
            {deptDrawer.loading ? (
              <LoadingSpinner className="h-32" />
            ) : deptDrawer.courses.length === 0 ? (
              <p className="text-sm text-slate-500">No course records in this department.</p>
            ) : (
              <div className="space-y-3">
                {deptDrawer.courses.map(c => (
                  <div key={c.course_code} className="bg-slate-800/60 border border-slate-800 rounded-lg p-4 flex items-center justify-between gap-3">
                    <div>
                      <p className="font-semibold text-white">{c.course_code} — {c.course_title}</p>
                      <p className="text-xs text-slate-400 mt-0.5">
                        {c.present_records}/{c.total_records} present · {c.average_percentage}% avg
                      </p>
                    </div>
                    {c.course_id && (
                      <button
                        type="button"
                        onClick={() => {
                          const match = courses.find(x => x.id === c.course_id) || { id: c.course_id, course_code: c.course_code, course_title: c.course_title };
                          setDeptDrawer(null);
                          openCourseDrilldown(match);
                        }}
                        className="btn-secondary text-xs px-2.5 py-1"
                      >
                        Course Eligibility
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </aside>
        </div>
      )}

      {/* Course Eligibility Drill-Down Drawer */}
      {courseDrawer && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/50" onClick={() => setCourseDrawer(null)}>
          <aside
            className="w-full max-w-2xl bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5"
            onClick={e => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-label="Course eligibility drill-down"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <AcademicCapIcon className="w-5 h-5 text-primary-400" />
                  {courseDrawer.course.course_code} — {courseDrawer.course.course_title}
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  {courseDrawer.course.department_name || 'Course'} · Student exam eligibility breakdown
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleExportCourseCSV(courseDrawer.course)}
                  disabled={courseDrawer.exporting}
                  className="btn-secondary text-xs flex items-center gap-1.5"
                >
                  <ArrowDownTrayIcon className="w-3.5 h-3.5" />
                  {courseDrawer.exporting ? 'Exporting…' : 'Export CSV'}
                </button>
                <button type="button" onClick={() => setCourseDrawer(null)} className="text-slate-400 hover:text-white" aria-label="Close">
                  <XMarkIcon className="w-5 h-5" />
                </button>
              </div>
            </div>
            {courseDrawer.loading ? (
              <LoadingSpinner className="h-32" />
            ) : courseDrawer.rows.length === 0 ? (
              <p className="text-sm text-slate-500 py-6 text-center">No finalized student attendance records for this course.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-slate-400 text-left border-b border-slate-800">
                      <th className="pb-2 pr-3">Student</th>
                      <th className="pb-2 pr-3">Attended</th>
                      <th className="pb-2 pr-3">Avg %</th>
                      <th className="pb-2">Exam Eligibility</th>
                    </tr>
                  </thead>
                  <tbody>
                    {courseDrawer.rows.map(row => (
                      <tr key={row.student_id} className="border-b border-slate-800/60">
                        <td className="py-2.5 pr-3">
                          <p className="text-white">{row.student_name}</p>
                          <p className="text-xs text-slate-400 font-mono">{row.student_number}</p>
                        </td>
                        <td className="py-2.5 pr-3 text-slate-300">{row.attended}/{row.total_sessions}</td>
                        <td className="py-2.5 pr-3 text-slate-200">{row.average_percentage}%</td>
                        <td className="py-2.5">
                          <span className={`inline-flex items-center gap-1 ${row.is_exam_eligible ? 'badge-success' : 'badge-danger'}`}>
                            {row.is_exam_eligible
                              ? <><CheckCircleIcon className="w-3.5 h-3.5" /> Eligible</>
                              : <><ExclamationCircleIcon className="w-3.5 h-3.5" /> Ineligible</>}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </aside>
        </div>
      )}

      {/* Student Eligibility Drill-Down Drawer */}
      {studentDrawer && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/50" onClick={() => setStudentDrawer(null)}>
          <aside
            className="w-full max-w-2xl bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5"
            onClick={e => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-label="Student attendance drill-down"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <UserIcon className="w-5 h-5 text-primary-400" />
                  {studentDrawer.student.full_name}
                </h2>
                <p className="text-xs text-slate-400 font-mono mt-0.5">{studentDrawer.student.student_id}</p>
              </div>
              <button type="button" onClick={() => setStudentDrawer(null)} className="text-slate-400 hover:text-white" aria-label="Close">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>
            {studentDrawer.loading ? (
              <LoadingSpinner className="h-32" />
            ) : studentDrawer.rows.length === 0 ? (
              <p className="text-sm text-slate-500 py-6 text-center">No attendance records for this student yet.</p>
            ) : (
              <>
                <div className="h-56 w-full bg-slate-950/50 rounded-lg p-3 border border-slate-800">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={studentDrawer.rows}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="course_code" stroke="#94a3b8" fontSize={12} />
                      <YAxis stroke="#94a3b8" domain={[0, 100]} unit="%" fontSize={12} />
                      <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: 8 }} />
                      <Bar dataKey="average_percentage" name="Attendance %" fill="#38bdf8" radius={[4, 4, 0, 0]}>
                        {studentDrawer.rows.map((r) => (
                          <Cell key={r.course_code} fill={r.is_exam_eligible ? '#22c55e' : '#f43f5e'} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-slate-400 text-left border-b border-slate-800">
                      <th className="pb-2 pr-3">Course</th>
                      <th className="pb-2 pr-3">Attended</th>
                      <th className="pb-2 pr-3">Avg %</th>
                      <th className="pb-2">Eligibility</th>
                    </tr>
                  </thead>
                  <tbody>
                    {studentDrawer.rows.map(r => (
                      <tr key={r.course_id} className="border-b border-slate-800/60">
                        <td className="py-2.5 pr-3">
                          <p className="text-white">{r.course_code}</p>
                          <p className="text-xs text-slate-400">{r.course_title}</p>
                        </td>
                        <td className="py-2.5 pr-3 text-slate-300">{r.attended}/{r.total_sessions}</td>
                        <td className="py-2.5 pr-3 text-slate-200">{r.average_percentage}%</td>
                        <td className="py-2.5">
                          <span className={r.is_exam_eligible ? 'badge-success' : 'badge-danger'}>
                            {r.is_exam_eligible ? 'Eligible' : 'Ineligible'} (≥{r.eligibility_threshold}%)
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                </div>
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
