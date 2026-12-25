import React, { useState } from 'react';
import { XMarkIcon, ShieldCheckIcon } from '@heroicons/react/24/outline';
import { OVERRIDE_STATUSES } from '../attendance/AttendanceRecordsPanel';

function prettyStatus(s) {
  if (!s) return '—';
  return String(s).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

/**
 * Phase 4 — Manual Override Drawer inside /sessions/:id.
 *
 * Calls POST /api/v1/attendance/records/{id}/override/ with required reason
 * (>= 5 chars), displays AuditLog confirmation and Receipt re-versioning details.
 */
export default function OverrideDrawer({ record, onClose, onSubmit }) {
  const [newStatus, setNewStatus] = useState(
    record?.status === 'present' ? 'late' : 'present'
  );
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [resultBanner, setResultBanner] = useState(null);
  const [errorMsg, setErrorMsg] = useState(null);

  if (!record) return null;

  const canSubmit = reason.trim().length >= 5 && !saving;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!canSubmit) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      const updated = await onSubmit(record.id, {
        new_status: newStatus,
        reason: reason.trim(),
      });
      setResultBanner({
        previousStatus: updated?.override?.previous_status || record.status,
        newStatus: updated?.override?.new_status || newStatus,
        receipt: updated?.receipt || null,
        auditLogged: updated?.audit_logged !== false,
      });
    } catch (err) {
      const d = err?.response?.data;
      setErrorMsg(d?.error?.message || d?.detail || 'Failed to apply manual override');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-[60] flex justify-end bg-black/60"
      role="dialog"
      aria-modal="true"
      aria-labelledby="override-drawer-title"
      onClick={() => { if (!saving) onClose?.(); }}
    >
      <div
        className="w-full max-w-md bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5"
        onClick={(e) => e.stopPropagation()}
        data-testid="manual-override-drawer"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="override-drawer-title" className="text-lg font-semibold text-white">
              Manual Attendance Override
            </h2>
            <p className="text-xs text-slate-400 mt-1">
              POST /attendance/records/{record.id}/override/
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            className="text-slate-400 hover:text-white"
            aria-label="Close override drawer"
          >
            <XMarkIcon className="w-5 h-5" />
          </button>
        </div>

        <div className="rounded-lg bg-slate-800/60 border border-slate-700/60 p-4 space-y-1 text-sm">
          <p className="font-medium text-white">
            {record.student_detail?.full_name || 'Student'}
          </p>
          <p className="text-xs text-slate-400">{record.student_detail?.student_id}</p>
          <p className="text-xs text-slate-400 pt-2">
            Current status:{' '}
            <span className="text-white font-medium">{prettyStatus(record.status)}</span>
            {record.is_overridden && ' (previously overridden)'}
          </p>
        </div>

        {resultBanner ? (
          <div
            className="rounded-lg border border-green-500/40 bg-green-500/10 p-4 space-y-2 text-sm"
            data-testid="override-success-banner"
          >
            <p className="font-semibold text-green-300 flex items-center gap-1.5">
              <ShieldCheckIcon className="w-4 h-4" />
              Override applied: {prettyStatus(resultBanner.previousStatus)} → {prettyStatus(resultBanner.newStatus)}
            </p>
            {resultBanner.auditLogged && (
              <p className="text-xs text-slate-300">
                AuditLog recorded (<code>ATTENDANCE_OVERRIDDEN</code> + <code>AttendanceOverride</code> preserved original status).
              </p>
            )}
            {resultBanner.receipt && (
              <p className="text-xs font-mono text-primary-300" data-testid="override-receipt-banner">
                Receipt re-versioned: v{resultBanner.receipt.version} · {resultBanner.receipt.receipt_number}
                {resultBanner.receipt.supersedes_receipt_id ? ` (supersedes previous receipt)` : ''}
              </p>
            )}
            <button type="button" onClick={onClose} className="btn-primary text-sm mt-2">
              Done
            </button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            {errorMsg && (
              <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-300" role="alert">
                {errorMsg}
              </div>
            )}

            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="studio-override-status">
                New status
              </label>
              <select
                id="studio-override-status"
                value={newStatus}
                onChange={(e) => setNewStatus(e.target.value)}
                className="input text-sm w-full"
                data-testid="override-status-select"
              >
                {OVERRIDE_STATUSES.map((st) => (
                  <option key={st.value} value={st.value}>{st.label}</option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="studio-override-reason">
                Reason <span className="text-red-400">* (required, min 5 chars)</span>
              </label>
              <textarea
                id="studio-override-reason"
                rows={3}
                maxLength={1000}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Explain why this attendance status is being overridden..."
                className="input text-sm w-full"
                data-testid="override-reason-input"
              />
              <p className="text-xs text-slate-500 mt-1">
                {reason.trim().length < 5
                  ? `${5 - reason.trim().length} more character(s) required`
                  : 'Writes AttendanceOverride + SystemAuditLog and re-versions the session receipt.'}
              </p>
            </div>

            <div className="flex gap-3 pt-2">
              <button type="button" onClick={onClose} disabled={saving} className="btn-secondary flex-1 text-sm">
                Cancel
              </button>
              <button
                type="submit"
                disabled={!canSubmit}
                className="btn-primary flex-1 text-sm disabled:opacity-50"
                data-testid="confirm-override-btn"
              >
                {saving ? 'Applying...' : 'Confirm Override'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
