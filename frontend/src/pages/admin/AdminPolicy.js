import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

const FIELD_HELP = {
  grace_period_minutes: 'Students arriving within this window are still marked PRESENT.',
  late_threshold_minutes: 'Students arriving after this many minutes are marked LATE.',
  early_departure_minutes: 'Students who leave this many minutes before the end are marked LEFT EARLY.',
  absence_gap_seconds: 'Seconds of non-detection that closes a presence interval.',
  min_presence_ratio: 'Minimum fraction of session time (0–1) to count as present. e.g. 0.75 = 75%',
  min_eligibility_percent: 'Cumulative attendance percentage required for exam eligibility.',
  high_confidence_threshold: 'Recognition confidence ≥ this → auto-accepted (0–1).',
  low_confidence_threshold: 'Recognition confidence between this and high → pending verification.',
};

export default function AdminPolicy() {
  const [policies, setPolicies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.get('/attendance/policies/')
      .then(r => setPolicies(r.data.data?.results || []))
      .catch(() => toast.error('Failed to load policies'))
      .finally(() => setLoading(false));
  }, []);

  const handleSave = async () => {
    setSaving(true);
    try {
      if (editing.id) {
        const r = await api.patch(`/attendance/policies/${editing.id}/`, editing);
        setPolicies(prev => prev.map(p => p.id === editing.id ? r.data.data : p));
      } else {
        const r = await api.post('/attendance/policies/', editing);
        setPolicies(prev => [...prev, r.data.data]);
      }
      setEditing(null);
      toast.success('Policy saved');
    } catch (e) {
      toast.error(e.response?.data?.error?.message || 'Save failed');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">Attendance Policies</h1>
          <p className="text-slate-400 text-sm mt-1">
            Configure institution-wide rules. All thresholds are enforced server-side.
          </p>
        </div>
        <button onClick={() => setEditing({})} className="btn-primary text-sm">
          + New Policy
        </button>
      </div>

      {policies.length === 0 && !editing && (
        <div className="card text-center py-10 text-slate-500">
          <p>No attendance policies configured.</p>
          <button onClick={() => setEditing({})} className="btn-primary text-sm mt-4">
            Create Default Policy
          </button>
        </div>
      )}

      <div className="space-y-3">
        {policies.map(p => (
          <div key={p.id} className="card flex items-center justify-between gap-4">
            <div>
              <p className="font-medium text-white">
                {p.name}
                {p.course ? <span className="text-xs text-primary-400 ml-2">(Course override)</span> : ''}
              </p>
              <p className="text-xs text-slate-400 mt-0.5">
                Grace {p.grace_period_minutes}m · Late {p.late_threshold_minutes}m ·
                Min presence {Math.round(p.min_presence_ratio * 100)}% ·
                Eligibility {p.min_eligibility_percent}%
              </p>
            </div>
            <button onClick={() => setEditing({ ...p })}
              className="btn-secondary text-xs">
              Edit
            </button>
          </div>
        ))}
      </div>

      {/* Inline editor */}
      {editing && (
        <div className="card border border-primary-700 space-y-4">
          <h3 className="font-semibold text-white">
            {editing.id ? 'Edit Policy' : 'New Policy'}
          </h3>
          <PolicyField label="Name" field="name" editing={editing} setEditing={setEditing}
            type="text" />
          {[
            { label: 'Grace period (minutes)', field: 'grace_period_minutes', type: 'number' },
            { label: 'Late threshold (minutes)', field: 'late_threshold_minutes', type: 'number' },
            { label: 'Early departure (minutes)', field: 'early_departure_minutes', type: 'number' },
            { label: 'Absence gap (seconds)', field: 'absence_gap_seconds', type: 'number' },
            { label: 'Min presence ratio (0–1)', field: 'min_presence_ratio', type: 'number', step: 0.05 },
            { label: 'Min eligibility %', field: 'min_eligibility_percent', type: 'number' },
            { label: 'High confidence threshold', field: 'high_confidence_threshold', type: 'number', step: 0.01 },
            { label: 'Low confidence threshold', field: 'low_confidence_threshold', type: 'number', step: 0.01 },
          ].map(f => (
            <PolicyField key={f.field} {...f} editing={editing} setEditing={setEditing} />
          ))}
          <div className="flex gap-3">
            <button onClick={handleSave} disabled={saving} className="btn-primary text-sm">
              {saving ? 'Saving…' : 'Save'}
            </button>
            <button onClick={() => setEditing(null)} className="btn-secondary text-sm">
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function PolicyField({ label, field, editing, setEditing, type = 'number', step }) {
  return (
    <div>
      <label className="block text-sm text-slate-300 mb-1">{label}</label>
      <input
        type={type}
        step={step}
        value={editing[field] ?? ''}
        onChange={e => setEditing(prev => ({
          ...prev,
          [field]: type === 'number' ? parseFloat(e.target.value) : e.target.value,
        }))}
        className="input w-48"
      />
      {FIELD_HELP[field] && (
        <p className="text-xs text-slate-500 mt-1">{FIELD_HELP[field]}</p>
      )}
    </div>
  );
}
