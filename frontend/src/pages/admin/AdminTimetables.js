import React, { useEffect, useState } from 'react';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

export default function AdminTimetables() {
  const [timetables, setTimetables] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get('/timetables/').then(r => setTimetables(r.data.data?.results || [])).finally(() => setLoading(false));
  }, []);

  const days = ['monday','tuesday','wednesday','thursday','friday','saturday','sunday'];

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-white">Timetables</h1>
      {loading ? <LoadingSpinner className="h-48" /> : (
        <div className="card p-0 overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800">
                {['Course', 'Lecturer', 'Classroom', 'Day', 'Start', 'End', 'Status'].map(h => (
                  <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {timetables.map(t => (
                <tr key={t.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                  <td className="px-4 py-3 font-medium text-white">{t.course_detail?.course_code}</td>
                  <td className="px-4 py-3 text-slate-400">{t.lecturer_detail?.full_name}</td>
                  <td className="px-4 py-3 text-slate-400">{t.classroom}</td>
                  <td className="px-4 py-3 text-slate-300 capitalize">{t.day_of_week}</td>
                  <td className="px-4 py-3 text-slate-300">{t.start_time}</td>
                  <td className="px-4 py-3 text-slate-300">{t.end_time}</td>
                  <td className="px-4 py-3">
                    {t.is_currently_active
                      ? <span className="badge-success">Active Now</span>
                      : t.is_active
                        ? <span className="badge-info">Scheduled</span>
                        : <span className="badge-danger">Inactive</span>}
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
