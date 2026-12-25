import React, { useState } from 'react';
import {
  UserIcon, ExclamationTriangleIcon, ShieldCheckIcon, CheckCircleIcon,
  CameraIcon, EyeSlashIcon,
} from '@heroicons/react/24/outline';
import ConfidenceBadge from '../common/ConfidenceBadge';

const STATUS_BADGE = {
  present: 'badge-success',
  late: 'badge-warning',
  left_early: 'badge-warning',
  absent: 'badge-danger',
  pending_verification: 'badge-info',
};

/**
 * Phase 4 — Frozen Session Roster Snapshot, Live Attendance Records + Override Trigger,
 * Tier-2 Unenrolled Flags, and Tier-3 Unknown-Face Review inside /sessions/:id.
 */
export default function RosterRecognitionPanel({
  rosterSnapshot,
  records = [],
  liveRecognized = [],
  unknownFaces = [],
  unenrolledFlags = [],
  canVerify = false,
  canOverride = false,
  isTechOperator = false,
  onOpenOverride,
  onReviewUnknownFace,
  cameraActive = false,
  onToggleCamera,
  webcamNode = null,
}) {
  const [reviewState, setReviewState] = useState({});

  const recordByStudentId = new Map();
  records.forEach((r) => {
    if (r.student) recordByStudentId.set(r.student, r);
  });

  const liveByStudentId = new Map();
  liveRecognized.forEach((item) => {
    if (item.student_id) liveByStudentId.set(item.student_id, item);
  });

  const unreviewedUnknown = unknownFaces.filter((u) => !u.reviewed);
  const snapshots = rosterSnapshot?.results || [];

  const handleUnknownSubmit = async (faceId, action) => {
    const st = reviewState[faceId] || {};
    await onReviewUnknownFace?.(faceId, {
      action,
      student_id: action === 'matched' ? (st.studentId || null) : undefined,
      notes: st.notes || '',
    });
    setReviewState((prev) => {
      const next = { ...prev };
      delete next[faceId];
      return next;
    });
  };

  const canGradeVerify = canVerify && !isTechOperator;
  const canGradeOverride = canOverride && !isTechOperator;

  return (
    <div className="space-y-4" data-testid="roster-recognition-panel">
      {/* Live Camera Demo Preview (optional toggle) */}
      {onToggleCamera && (
        <div className="card p-0 overflow-hidden">
          <div className="px-4 py-2.5 border-b border-slate-800 flex items-center justify-between">
            <span className="text-xs font-medium text-slate-300 flex items-center gap-1.5">
              <CameraIcon className="w-4 h-4 text-primary-400" />
              Browser Demo Camera Feed (optional)
            </span>
            <button
              type="button"
              onClick={onToggleCamera}
              className="btn-secondary text-xs"
              data-testid="toggle-demo-camera-btn"
            >
              {cameraActive ? 'Pause Camera' : 'Enable Webcam Preview'}
            </button>
          </div>
          {cameraActive && webcamNode && (
            <div className="bg-black aspect-video max-h-72 flex items-center justify-center">
              {webcamNode}
            </div>
          )}
        </div>
      )}

      {/* Frozen Session Roster Snapshot + Live Attendance Records */}
      <div className="card space-y-3" data-testid="frozen-roster-panel">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-semibold text-white flex items-center gap-2">
              <ShieldCheckIcon className="w-5 h-5 text-primary-400" />
              Frozen Session Roster ({rosterSnapshot?.count ?? snapshots.length})
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              {rosterSnapshot?.frozen
                ? 'Scoped to the immutable SessionRosterSnapshot frozen at session start. Later SMS edits will not alter this grading roster.'
                : 'No frozen snapshot yet — starts automatically when session begins.'}
            </p>
          </div>
          <span className="text-xs text-slate-400">
            Records: {records.length}
          </span>
        </div>

        {snapshots.length === 0 && records.length === 0 ? (
          <p className="text-sm text-slate-500 py-4 text-center">
            No enrolled students in this session roster snapshot.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 text-left">
                  <th className="py-2 px-3">Student</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Attended</th>
                  <th className="py-2 px-3">Live Match</th>
                  <th className="py-2 px-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {(snapshots.length > 0 ? snapshots : records.map((r) => ({
                  student: r.student,
                  student_code: r.student_detail?.student_id,
                  student_name: r.student_detail?.full_name,
                }))).map((snap) => {
                  const rec = recordByStudentId.get(snap.student);
                  const live = liveByStudentId.get(snap.student);
                  const effectiveStatus = rec?.status || (live?.requires_review ? 'pending_verification' : live ? 'present' : 'pending');
                  return (
                    <tr
                      key={snap.student}
                      className="border-b border-slate-800/50 last:border-0 hover:bg-slate-800/30"
                      data-testid={`roster-row-${snap.student_code || snap.student}`}
                    >
                      <td className="py-2.5 px-3">
                        <p className="text-white font-medium">{snap.student_name}</p>
                        <p className="text-xs font-mono text-slate-400">{snap.student_code}</p>
                      </td>
                      <td className="py-2.5 px-3">
                        <span className={STATUS_BADGE[effectiveStatus] || 'badge-info'}>
                          {String(effectiveStatus).replace(/_/g, ' ')}
                        </span>
                        {rec?.is_overridden && (
                          <span className="badge-warning ml-1.5">Overridden</span>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-slate-300">
                        {rec ? `${Math.round((rec.attendance_percentage || 0) * 10) / 10}%` : '—'}
                      </td>
                      <td className="py-2.5 px-3">
                        {live ? <ConfidenceBadge score={live.confidence} /> : <span className="text-xs text-slate-500">—</span>}
                      </td>
                      <td className="py-2.5 px-3 text-right">
                        {rec && canGradeOverride && (
                          <button
                            type="button"
                            onClick={() => onOpenOverride?.(rec)}
                            className="btn-secondary text-xs"
                            data-testid={`override-btn-${snap.student_code || rec.id}`}
                          >
                            Override
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Tier 2 — Unenrolled / Out-of-Roster Flags */}
      <div
        className="card border-amber-800/40 space-y-3"
        data-testid="unenrolled-flags-panel"
      >
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-semibold text-amber-300 flex items-center gap-2">
            <EyeSlashIcon className="w-5 h-5" />
            Tier 2 — Unenrolled / Out-of-Roster Flags ({unenrolledFlags.length})
          </h3>
          <span className="text-xs text-slate-400">
            Recognised in institution, NOT in frozen roster (excluded from grading)
          </span>
        </div>
        {unenrolledFlags.length === 0 ? (
          <p className="text-xs text-slate-500">No out-of-roster institution matches flagged.</p>
        ) : (
          <div className="space-y-2 max-h-56 overflow-y-auto">
            {unenrolledFlags.map((flag) => (
              <div
                key={flag.id}
                className="rounded-lg border border-amber-800/40 bg-amber-950/20 px-3 py-2 flex flex-wrap items-center justify-between gap-2"
              >
                <div>
                  <p className="text-sm text-white font-medium">
                    {flag.student_detail?.full_name || 'Institution student'}
                    <span className="ml-2 badge-warning">Unenrolled</span>
                  </p>
                  <p className="text-xs text-slate-400">
                    {flag.student_detail?.student_id} · {flag.frame_timestamp ? new Date(flag.frame_timestamp).toLocaleTimeString() : '—'}
                    {flag.margin_score != null && ` · margin ${flag.margin_score}`}
                  </p>
                </div>
                <ConfidenceBadge score={flag.confidence_score} />
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Tier 3 — Unknown Faces + Inline Review (POST /recognition/unknown-faces/{id}/review/) */}
      <div className="card border-red-900/40 space-y-3" data-testid="unknown-faces-review-panel">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-semibold text-red-400 flex items-center gap-2">
            <ExclamationTriangleIcon className="w-5 h-5" />
            Tier 3 — Unknown Faces ({unreviewedUnknown.length} unreviewed / {unknownFaces.length} total)
          </h3>
        </div>

        {unknownFaces.length === 0 ? (
          <p className="text-xs text-slate-500">No unknown faces detected in this session.</p>
        ) : (
          <div className="space-y-2.5 max-h-80 overflow-y-auto">
            {unknownFaces.map((face) => {
              const st = reviewState[face.id] || {};
              return (
                <div
                  key={face.id}
                  data-testid={`unknown-face-${face.id}`}
                  data-reviewed={face.reviewed ? 'true' : 'false'}
                  className={`rounded-lg border p-3 space-y-2 ${
                    face.reviewed
                      ? 'border-slate-800 bg-slate-900/60'
                      : 'border-red-900/60 bg-red-950/20'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <UserIcon className="w-4 h-4 text-red-400" />
                      <div>
                        <p className="text-xs text-slate-200 font-medium">
                          Detected {face.detected_at ? new Date(face.detected_at).toLocaleTimeString() : '—'}
                        </p>
                        <p className="text-[11px] text-slate-400">
                          Confidence: {Math.round((face.confidence_score || 0) * 100)}%
                          {face.reviewed && ` · Reviewed: ${face.review_action}`}
                        </p>
                      </div>
                    </div>
                    {face.reviewed ? (
                      <span className="badge-success inline-flex items-center gap-1">
                        <CheckCircleIcon className="w-3.5 h-3.5" />
                        {face.review_action}
                      </span>
                    ) : (
                      <span className="badge-danger">Needs Review</span>
                    )}
                  </div>

                  {!face.reviewed && canGradeVerify && (
                    <div className="pt-2 border-t border-slate-800/80 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <select
                          aria-label="Optional student to match unknown face"
                          className="input text-xs py-1 flex-1 min-w-[160px]"
                          value={st.studentId || ''}
                          onChange={(e) => setReviewState((p) => ({
                            ...p,
                            [face.id]: { ...p[face.id], studentId: e.target.value },
                          }))}
                        >
                          <option value="">Match to student (optional)...</option>
                          {snapshots.map((s) => (
                            <option key={s.student} value={s.student}>
                              {s.student_code} — {s.student_name}
                            </option>
                          ))}
                        </select>
                        <input
                          type="text"
                          placeholder="Review note (optional)"
                          aria-label="Unknown face review notes"
                          className="input text-xs py-1 flex-1 min-w-[150px]"
                          value={st.notes || ''}
                          onChange={(e) => setReviewState((p) => ({
                            ...p,
                            [face.id]: { ...p[face.id], notes: e.target.value },
                          }))}
                        />
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => handleUnknownSubmit(face.id, 'confirmed')}
                          className="btn-secondary text-xs"
                          data-testid={`confirm-unknown-${face.id}`}
                        >
                          Confirm Unknown
                        </button>
                        <button
                          type="button"
                          onClick={() => handleUnknownSubmit(face.id, 'rejected')}
                          className="btn-secondary text-xs"
                          data-testid={`reject-unknown-${face.id}`}
                        >
                          False Positive
                        </button>
                        <button
                          type="button"
                          disabled={!st.studentId}
                          onClick={() => handleUnknownSubmit(face.id, 'matched')}
                          className="btn-primary text-xs disabled:opacity-40"
                          data-testid={`match-unknown-${face.id}`}
                        >
                          Match Student
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
