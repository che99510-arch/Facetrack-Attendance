import React, { useEffect, useState } from 'react';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

export default function AdminCourses() {
  const [courses, setCourses] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get('/courses/').then(r => setCourses(r.data.data?.results || [])).finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-white">Courses</h1>
      {loading ? <LoadingSpinner className="h-48" /> : (
        <div className="card p-0 overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800">
                {['Code', 'Title', 'Department', 'Credits', 'Registered', 'Status'].map(h => (
                  <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {courses.map(c => (
                <tr key={c.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                  <td className="px-4 py-3 font-mono text-white">{c.course_code}</td>
                  <td className="px-4 py-3 text-slate-300">{c.course_title}</td>
                  <td className="px-4 py-3 text-slate-400">{c.department || '—'}</td>
                  <td className="px-4 py-3 text-slate-400">{c.credits}</td>
                  <td className="px-4 py-3 text-slate-300">{c.registered_count}</td>
                  <td className="px-4 py-3">
                    {c.is_active ? <span className="badge-success">Active</span> : <span className="badge-danger">Inactive</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
