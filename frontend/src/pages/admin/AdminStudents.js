import React, { useEffect, useState } from 'react';
import { MagnifyingGlassIcon, CpuChipIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import toast from 'react-hot-toast';

export default function AdminStudents() {
  const [students, setStudents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);

  const fetchStudents = (q = '', p = 1) => {
    setLoading(true);
    api.get('/students/', { params: { search: q, page: p } })
      .then(r => {
        setStudents(r.data.data.results);
        setTotalPages(r.data.data.total_pages);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => { fetchStudents(search, page); }, [search, page]);

  const handleTrainEmbedding = async (studentId, name) => {
    try {
      await api.post(`/embeddings/train/${studentId}/`);
      toast.success(`Embedding training queued for ${name}`);
    } catch {
      toast.error('Failed to queue training');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-white">Students</h1>
        <button onClick={() => api.post('/embeddings/train/')}
          className="btn-primary flex items-center gap-2 text-sm">
          <CpuChipIcon className="w-4 h-4" /> Train All Embeddings
        </button>
      </div>

      {/* Search */}
      <div className="relative">
        <MagnifyingGlassIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-slate-400" />
        <input
          className="input pl-10"
          placeholder="Search by name, ID, or email..."
          value={search}
          onChange={e => { setSearch(e.target.value); setPage(1); }}
        />
      </div>

      {/* Table */}
      <div className="card p-0 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800">
                <th className="text-left px-4 py-3 text-slate-400 font-medium">Student ID</th>
                <th className="text-left px-4 py-3 text-slate-400 font-medium">Name</th>
                <th className="text-left px-4 py-3 text-slate-400 font-medium">Department</th>
                <th className="text-left px-4 py-3 text-slate-400 font-medium">Year</th>
                <th className="text-left px-4 py-3 text-slate-400 font-medium">Embedding</th>
                <th className="text-left px-4 py-3 text-slate-400 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={6} className="py-12"><LoadingSpinner /></td></tr>
              ) : students.length === 0 ? (
                <tr><td colSpan={6} className="text-center py-12 text-slate-500">No students found</td></tr>
              ) : students.map(s => (
                <tr key={s.id} className="border-b border-slate-800/50 hover:bg-slate-800/30 transition-colors">
                  <td className="px-4 py-3 font-mono text-slate-300">{s.student_id}</td>
                  <td className="px-4 py-3 text-white font-medium">{s.full_name}</td>
                  <td className="px-4 py-3 text-slate-400">{s.department_name || s.department || '—'}</td>
                  <td className="px-4 py-3 text-slate-400">{s.level_name || s.level || '—'}</td>
                  <td className="px-4 py-3">
                    {s.embedding_trained
                      ? <span className="badge-success">Trained</span>
                      : <span className="badge-danger">Not trained</span>}
                  </td>
                  <td className="px-4 py-3">
                    <button
                      onClick={() => handleTrainEmbedding(s.id, s.full_name)}
                      className="text-xs text-primary-400 hover:text-primary-300 transition-colors"
                    >
                      Retrain
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {totalPages > 1 && (
          <div className="flex items-center justify-between px-4 py-3 border-t border-slate-800">
            <button disabled={page === 1} onClick={() => setPage(p => p - 1)}
              className="btn-secondary text-xs disabled:opacity-40">Previous</button>
            <span className="text-slate-400 text-sm">Page {page} of {totalPages}</span>
            <button disabled={page === totalPages} onClick={() => setPage(p => p + 1)}
              className="btn-secondary text-xs disabled:opacity-40">Next</button>
          </div>
        )}
      </div>
    </div>
  );
}
