import React, { useCallback, useEffect, useState } from 'react';
import { useSelector } from 'react-redux';
import { SparklesIcon, ArrowPathIcon } from '@heroicons/react/24/outline';
import toast from 'react-hot-toast';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceEmpty, WorkspaceError } from '../common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';

const FIELD_HELP = {
  grace_period_minutes: 'Students arriving within this window are still marked PRESENT.',
  late_threshold_minutes: 'Students arriving after this many minutes are marked LATE.',
  early_departure_minutes: 'Students leaving before this many minutes prior to end are LEFT EARLY.',
  absence_gap_seconds: 'Seconds of non-detection that closes a presence interval.',
  min_presence_ratio: 'Minimum fraction of session time (0-1) required to count as present.',
  min_eligibility_percent: 'Cumulative attendance percentage required for exam eligibility.',
  high_confidence_threshold: 'Recognition confidence >= this -> auto-accepted (0-1).',
  low_confidence_threshold: 'Recognition confidence between this and high -> pending verification.',
};

const POLICY_NUMBERS = [
  { label: 'Grace period (minutes)', field: 'grace_period_minutes', step: 1, def: 10 },
  { label: 'Late threshold (minutes)', field: 'late_threshold_minutes', step: 1, def: 15 },
  { label: 'Early departure (minutes)', field: 'early_departure_minutes', step: 1, def: 10 },
  { label: 'Absence gap (seconds)', field: 'absence_gap_seconds', step: 1, def: 120 },
  { label: 'Min presence ratio (0-1)', field: 'min_presence_ratio', step: 0.05, def: 0.75 },
  { label: 'Min eligibility %', field: 'min_eligibility_percent', step: 1, def: 75 },
  { label: 'High confidence threshold', field: 'high_confidence_threshold', step: 0.01, def: 0.5 },
  { label: 'Low confidence threshold', field: 'low_confidence_threshold', step: 0.01, def: 0.35 },
];

const DEFAULT_DRAFT = {
  name: 'Default Policy',
  grace_period_minutes: 10,
  late_threshold_minutes: 15,
  early_departure_minutes: 10,
  absence_gap_seconds: 120,
  min_presence_ratio: 0.75,
  min_eligibility_percent: 75,
  high_confidence_threshold: 0.5,
  low_confidence_threshold: 0.35,
};

function statusBadgeClass(st) {
  switch (st) {
    case 'present': return 'badge-success';
    case 'late': return 'badge-warning';
    case 'pending_verification': return 'badge-info';
    case 'left_early': return 'badge-warning';
    default: return 'badge-danger';
  }
}

/**
 * Phase 3 — Attendance Policies + Live Sample-Session Policy Preview.
 */
export default function PoliciesPreviewPanel({ onDataChanged }) {
  const { user } = useSelector((s) => s.auth);
  const canManage = hasPermission(user, 'can_manage_staff');

  const [policies, setPolicies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);

  // Live sample-session preview state
  const [sessionDuration, setSessionDuration] = useState(60);
  const [preview, setPreview] = useState(null);
  const [previewLoading, setPreviewLoading] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    api.get('/attendance/policies/')
      .then((r) => {
        const list = r.data?.data?.results || r.data?.results || [];
        setPolicies(list);
        if (list.length > 0 && !editing) {
          setEditing({ ...list[0] });
        } else if (list.length === 0 && !editing) {
          setEditing({ ...DEFAULT_DRAFT });
        }
        setError(null);
      })
      .catch((err) => setError(extractApiErrorSync(err, 'Failed to load attendance policies')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  const runPreview = useCallback((draft, duration) => {
    if (!draft) return;
    setPreviewLoading(true);
    api.post('/attendance/policies/preview/', {
      policy: {
        grace_period_minutes: Number(draft.grace_period_minutes ?? 10),
        late_threshold_minutes: Number(draft.late_threshold_minutes ?? 15),
        early_departure_minutes: Number(draft.early_departure_minutes ?? 10),
        absence_gap_seconds: Number(draft.absence_gap_seconds ?? 120),
        min_presence_ratio: Number(draft.min_presence_ratio ?? 0.75),
        min_eligibility_percent: Number(draft.min_eligibility_percent ?? 75),
        high_confidence_threshold: Number(draft.high_confidence_threshold ?? 0.5),
        low_confidence_threshold: Number(draft.low_confidence_threshold ?? 0.35),
      },
      session_duration_minutes: Number(duration || 60),
    })
      .then((r) => setPreview(r.data?.data || r.data))
      .catch(() => {})
      .finally(() => setPreviewLoading(false));
  }, []);

  // Live debounced preview whenever draft policy or sample session duration changes
  useEffect(() => {
    if (!editing) return undefined;
    const timer = setTimeout(() => runPreview(editing, sessionDuration), 180);
    return () => clearTimeout(timer);
  }, [editing, sessionDuration, runPreview]);

  const handleSave = async () => {
    if (!editing) return;
    setSaving(true);
    try {
      const payload = { ...editing };
      if (!payload.course) payload.course = null;
      const r = editing.id
        ? await api.patch(`/attendance/policies/${editing.id}/`, payload)
        : await api.post('/attendance/policies/', payload);
      const saved = r.data?.data || r.data;
      setPolicies((prev) => (editing.id ? prev.map((p) => (p.id === editing.id ? saved : p)) : [...prev, saved]));
      setEditing({ ...saved });
      toast.success('Attendance policy saved');
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not save attendance policy'));
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} onRetry={load} />;

  return (
    <div className="space-y-6" data-testid="policies-preview-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-white">Attendance Policies &amp; Live Sample-Session Preview</h2>
          <p className="text-sm text-slate-400">
            Adjust thresholds on the left and inspect real-time evaluation across sample student scenarios on the right before saving.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            onClick={() => setEditing({ ...DEFAULT_DRAFT, name: 'New Policy' })}
            className="btn-primary text-sm"
          >
            + New Policy
          </button>
        )}
      </div>

      {/* Policy list */}
      {policies.length > 0 ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {policies.map((p) => {
            const isSelected = editing?.id === p.id;
            return (
              <div
                key={p.id}
                className={`card flex items-center justify-between gap-3 cursor-pointer transition-colors ${
                  isSelected ? 'border-primary-500 bg-primary-500/5' : 'hover:border-slate-700'
                }`}
                onClick={() => setEditing({ ...p })}
              >
                <div>
                  <p className="font-medium text-white text-sm">
                    {p.name}
                    {p.course && <span className="text-xs text-primary-400 ml-2">(Course override)</span>}
                  </p>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Grace {p.grace_period_minutes}m · Late {p.late_threshold_minutes}m · Min presence{' '}
                    {Math.round((p.min_presence_ratio || 0) * 100)}% · Eligibility {p.min_eligibility_percent}%
                  </p>
                </div>
                <button
                  type="button"
                  onClick={(e) => { e.stopPropagation(); setEditing({ ...p }); }}
                  className="btn-secondary text-xs"
                >
                  Edit &amp; Preview
                </button>
              </div>
            );
          })}
        </div>
      ) : (
        <WorkspaceEmpty
          title="No saved policies yet — previewing default draft below"
          description="Adjust the thresholds and save to activate Step 5 of your setup."
        />
      )}

      {/* Split Editor + Live Sample-Session Preview */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Left: Policy Editor */}
        {editing && (
          <div className="xl:col-span-6 card border border-primary-700/60 space-y-4" data-testid="policy-editor-card">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-semibold text-white">
                {editing.id ? `Edit Policy: ${editing.name}` : 'Draft Policy'}
              </h3>
              {canManage && (
                <button
                  type="button"
                  onClick={handleSave}
                  disabled={saving}
                  className="btn-primary text-sm"
                  data-testid="save-policy-btn"
                >
                  {saving ? 'Saving...' : 'Save Policy'}
                </button>
              )}
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="policy-name">Policy name</label>
              <input
                id="policy-name"
                type="text"
                className="input text-sm w-full"
                value={editing.name ?? ''}
                onChange={(e) => setEditing((prev) => ({ ...prev, name: e.target.value }))}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {POLICY_NUMBERS.map((f) => (
                <div key={f.field}>
                  <label className="block text-xs text-slate-300 mb-1" htmlFor={`policy-${f.field}`}>
                    {f.label}
                  </label>
                  <input
                    id={`policy-${f.field}`}
                    type="number"
                    step={f.step}
                    className="input text-sm w-full"
                    value={editing[f.field] ?? ''}
                    onChange={(e) => setEditing((prev) => ({
                      ...prev,
                      [f.field]: e.target.value === '' ? '' : parseFloat(e.target.value),
                    }))}
                  />
                  {FIELD_HELP[f.field] && (
                    <p className="text-[11px] text-slate-500 mt-0.5">{FIELD_HELP[f.field]}</p>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Right: Live Sample-Session Policy Preview */}
        <div className="xl:col-span-6 card space-y-4" data-testid="live-policy-preview">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <SparklesIcon className="w-5 h-5 text-primary-400" />
              <h3 className="font-semibold text-white">Live Sample-Session Policy Preview</h3>
            </div>
            <div className="flex items-center gap-2">
              <label className="text-xs text-slate-400" htmlFor="preview-duration">Sample session</label>
              <select
                id="preview-duration"
                aria-label="Sample session duration"
                className="input text-xs py-1 w-28"
                value={sessionDuration}
                onChange={(e) => setSessionDuration(Number(e.target.value))}
              >
                <option value={45}>45 minutes</option>
                <option value={60}>60 minutes</option>
                <option value={90}>90 minutes</option>
                <option value={120}>120 minutes</option>
              </select>
              <button
                type="button"
                onClick={() => runPreview(editing, sessionDuration)}
                disabled={previewLoading}
                className="btn-secondary text-xs flex items-center gap-1"
              >
                <ArrowPathIcon className={`w-3.5 h-3.5 ${previewLoading ? 'animate-spin' : ''}`} />
                Refresh
              </button>
            </div>
          </div>

          {previewLoading && !preview ? (
            <LoadingSpinner className="h-32" />
          ) : preview ? (
            <div className="space-y-4">
              {/* Computed Boundaries */}
              {preview.boundaries && (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs bg-slate-950/70 border border-slate-800 rounded-lg p-3">
                  <div>
                    <span className="text-slate-500 block">Present window</span>
                    <span className="text-white font-medium">{preview.boundaries.present_window}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Min attended time</span>
                    <span className="text-white font-medium">
                      {preview.boundaries.min_attended_minutes_required} / {preview.session_duration_minutes} min
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Left early cutoff</span>
                    <span className="text-white font-medium">Before min {preview.boundaries.left_early_if_leaves_before_minute}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Auto-accept similarity</span>
                    <span className="text-green-400 font-medium">&gt;= {preview.boundaries.auto_accept_at}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Verify queue band</span>
                    <span className="text-amber-300 font-medium">
                      {preview.boundaries.verification_band?.[0]}–{preview.boundaries.verification_band?.[1]}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Unknown / Exam min</span>
                    <span className="text-slate-200 font-medium">
                      &lt; {preview.boundaries.unknown_below} / {preview.boundaries.exam_eligibility_min_percent}%
                    </span>
                  </div>
                </div>
              )}

              {/* Sample Student Scenarios */}
              <div className="space-y-2">
                {(preview.samples || []).map((s) => (
                  <div
                    key={s.id}
                    data-testid={`preview-sample-${s.id}`}
                    data-status={s.attendance_status}
                    className="rounded-lg border border-slate-800 bg-slate-950/50 p-3 flex flex-wrap items-start justify-between gap-2"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-medium text-white text-sm">{s.label}</span>
                        <span className={statusBadgeClass(s.attendance_status)}>
                          {String(s.attendance_status || '').replace(/_/g, ' ').toUpperCase()}
                        </span>
                        <span className="text-xs text-slate-400">
                          {s.attended_minutes}/{s.eligible_minutes}m ({s.attendance_percentage}%)
                        </span>
                        <span className={s.eligibility_status === 'eligible' ? 'text-[11px] text-green-400' : 'text-[11px] text-amber-300'}>
                          {s.cumulative_percent}% ({s.eligibility_status === 'eligible' ? 'Exam eligible' : 'At risk'})
                        </span>
                      </div>
                      <p className="text-xs text-slate-400 mt-1">{(s.reasons || []).join(' · ')}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-500">Adjust any policy threshold to see live sample-session results.</p>
          )}
        </div>
      </div>
    </div>
  );
}
