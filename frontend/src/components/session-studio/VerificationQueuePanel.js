import React, { useState } from 'react';
import {
  CheckCircleIcon, XCircleIcon, UserIcon, ShieldExclamationIcon,
} from '@heroicons/react/24/outline';
import ConfidenceBadge from '../common/ConfidenceBadge';

/**
 * Phase 4 — Inline Verification Queue inside /sessions/:id.
 *
 * Supports both:
 *  - Pending low-confidence AttendanceObservations (POST /attendance/observations/{id}/verify/)
 *  - Pending verification AttendanceRecords (POST /attendance/{id}/approve/ & /reject/ + approve-all)
 *
 * Strictly gated by `canVerify` (never permits technical_operator or users
 * without `can_verify_attendance`).
 */
export default function VerificationQueuePanel({
  pendingObservations = [],
  pendingRecords = [],
  canVerify = false,
  isTechOperator = false,
  onVerifyObservation,
  onApproveRecord,
  onRejectRecord,
  onBulkApproveAll,
}) {
  const [busyId, setBusyId] = useState(null);

  const totalCount = pendingObservations.length + pendingRecords.length;

  if (!canVerify || isTechOperator) {
    return (
      <div className="card space-y-2" data-testid="verification-queue-panel">
        <h3 className="font-semibold text-white flex items-center gap-2">
          <ShieldExclamationIcon className="w-5 h-5 text-slate-400" />
          Inline Verification Queue ({totalCount})
        </h3>
        <p className="text-xs text-slate-400" data-testid="grading-restricted-notice">
          {isTechOperator
            ? 'Technical operators cannot verify, grade, or override attendance records.'
            : 'You do not have the can_verify_attendance permission required to grade pending items.'}
        </p>
      </div>
    );
  }

  const handleObs = async (obsId, accepted) => {
    setBusyId(obsId);
    try {
      await onVerifyObservation?.(obsId, accepted);
    } finally {
      setBusyId(null);
    }
  };

  const handleApprove = async (recId) => {
    setBusyId(recId);
    try {
      await onApproveRecord?.(recId);
    } finally {
      setBusyId(null);
    }
  };

  const handleReject = async (recId) => {
    setBusyId(recId);
    try {
      await onRejectRecord?.(recId);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="card space-y-4" data-testid="verification-queue-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold text-white">Inline Verification Queue ({totalCount})</h3>
          <p className="text-xs text-slate-400 mt-0.5">
            Accept or reject low-confidence detections inline without leaving the live session.
          </p>
        </div>
        {pendingRecords.length > 0 && (
          <button
            type="button"
            onClick={onBulkApproveAll}
            disabled={!!busyId}
            className="btn-secondary text-xs"
            data-testid="bulk-approve-pending-btn"
          >
            Approve All Records ({pendingRecords.length})
          </button>
        )}
      </div>

      {totalCount === 0 ? (
        <p className="text-sm text-slate-500 py-3 text-center" data-testid="verification-queue-empty">
          No pending low-confidence observations or records in this session.
        </p>
      ) : (
        <div className="space-y-4">
          {/* Pending low-confidence observations */}
          {pendingObservations.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-medium text-slate-400 uppercase tracking-wider">
                Low-Confidence Observations ({pendingObservations.length})
              </p>
              {pendingObservations.map((obs) => (
                <div
                  key={obs.id}
                  data-testid={`pending-obs-${obs.id}`}
                  className="flex flex-wrap items-center justify-between gap-3 bg-slate-800/70 border border-slate-700/60 rounded-lg px-3 py-2.5"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="w-8 h-8 rounded-full bg-slate-700 flex items-center justify-center flex-shrink-0">
                      <UserIcon className="w-4 h-4 text-slate-300" />
                    </div>
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-white truncate">
                        {obs.student_detail?.full_name || obs.student}
                      </p>
                      <p className="text-xs text-slate-400">
                        {obs.student_detail?.student_id} · {obs.observed_at ? new Date(obs.observed_at).toLocaleTimeString() : '—'}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <ConfidenceBadge score={obs.confidence_score} />
                    <button
                      type="button"
                      onClick={() => handleObs(obs.id, true)}
                      disabled={busyId === obs.id}
                      title="Accept observation"
                      aria-label={`Accept observation for ${obs.student_detail?.full_name || obs.student}`}
                      className="p-1.5 text-green-400 hover:bg-green-900/30 rounded disabled:opacity-50"
                      data-testid={`accept-obs-${obs.id}`}
                    >
                      <CheckCircleIcon className="w-5 h-5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleObs(obs.id, false)}
                      disabled={busyId === obs.id}
                      title="Reject observation"
                      aria-label={`Reject observation for ${obs.student_detail?.full_name || obs.student}`}
                      className="p-1.5 text-red-400 hover:bg-red-900/30 rounded disabled:opacity-50"
                      data-testid={`reject-obs-${obs.id}`}
                    >
                      <XCircleIcon className="w-5 h-5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Pending verification records */}
          {pendingRecords.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-medium text-slate-400 uppercase tracking-wider">
                Pending Attendance Records ({pendingRecords.length})
              </p>
              {pendingRecords.map((rec) => (
                <div
                  key={rec.id}
                  data-testid={`pending-rec-${rec.id}`}
                  className="flex flex-wrap items-center justify-between gap-3 bg-slate-800/70 border border-amber-700/40 rounded-lg px-3 py-2.5"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-white truncate">
                      {rec.student_detail?.full_name || rec.student}
                    </p>
                    <p className="text-xs text-slate-400">
                      {rec.student_detail?.student_id} · Pending Verification
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleApprove(rec.id)}
                      disabled={busyId === rec.id}
                      className="btn-secondary text-xs text-green-400 border border-green-700/50"
                      data-testid={`approve-rec-${rec.id}`}
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      onClick={() => handleReject(rec.id)}
                      disabled={busyId === rec.id}
                      className="btn-secondary text-xs text-red-400 border border-red-700/50"
                      data-testid={`reject-rec-${rec.id}`}
                    >
                      Reject
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
