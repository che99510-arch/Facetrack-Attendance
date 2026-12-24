import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  ExclamationTriangleIcon, ShieldCheckIcon,
  DocumentTextIcon, ClockIcon, TrashIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

/**
 * Admin data-protection page (Phase C7).
 *
 *  - DPA acknowledgement status + acknowledge button
 *  - Retention period configuration (attendance / inactive student data)
 *  - Deletion receipts list
 *  - Students needing re-consent (older policy version)
 */
export default function AdminDataProtection() {
  const [loading, setLoading] = useState(true);
  const [dpa, setDpa] = useState(null);
  const [retention, setRetention] = useState({
    media_retention_days: 7,
    attendance_retention_days: 0,
    student_data_retention_days: 0,
    reenrollment_period_days: 365,
  });
  const [receipts, setReceipts] = useState([]);
  const [reconsent, setReconsent] = useState([]);
  const [saving, setSaving] = useState(false);
  const [acking, setAcking] = useState(false);

  const load = () => {
    setLoading(true);
    Promise.all([
      api.get('/embeddings/dpa/').then(r => r.data.data).catch(() => null),
      api.get('/embeddings/retention/').then(r => r.data.data).catch(() => null),
      api.get('/embeddings/deletion-receipts/').then(r => r.data.data).catch(() => []),
      api.get('/embeddings/consent/reconsent-needed/').then(r => r.data.data).catch(() => null),
    ]).then(([dpaData, retData, receiptData, reconData]) => {
      if (dpaData) setDpa(dpaData);
      if (retData) setRetention(retData);
      setReceipts(Array.isArray(receiptData) ? receiptData : (receiptData?.results || []));
      if (reconData) setReconsent(reconData.students || []);
    }).finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const handleAcknowledge = async () => {
    setAcking(true);
    try {
      await api.post('/embeddings/dpa/acknowledge/', { version: dpa?.version });
      toast.success('DPA acknowledged');
      load();
    } catch (e) {
      toast.error(e.response?.data?.error?.detail || 'Could not acknowledge DPA');
    } finally {
      setAcking(false);
    }
  };

  const handleSaveRetention = async () => {
    setSaving(true);
    try {
      const r = await api.put('/embeddings/retention/', retention);
      setRetention(r.data.data);
      toast.success('Retention settings saved');
    } catch (e) {
      toast.error(e.response?.data?.error?.detail || 'Save failed');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  const field = (key, label, help) => (
    <div className="flex items-center justify-between gap-4 py-3 border-b border-slate-800 last:border-0">
      <div>
        <p className="text-sm font-medium text-white">{label}</p>
        <p className="text-xs text-slate-400 mt-0.5">{help}</p>
      </div>
      <input
        type="number"
        min="0"
        value={retention[key]}
        onChange={e => setRetention({ ...retention, [key]: e.target.value })}
        className="input w-28 text-right"
      />
    </div>
  );

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-2xl font-bold text-white">Data Protection</h1>
        <p className="text-slate-400 text-sm mt-1">
          Consent policy, DPA acknowledgement, retention and deletion receipts.
        </p>
      </div>

      {/* DPA */}
      <div className="card space-y-3">
        <div className="flex items-center gap-2">
          <DocumentTextIcon className="w-5 h-5 text-primary-400" />
          <h2 className="font-semibold text-white">Data Processing Agreement</h2>
          {dpa?.is_current
            ? <span className="ml-auto text-xs px-2 py-0.5 rounded bg-green-500/20 text-green-400">Acknowledged</span>
            : <span className="ml-auto text-xs px-2 py-0.5 rounded bg-amber-500/20 text-amber-400">Not acknowledged</span>}
        </div>
        {dpa && (
          <>
            <p className="text-sm text-slate-300">{dpa.summary}</p>
            <ul className="text-xs text-slate-400 list-disc pl-5 space-y-1">
              {(dpa.clauses || []).map((c, i) => <li key={i}>{c}</li>)}
            </ul>
            <div className="flex items-center gap-3">
              <span className="text-xs text-slate-500">Version {dpa.version}</span>
              {!dpa.is_current && (
                <button onClick={handleAcknowledge} disabled={acking}
                  className="btn-primary text-sm ml-auto flex items-center gap-2">
                  <ShieldCheckIcon className="w-4 h-4" />
                  {acking ? 'Acknowledging…' : 'Acknowledge DPA'}
                </button>
              )}
              {dpa.is_current && dpa.acknowledged_at && (
                <span className="text-xs text-slate-500 ml-auto">
                  Acknowledged {new Date(dpa.acknowledged_at).toLocaleString()}
                  {dpa.acknowledged_by ? ` by ${dpa.acknowledged_by}` : ''}
                </span>
              )}
            </div>
          </>
        )}
      </div>

      {/* Retention */}
      <div className="card space-y-1">
        <div className="flex items-center gap-2 mb-2">
          <ClockIcon className="w-5 h-5 text-primary-400" />
          <h2 className="font-semibold text-white">Retention periods</h2>
        </div>
        {field('attendance_retention_days', 'Attendance retention (days)',
          'Delete attendance records older than this after the session date. 0 = keep.')}
        {field('student_data_retention_days', 'Inactive student data retention (days)',
          'Erase personal data of inactive students after this many days. 0 = keep.')}
        {field('media_retention_days', 'Temporary media retention (days)',
          'Purge enrollment photos and unknown-face snapshots after this many days.')}
        {field('reenrollment_period_days', 'Re-enrollment reminder period (days)',
          'Ask students to re-enroll when their template is older than this. 0 = off.')}
        <div className="pt-3">
          <button onClick={handleSaveRetention} disabled={saving}
            className="btn-primary text-sm">
            {saving ? 'Saving…' : 'Save retention settings'}
          </button>
        </div>
      </div>

      {/* Re-consent needed */}
      <div className="card space-y-2">
        <div className="flex items-center gap-2">
          <ExclamationTriangleIcon className="w-5 h-5 text-amber-400" />
          <h2 className="font-semibold text-white">Students needing re-consent</h2>
          <span className="ml-auto text-xs text-slate-400">{reconsent.length}</span>
        </div>
        {reconsent.length === 0 ? (
          <p className="text-sm text-slate-500">
            All recorded consents are against the current policy version.
          </p>
        ) : (
          <div className="divide-y divide-slate-800">
            {reconsent.slice(0, 20).map(s => (
              <div key={s.student_id} className="flex items-center justify-between py-2 text-sm">
                <span className="text-slate-300">{s.full_name} · {s.student_identifier}</span>
                <span className="text-xs text-amber-400">v{s.policy_version}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Deletion receipts */}
      <div className="card space-y-2">
        <div className="flex items-center gap-2">
          <TrashIcon className="w-5 h-5 text-primary-400" />
          <h2 className="font-semibold text-white">Deletion receipts</h2>
          <span className="ml-auto text-xs text-slate-400">{receipts.length}</span>
        </div>
        {receipts.length === 0 ? (
          <p className="text-sm text-slate-500">No data deletions recorded yet.</p>
        ) : (
          <div className="divide-y divide-slate-800">
            {receipts.map(r => (
              <div key={r.id || r.receipt_number} className="py-2 text-sm">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs text-slate-300">{r.receipt_number}</span>
                  <span className="text-xs text-slate-500">
                    {new Date(r.created_at).toLocaleString()}
                  </span>
                </div>
                <p className="text-xs text-slate-400 mt-0.5">
                  {r.student_identifier} · {r.trigger.replace(/_/g, ' ')} ·
                  {r.deleted_embeddings} template(s), {r.deleted_photos} photo(s) erased
                  {r.requested_by ? ` · by ${r.requested_by}` : ''}
                </p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
