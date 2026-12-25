import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  BuildingOfficeIcon, PlusIcon, NoSymbolIcon, ArrowPathIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';

export default function PlatformInstitutionsPanel() {
  const [institutions, setInstitutions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: '', code: '', contact_email: '' });
  const [statusModal, setStatusModal] = useState(null); // { inst, status, reason }
  const [updatingStatus, setUpdatingStatus] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await api.get('/institutions/');
      const d = r.data?.data || r.data || {};
      setInstitutions(d.results || (Array.isArray(d) ? d : []));
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Failed to load institutions'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreating(true);
    try {
      const r = await api.post('/institutions/', form);
      const created = r.data?.data || r.data;
      setInstitutions(prev => [created, ...prev]);
      setForm({ name: '', code: '', contact_email: '' });
      toast.success('Institution created');
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Creation failed'));
    } finally {
      setCreating(false);
    }
  };

  const handleStatusUpdate = async (e) => {
    e.preventDefault();
    if (!statusModal) return;
    if ((statusModal.reason || '').trim().length < 5) {
      toast.error('An audit reason (min 5 characters) is required.');
      return;
    }
    setUpdatingStatus(true);
    try {
      const r = await api.post(`/platform/institutions/${statusModal.inst.id}/status/`, {
        status: statusModal.status,
        reason: statusModal.reason.trim(),
      });
      const updated = r.data?.data || r.data;
      setInstitutions(prev => prev.map(i => (i.id === updated.id ? { ...i, status: updated.status } : i)));
      toast.success(`Institution status set to ${updated.status}`);
      setStatusModal(null);
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Status update failed'));
    } finally {
      setUpdatingStatus(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5 flex items-center gap-3 text-xs text-slate-300">
        <NoSymbolIcon className="w-4 h-4 text-primary-400 shrink-0" />
        <span>
          <strong className="text-white">No silent impersonation:</strong> Tenant administration uses explicit, audited lifecycle controls — never silent assumption of tenant user accounts.
        </span>
        <button type="button" onClick={load} className="btn-secondary text-xs ml-auto flex items-center gap-1">
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      <div className="card">
        <h3 className="font-semibold text-white mb-4 flex items-center gap-2">
          <PlusIcon className="w-5 h-5 text-primary-400" /> Add Institution
        </h3>
        <form onSubmit={handleCreate} className="flex flex-wrap gap-3 items-end">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Name</label>
            <input
              value={form.name}
              onChange={e => setForm(p => ({ ...p, name: e.target.value }))}
              required
              className="input"
              placeholder="University of Example"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Code</label>
            <input
              value={form.code}
              onChange={e => setForm(p => ({ ...p, code: e.target.value }))}
              required
              className="input w-28"
              placeholder="UOEX"
              maxLength={16}
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Contact Email</label>
            <input
              type="email"
              value={form.contact_email}
              onChange={e => setForm(p => ({ ...p, contact_email: e.target.value }))}
              className="input"
              placeholder="admin@uni.edu"
            />
          </div>
          <button type="submit" disabled={creating} className="btn-primary text-sm">
            {creating ? 'Creating…' : 'Create Institution'}
          </button>
        </form>
      </div>

      <div className="space-y-3">
        {institutions.map(inst => (
          <div key={inst.id} className="card flex flex-wrap items-center gap-4">
            <BuildingOfficeIcon className="w-6 h-6 text-primary-400 flex-shrink-0" />
            <div className="flex-1 min-w-0">
              <p className="font-medium text-white">{inst.name}</p>
              <p className="text-xs text-slate-400">{inst.code} · {inst.contact_email || 'No email'}</p>
            </div>
            <span className={`badge-${['active', 'trial_active', 'trial'].includes(inst.status) ? 'success' : ['suspended', 'rejected'].includes(inst.status) ? 'danger' : 'warning'}`}>
              {inst.status}
            </span>
            <button
              type="button"
              onClick={() => setStatusModal({ inst, status: inst.status === 'active' ? 'suspended' : 'active', reason: '' })}
              className="btn-secondary text-xs"
            >
              Change Status
            </button>
          </div>
        ))}
        {institutions.length === 0 && (
          <p className="text-sm text-slate-500 text-center py-8">No institutions found.</p>
        )}
      </div>

      {statusModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={() => setStatusModal(null)}>
          <form
            onSubmit={handleStatusUpdate}
            className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-xl p-6 space-y-4"
            onClick={e => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-label="Update institution lifecycle status"
          >
            <h3 className="text-lg font-semibold text-white">Update Status — {statusModal.inst.name}</h3>
            <div>
              <label className="block text-xs text-slate-400 mb-1">New lifecycle status</label>
              <select
                value={statusModal.status}
                onChange={e => setStatusModal(p => ({ ...p, status: e.target.value }))}
                className="input text-sm"
              >
                <option value="active">Active</option>
                <option value="trial_active">Trial Active</option>
                <option value="suspended">Suspended</option>
                <option value="archived">Archived</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Audit reason (min 5 characters, required)</label>
              <textarea
                value={statusModal.reason}
                onChange={e => setStatusModal(p => ({ ...p, reason: e.target.value }))}
                className="input text-sm min-h-[72px]"
                placeholder="Explain why this lifecycle change is being made…"
                required
              />
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setStatusModal(null)} className="btn-secondary text-sm">Cancel</button>
              <button type="submit" disabled={updatingStatus} className="btn-primary text-sm">
                {updatingStatus ? 'Updating…' : 'Save Status (Audited)'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
