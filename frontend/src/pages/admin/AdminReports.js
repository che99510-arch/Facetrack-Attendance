import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { ChartBarIcon, ArrowDownTrayIcon, ArrowPathIcon } from '@heroicons/react/24/outline';
import api, { downloadFile, extractApiError, extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

function unwrapList(data) {
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.results)) return data.results;
  if (Array.isArray(data?.data?.results)) return data.data.results;
  if (Array.isArray(data?.data)) return data.data;
  return [];
}

export default function AdminReports() {
  const [analytics, setAnalytics] = useState(null);
  const [courses, setCourses] = useState([]);
  const [selectedCourse, setSelectedCourse] = useState('');
  const [courseReport, setCourseReport] = useState(null);
  const [loadingAnalytics, setLoadingAnalytics] = useState(true);
  const [loadingCourse, setLoadingCourse] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState(null);

  const loadInitial = useCallback(async () => {
    setLoadingAnalytics(true);
    setError(null);
    try {
      const [analyticsRes, coursesRes] = await Promise.allSettled([
        api.get('/reporting/analytics/'),
        api.get('/courses/', { params: { page_size: 100 } }),
      ]);
      if (analyticsRes.status === 'fulfilled') {
        const payload = analyticsRes.value.data?.data ?? analyticsRes.value.data;
        setAnalytics(payload);
      } else {
        const msg = extractApiErrorSync(analyticsRes.reason, 'Failed to load analytics');
        setError(msg);
        toast.error(msg);
      }
      if (coursesRes.status === 'fulfilled') {
        setCourses(unwrapList(coursesRes.value.data));
      } else {
        const msg = extractApiErrorSync(coursesRes.reason, 'Failed to load courses');
        setError(prev => prev || msg);
      }
    } finally {
      setLoadingAnalytics(false);
    }
  }, []);

  useEffect(() => { loadInitial(); }, [loadInitial]);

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
      const savedName = await downloadFile(
        `/reporting/courses/${selectedCourse}/export/`,
        filename
      );
      toast.success(`Downloaded ${savedName}`);
    } catch (err) {
      const msg = await extractApiError(err, 'Export failed — please try again');
      toast.error(msg);
    } finally {
      setExporting(false);
    }
  };

  if (loadingAnalytics) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Attendance Reports</h1>
          <p className="text-slate-400 text-sm mt-1">
            Institution-wide analytics and per-course attendance data.
          </p>
        </div>
        <button
          type="button"
          onClick={loadInitial}
          className="btn-secondary text-xs flex items-center gap-1.5"
        >
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      {error && (
        <div className="card border border-red-500/40 text-red-300 flex items-center justify-between gap-3" role="alert">
          <span className="text-sm">{error}</span>
          <button type="button" onClick={loadInitial} className="btn-secondary text-xs shrink-0">
            Retry
          </button>
        </div>
      )}

      {/* Institution analytics */}
      {analytics && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[
            { label: 'Students', value: analytics.total_students },
            { label: 'Courses', value: analytics.total_courses },
            { label: 'Finalized Sessions', value: analytics.finalized_sessions },
            { label: 'Avg Attendance', value: `${analytics.platform_avg_attendance_pct ?? 0}%` },
          ].map(s => (
            <div key={s.label} className="card text-center">
              <p className="text-2xl font-bold text-primary-400">{s.value ?? '—'}</p>
              <p className="text-xs text-slate-400 mt-1">{s.label}</p>
            </div>
          ))}
        </div>
      )}

      {/* Course report */}
      <div className="card space-y-4">
        <div className="flex items-center gap-4">
          <ChartBarIcon className="w-5 h-5 text-primary-400" />
          <h3 className="font-semibold text-white flex-1">Course Report</h3>
          {selectedCourse && (
            <button
              type="button"
              onClick={handleExport}
              disabled={exporting}
              aria-busy={exporting}
              className="btn-secondary text-xs flex items-center gap-1 disabled:opacity-60"
            >
              <ArrowDownTrayIcon className="w-3 h-3" />
              {exporting ? 'Exporting…' : 'Export CSV'}
            </button>
          )}
        </div>

        <select
          value={selectedCourse}
          onChange={e => loadCourseReport(e.target.value)}
          className="input max-w-xs"
          aria-label="Select a course"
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
          courseReport.length === 0 ? (
            <p className="text-sm text-slate-500 py-6 text-center">
              No finalized attendance records found for this course yet.
            </p>
          ) : (
            <div className="overflow-x-auto mt-2">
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
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}
      </div>
    </div>
  );
}
