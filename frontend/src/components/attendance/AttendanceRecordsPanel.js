import React, { useCallback, useEffect, useState } from 'react';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  ArrowPathIcon, PencilSquareIcon, MagnifyingGlassIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { hasPermission } from '../../utils/roleRoutes';

/**
 * Attendance records list with a manual-override drawer (Stage 2-F).
 *
 * Backend contract: POST /attendance/records/{id}/override/
 *   { new_status: 'present' | 'late' | 'absent' | 'left_early',
 *     reason: '<at least 5 characters>' }
 * Every override is recorded in AttendanceOverride history + audit log.
 */

export const OVERRIDE_STATUSES = [
  { value: 'present', label: 'Present' },
  { value: 'late', label: 'Late' },
  { value: 'absent', label: 'Absent' },
  { value: 'left_early', label: 'Left early' },
];

const STATUS_BADGE = {
  present: 'badge-success',
  late: 'badge-warning',
  absent: 'badge-danger',
  left_early: 'badge-info',
  pending_verification: 'badge-warning',
};

function prettyStatus(s) {
  if (!s) return '—';
  return s.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function errorMessage(err, fallback) {
  const data = err?.response?.data;
  return data?.error?.message || data?.detail || fallback;
}

export default function AttendanceRecordsPanel({ sessionId = null, title = 'Attendance Records' }) {
  const { user } = useSelector((s) => s.auth);
  const canOverride = user?.role !== 'technical_operator' && hasPermission(user, 'can_override_attendance');
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [statusFilter, setStatusFilter] = useState('');
  const [search, setSearch] = useState('');

  const [selected, setSelected] = useState(null);
  const [newStatus, setNewStatus] = useState('');
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);

  const loadRecords = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const params = {};
      if (sessionId) params.session = sessionId;
      if (statusFilter) params.status = statusFilter;
      const r = await api.get('/attendance/records/', { params });
      setRecords(r.data.data?.results || r.data.data || []);
    } catch (err) {
      setLoadError(errorMessage(err, 'Failed to load attendance records'));
    } finally {
      setLoading(false);
    }
  }, [sessionId, statusFilter]);

  useEffect(() => { loadRecords(); }, [loadRecords]);

  const openOverride = (record) => {
    setSelected(record);
    // Pre-select a sensible different status so the user cannot confirm a no-op.
    setNewStatus(record.status === 'present' ? 'late' : 'present');
    setReason('');
  };

  const closeOverride = () => {
    if (saving) return;
    setSelected(null);
  };

  const submitOverride = async () => {
    if (!selected || saving) return;
    if (reason.trim().length < 5) {
      toast.error('Please give a reason (at least 5 characters)');
      return;
    }
    setSaving(true);
    try {
      const r = await api.post(`/attendance/records/${selected.id}/override/`, {
        new_status: newStatus,
        reason: reason.trim(),
      });
      const updated = r.data.data;
      setRecords(prev => prev.map(rec => (rec.id === updated.id ? updated : rec)));
      const receiptNote = updated.receipt?.receipt_number
        ? ` · Receipt v${updated.receipt.version} (${updated.receipt.receipt_number})`
        : '';
      toast.success(`Status changed to ${prettyStatus(updated.status)}${receiptNote}`);
      setSelected(null);
    } catch (err) {
      toast.error(errorMessage(err, 'Override failed'));
    } finally {
      setSaving(false);
    }
  };

  const visible = records.filter(rec => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    const name = rec.student_detail?.full_name || '';
    const sid = rec.student_detail?.student_id || '';
    return name.toLowerCase().includes(q) || sid.toLowerCase().includes(q);
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="font-semibold text-white flex-1">{title}</h3>
        <div className="relative">
          <MagnifyingGlassIcon className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={e => setSearch(e.target.value)}
            placeholder="Search student…"
            className="input pl-9 py-1.5 text-sm w-56"
            aria-label="Search attendance records by student"
          />
        </div>
        <select
          value={statusFilter}
          onChange={e => setStatusFilter(e.target.value)}
          className="input py-1.5 text-sm w-44"
          aria-label="Filter by status"
        >
          <option value="">All statuses</option>
          {OVERRIDE_STATUSES.map(s => (
            <option key={s.value} value={s.value}>{s.label}</option>
          ))}
          <option value="pending_verification">Pending verification</option>
        </select>
        <button type="button" onClick={loadRecords}
          className="btn-secondary text-xs flex items-center gap-1.5">
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      {loadError && (
        <div className="card border border-red-500/40 text-red-300 text-sm" role="alert">
          {loadError}
        </div>
      )}

      {loading ? <LoadingSpinner className="h-32" /> : visible.length === 0 ? (
        <div className="card text-center py-10 text-slate-500 text-sm">No attendance records</div>
      ) : (
        <div className="card p-0 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-slate-400 text-left border-b border-slate-800">
                <th className="px-4 py-3">Student</th>
                <th className="px-4 py-3">Course / Session</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Attended</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {visible.map(rec => (
                <tr key={rec.id} className="border-b border-slate-800/50 last:border-0">
                  <td className="px-4 py-3">
                    <p className="text-white font-medium">
                      {rec.student_detail?.full_name || '—'}
                    </p>
                    <p className="text-xs text-slate-400">{rec.student_detail?.student_id}</p>
                  </td>
                  <td className="px-4 py-3 text-slate-300">
                    {rec.course_detail?.course_code || '—'}
                    <p className="text-xs text-slate-500">{rec.course_detail?.course_title}</p>
                  </td>
                  <td className="px-4 py-3">
                    <span className={STATUS_BADGE[rec.status] || 'badge-info'}>
                      {prettyStatus(rec.status)}
                    </span>
                    {rec.is_overridden && (
                      <span className="badge-warning ml-1.5" title="Manually overridden">Overridden</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-slate-400">
                    {Math.round((rec.attendance_percentage || 0) * 10) / 10}%
                  </td>
                  <td className="px-4 py-3 text-right">
                    {canOverride ? (
                      <button type="button" onClick={() => openOverride(rec)}
                        className="btn-secondary text-xs inline-flex items-center gap-1.5">
                        <PencilSquareIcon className="w-3.5 h-3.5" /> Override
                      </button>
                    ) : (
                      <span className="text-xs text-slate-500">Read-only</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Override drawer */}
      {selected && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60"
          role="dialog" aria-modal="true" aria-label="Override attendance record">
          <div className="w-full max-w-md bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5">
            <div className="flex items-start justify-between">
              <div>
                <h2 className="text-lg font-semibold text-white">Override attendance</h2>
                <p className="text-xs text-slate-400 mt-1">
                  {selected.course_detail?.course_code} · {selected.course_detail?.course_title}
                </p>
              </div>
              <button type="button" onClick={closeOverride}
                className="text-slate-400 hover:text-white text-sm">Close</button>
            </div>

            <div className="bg-slate-800/60 rounded-lg p-4 space-y-1">
              <p className="text-sm font-medium text-white">
                {selected.student_detail?.full_name || 'Student'}
              </p>
              <p className="text-xs text-slate-400">{selected.student_detail?.student_id}</p>
              <p className="text-xs text-slate-400 mt-2">
                Current status:{' '}
                <span className="text-white font-medium">{prettyStatus(selected.status)}</span>
                {selected.is_overridden && ' (already overridden)'}
              </p>
            </div>

            <div>
              <label className="label" htmlFor="override-status">New status</label>
              <select
                id="override-status"
                value={newStatus}
                onChange={e => setNewStatus(e.target.value)}
                className="input"
              >
                {OVERRIDE_STATUSES.map(s => (
                  <option key={s.value} value={s.value}>{s.label}</option>
                ))}
              </select>
            </div>

            <div>
              <label className="label" htmlFor="override-reason">
                Reason <span className="text-red-400">*</span>
              </label>
              <textarea
                id="override-reason"
                rows={3}
                value={reason}
                onChange={e => setReason(e.target.value)}
                maxLength={1000}
                className="input"
                placeholder="Why is this change being made? (recorded in the audit log)"
              />
              <p className="text-xs text-slate-500 mt-1">
                {reason.trim().length < 5
                  ? 'At least 5 characters required'
                  : 'Will be recorded with your name in the audit log'}
              </p>
            </div>

            <div className="flex gap-3">
              <button type="button" onClick={closeOverride} disabled={saving}
                className="btn-secondary flex-1">Cancel</button>
              <button
                type="button"
                onClick={submitOverride}
                disabled={saving || reason.trim().length < 5}
                className="btn-primary flex-1 flex items-center justify-center gap-2 disabled:opacity-60"
              >
                {saving && (
                  <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                )}
                {saving ? 'Saving…' : 'Confirm override'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
