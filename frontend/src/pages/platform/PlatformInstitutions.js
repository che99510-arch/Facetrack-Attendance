import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { BuildingOfficeIcon, PlusIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

export default function PlatformInstitutions() {
  const [institutions, setInstitutions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: '', code: '', contact_email: '' });

  useEffect(() => {
    api.get('/institutions/')
      .then(r => setInstitutions(r.data.data?.results || []))
      .catch(() => toast.error('Failed to load institutions'))
      .finally(() => setLoading(false));
  }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreating(true);
    try {
      const r = await api.post('/institutions/', form);
      setInstitutions(prev => [...prev, r.data.data]);
      setForm({ name: '', code: '', contact_email: '' });
      toast.success('Institution created');
    } catch (err) {
      toast.error(err.response?.data?.error?.message || 'Creation failed');
    } finally {
      setCreating(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Institutions</h1>
        <p className="text-slate-400 text-sm mt-1">
          Manage all institutions on the platform.
        </p>
      </div>

      {/* Create form */}
      <div className="card">
        <h3 className="font-semibold text-white mb-4 flex items-center gap-2">
          <PlusIcon className="w-5 h-5" /> Add Institution
        </h3>
        <form onSubmit={handleCreate} className="flex flex-wrap gap-3 items-end">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Name</label>
            <input value={form.name} onChange={e => setForm(p => ({ ...p, name: e.target.value }))}
              required className="input" placeholder="University of Example" />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Code</label>
            <input value={form.code} onChange={e => setForm(p => ({ ...p, code: e.target.value }))}
              required className="input w-28" placeholder="UOEX" maxLength={16} />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Contact Email</label>
            <input type="email" value={form.contact_email}
              onChange={e => setForm(p => ({ ...p, contact_email: e.target.value }))}
              className="input" placeholder="admin@uni.edu" />
          </div>
          <button type="submit" disabled={creating} className="btn-primary text-sm">
            {creating ? 'Creating…' : 'Create'}
          </button>
        </form>
      </div>

      {/* Institution list */}
      <div className="space-y-3">
        {institutions.map(inst => (
          <div key={inst.id} className="card flex items-center gap-4">
            <BuildingOfficeIcon className="w-6 h-6 text-primary-400 flex-shrink-0" />
            <div className="flex-1 min-w-0">
              <p className="font-medium text-white">{inst.name}</p>
              <p className="text-xs text-slate-400">{inst.code} · {inst.contact_email || 'No email'}</p>
            </div>
            <span className={`badge-${inst.status === 'active' ? 'success' : 'warning'}`}>
              {inst.status}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
