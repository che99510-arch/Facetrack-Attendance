import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useSelector } from 'react-redux';
import Webcam from 'react-webcam';
import toast from 'react-hot-toast';
import { ArrowLeftIcon, ArrowPathIcon } from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import { connectSessionWS, wsManager, sendFrame } from '../../services/websocket';
import { playAlertTone, isAlertMuted as getInitialMuteState, setAlertMuted } from '../../utils/alertAudio';
import { computeServerOffsetMs, computeTimerSnapshot } from '../../utils/serverTimer';
import { hasPermission } from '../../utils/roleRoutes';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import { WorkspaceError } from '../../components/common/WorkspaceHeader';
import SessionTimerBar from '../../components/session-studio/SessionTimerBar';
import RosterRecognitionPanel from '../../components/session-studio/RosterRecognitionPanel';
import VerificationQueuePanel from '../../components/session-studio/VerificationQueuePanel';
import OverrideDrawer from '../../components/session-studio/OverrideDrawer';
import ReceiptHistoryPanel from '../../components/session-studio/ReceiptHistoryPanel';

const CLOCK_RESYNC_MS = 15000;
const FRAME_INTERVAL_MS = 3000;

/**
 * /sessions/:id — Consolidated Live Session Studio (Phase 4).
 *
 * Also serves legacy /lecturer/sessions/:sessionId bookmarks cleanly.
 * Enforces authoritative server timers, +15m/+30m/custom extensions,
 * stop/finalize with Web Audio alerts (no /alert.mp3 404s), frozen
 * SessionRosterSnapshot scoping, 3-tier recognition flags, inline verification
 * queue, manual override drawer with receipt re-versioning, unknown-face review,
 * and strict exclusion of technical_operator from grading.
 */
export default function LiveSessionStudio() {
  const params = useParams();
  const sessionId = params.id || params.sessionId;
  const navigate = useNavigate();
  const { user } = useSelector((s) => s.auth);

  const isTechOperator = user?.role === 'technical_operator';
  const userCanStart = !isTechOperator && hasPermission(user, 'can_start_sessions');
  const userCanVerify = !isTechOperator && hasPermission(user, 'can_verify_attendance');
  const userCanOverride = !isTechOperator && hasPermission(user, 'can_override_attendance');

  const webcamRef = useRef(null);
  const frameTimerRef = useRef(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [session, setSession] = useState(null);
  const [clockMeta, setClockMeta] = useState(null);
  const [serverOffsetMs, setServerOffsetMs] = useState(0);
  const [clientNowMs, setClientNowMs] = useState(() => Date.now());
  const [policy, setPolicy] = useState(null);
  const [rosterSnapshot, setRosterSnapshot] = useState(null);
  const [records, setRecords] = useState([]);
  const [pendingObservations, setPendingObservations] = useState([]);
  const [pendingRecords, setPendingRecords] = useState([]);
  const [unknownFaces, setUnknownFaces] = useState([]);
  const [unenrolledFlags, setUnenrolledFlags] = useState([]);
  const [receipts, setReceipts] = useState([]);
  const [overrides, setOverrides] = useState([]);
  const [capabilities, setCapabilities] = useState({
    can_start_sessions: userCanStart,
    can_verify_attendance: userCanVerify,
    can_override_attendance: userCanOverride,
    is_tech_operator: isTechOperator,
  });

  const [liveRecognized, setLiveRecognized] = useState([]);
  const [busyAction, setBusyAction] = useState(null);
  const [overrideRecord, setOverrideRecord] = useState(null);
  const [audioMuted, setAudioMutedState] = useState(() => getInitialMuteState());
  const [cameraActive, setCameraActive] = useState(false);

  const applyClock = useCallback((clockData, sessionObj = null) => {
    const now = Date.now();
    const serverTime = clockData?.server_time || sessionObj?.server_time;
    if (serverTime) {
      setServerOffsetMs(computeServerOffsetMs(serverTime, now));
    }
    setClientNowMs(now);
    if (clockData) setClockMeta(clockData);
  }, []);

  const loadStudioState = useCallback(async ({ quiet = false } = {}) => {
    if (!sessionId) return;
    if (!quiet) setLoading(true);
    try {
      const r = await api.get(`/sessions/${sessionId}/studio-state/`);
      const d = r.data?.data || r.data;
      setSession(d.session || null);
      setPolicy(d.policy || null);
      setRosterSnapshot(d.roster_snapshot || null);
      setRecords(d.records || []);
      setPendingObservations(d.pending_observations || []);
      setPendingRecords(d.pending_records || []);
      setUnknownFaces(d.unknown_faces || []);
      setUnenrolledFlags(d.unenrolled_flags || []);
      setReceipts(d.receipts || []);
      setOverrides(d.overrides || []);
      if (d.capabilities) setCapabilities(d.capabilities);
      applyClock(d.clock, d.session);
      setError(null);
    } catch (err) {
      if (err?.response?.status === 403) {
        navigate('/forbidden', { replace: true });
        return;
      }
      if (err?.response?.status === 404) {
        setError('Attendance session not found.');
      } else {
        setError(extractApiErrorSync(err, 'Failed to load Live Session Studio'));
      }
    } finally {
      if (!quiet) setLoading(false);
    }
  }, [sessionId, navigate, applyClock]);

  useEffect(() => {
    loadStudioState();
  }, [loadStudioState]);

  // Authoritative 1-second display tick anchored to server offset
  useEffect(() => {
    const tick = setInterval(() => setClientNowMs(Date.now()), 1000);
    return () => clearInterval(tick);
  }, []);

  // Periodic authoritative server clock re-sync every 15 seconds
  useEffect(() => {
    if (!sessionId || !session) return undefined;
    const sync = setInterval(() => {
      api.get(`/sessions/${sessionId}/clock/`)
        .then((r) => {
          const d = r.data?.data || r.data;
          applyClock(d);
          if (d?.status && d.status !== session.status) {
            setSession((prev) => (prev ? { ...prev, status: d.status } : prev));
          }
        })
        .catch(() => {});
    }, CLOCK_RESYNC_MS);
    return () => clearInterval(sync);
  }, [sessionId, session?.status, applyClock]);

  // WebSocket live session updates (auto-reconnect)
  useEffect(() => {
    if (!sessionId) return undefined;
    const wsPath = `/ws/session/${sessionId}/`;
    connectSessionWS(sessionId, {
      autoReconnect: true,
      onMessage: (msg) => {
        if (!msg || !msg.type) return;
        if (msg.type === 'session_status_update') {
          setSession((prev) => (prev ? { ...prev, status: msg.status, extension_count: msg.extension_count ?? prev.extension_count } : prev));
          applyClock({
            status: msg.status,
            server_time: msg.server_time || msg.timestamp,
            end_time: msg.end_time,
            effective_end_time: msg.effective_end_time,
            elapsed_seconds: msg.elapsed_seconds,
            remaining_seconds: msg.remaining_seconds,
            is_expired: msg.is_expired,
            extension_count: msg.extension_count,
          });
          if (msg.event === 'session_extended') {
            toast.success('Session end time updated');
          }
        } else if (msg.type === 'attendance_update') {
          setLiveRecognized((prev) => {
            const sid = msg.student_id;
            const next = [{ ...msg }, ...prev.filter((x) => x.student_id !== sid)];
            return next.slice(0, 200);
          });
          if (msg.requires_review) {
            playAlertTone('verify');
            loadStudioState({ quiet: true });
          }
        } else if (msg.type === 'unenrolled_face_alert') {
          playAlertTone('unenrolled');
          toast(`Out-of-roster match: ${msg.student_name || 'Institution student'}`, { icon: '⚠️' });
          setUnenrolledFlags((prev) => [
            {
              id: `ws-unenrolled-${Date.now()}`,
              student: msg.student_id,
              student_detail: { full_name: msg.student_name, student_id: msg.student_number },
              confidence_score: msg.confidence,
              margin_score: msg.margin,
              recognition_status: 'unenrolled',
              frame_timestamp: msg.timestamp,
            },
            ...prev,
          ]);
        } else if (msg.type === 'unknown_face_alert') {
          playAlertTone('unknown');
          toast.error('Unknown face detected!', { duration: 5000 });
          setUnknownFaces((prev) => [
            {
              id: msg.id || msg.unknown_face_id || `ws-unknown-${Date.now()}`,
              detected_at: msg.timestamp || new Date().toISOString(),
              confidence_score: msg.confidence || 0,
              reviewed: false,
            },
            ...prev,
          ]);
        }
      },
    });

    return () => {
      wsManager.disconnect(wsPath);
    };
  }, [sessionId, applyClock, loadStudioState]);

  const stopFrameCapture = useCallback(() => {
    if (frameTimerRef.current) {
      clearInterval(frameTimerRef.current);
      frameTimerRef.current = null;
    }
  }, []);

  const toggleCamera = useCallback(() => {
    if (cameraActive) {
      stopFrameCapture();
      setCameraActive(false);
    } else {
      setCameraActive(true);
      if (!frameTimerRef.current) {
        frameTimerRef.current = setInterval(() => {
          if (webcamRef.current) {
            const shot = webcamRef.current.getScreenshot();
            if (shot) sendFrame(sessionId, shot.split(',')[1]);
          }
        }, FRAME_INTERVAL_MS);
      }
    }
  }, [cameraActive, sessionId, stopFrameCapture]);

  useEffect(() => () => stopFrameCapture(), [stopFrameCapture]);

  // ── Lifecycle actions ────────────────────────────────────────────────────

  const handleStart = async () => {
    setBusyAction('start');
    try {
      const body = session?.camera_source ? { camera_source_id: session.camera_source } : {};
      const r = await api.post(`/sessions/${sessionId}/start/`, body);
      const updated = r.data?.data || r.data;
      setSession(updated);
      applyClock(null, updated);
      playAlertTone('success');
      toast.success('Session started — frozen roster active');
      loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not start session'));
    } finally {
      setBusyAction(null);
    }
  };

  const handleExtend = async (minutes) => {
    const mins = Number(minutes);
    if (!Number.isFinite(mins) || mins <= 0 || mins > 600) {
      toast.error('Enter extension minutes between 1 and 600');
      return;
    }
    setBusyAction('extend');
    try {
      const r = await api.post(`/sessions/${sessionId}/extend/`, { minutes: mins });
      const updated = r.data?.data || r.data;
      setSession(updated);
      applyClock(null, updated);
      playAlertTone('success');
      const endLabel = updated.effective_end_time || updated.end_time;
      toast.success(
        `Extended by ${mins} min${endLabel ? ` — ends ${new Date(endLabel).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : ''}`
      );
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not extend session'));
    } finally {
      setBusyAction(null);
    }
  };

  const handlePause = async () => {
    stopFrameCapture();
    setCameraActive(false);
    setBusyAction('pause');
    try {
      const r = await api.post(`/sessions/${sessionId}/pause/`);
      const updated = r.data?.data || r.data;
      setSession(updated);
      applyClock(null, updated);
      toast.success('Session paused — recognition halted, resume anytime');
      loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not pause session'));
    } finally {
      setBusyAction(null);
    }
  };

  const handleResume = async () => {
    setBusyAction('resume');
    try {
      const r = await api.post(`/sessions/${sessionId}/resume/`);
      const updated = r.data?.data || r.data;
      setSession(updated);
      applyClock(null, updated);
      playAlertTone('success');
      toast.success('Session resumed — recognition restarted');
      loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not resume session'));
    } finally {
      setBusyAction(null);
    }
  };

  const handleStop = async () => {
    stopFrameCapture();
    setCameraActive(false);
    setBusyAction('stop');
    try {
      const r = await api.post(`/sessions/${sessionId}/stop/`);
      const updated = r.data?.data || r.data;
      setSession(updated);
      applyClock(null, updated);
      toast.success('Session stopped — ready to finalize');
      loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not stop session'));
    } finally {
      setBusyAction(null);
    }
  };

  const handleFinalize = async () => {
    setBusyAction('finalize');
    try {
      const r = await api.post(`/attendance/sessions/${sessionId}/finalize/`);
      const d = r.data?.data || r.data;
      playAlertTone('success');
      const rcpt = d?.receipt?.receipt_number ? ` · Receipt ${d.receipt.receipt_number}` : '';
      toast.success(`Finalized: ${d.records_created} created, ${d.records_updated} updated${rcpt}`);
      await loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not finalize session'));
    } finally {
      setBusyAction(null);
    }
  };

  const handleStopAndFinalize = async () => {
    stopFrameCapture();
    setCameraActive(false);
    setBusyAction('stop_finalize');
    try {
      await api.post(`/sessions/${sessionId}/stop/`);
      const r = await api.post(`/attendance/sessions/${sessionId}/finalize/`);
      const d = r.data?.data || r.data;
      playAlertTone('success');
      const rcpt = d?.receipt?.receipt_number ? ` · Receipt ${d.receipt.receipt_number}` : '';
      toast.success(`Session stopped & finalized (${d.records_created} records${rcpt})`);
      await loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Stop & finalize failed'));
    } finally {
      setBusyAction(null);
    }
  };

  // ── Inline verification & unknown-face & override actions ────────────────

  const handleVerifyObservation = async (obsId, accepted) => {
    try {
      await api.post(`/attendance/observations/${obsId}/verify/`, { accepted });
      setPendingObservations((prev) => prev.filter((o) => o.id !== obsId));
      toast.success(accepted ? 'Observation accepted' : 'Observation rejected');
      loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Observation verification failed'));
    }
  };

  const handleApproveRecord = async (recId) => {
    try {
      await api.post(`/attendance/${recId}/approve/`);
      toast.success('Attendance record approved');
      loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Approval failed'));
    }
  };

  const handleRejectRecord = async (recId) => {
    try {
      await api.post(`/attendance/${recId}/reject/`, { reason: 'Rejected during live session review' });
      toast.success('Attendance record rejected');
      loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Rejection failed'));
    }
  };

  const handleBulkApproveAll = async () => {
    try {
      const r = await api.post(`/attendance/sessions/${sessionId}/approve-all/`);
      toast.success(`${r.data?.data?.approved_count ?? 0} pending record(s) approved`);
      loadStudioState({ quiet: true });
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Bulk approval failed'));
    }
  };

  const handleReviewUnknownFace = async (faceId, payload) => {
    try {
      const r = await api.post(`/recognition/unknown-faces/${faceId}/review/`, payload);
      const updated = r.data?.data || r.data;
      setUnknownFaces((prev) => prev.map((f) => (f.id === faceId ? { ...f, ...updated } : f)));
      toast.success(`Unknown face marked ${updated.review_action || payload.action}`);
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Unknown-face review failed'));
    }
  };

  const handleSubmitOverride = async (recordId, payload) => {
    const r = await api.post(`/attendance/records/${recordId}/override/`, payload);
    const updated = r.data?.data || r.data;
    setRecords((prev) => prev.map((rec) => (rec.id === updated.id ? updated : rec)));
    toast.success(`Overridden to ${updated.status}`);
    // Refresh receipt chain & override trail
    loadStudioState({ quiet: true });
    return updated;
  };

  const handleToggleMute = () => {
    const next = !audioMuted;
    setAlertMuted(next);
    setAudioMutedState(next);
    if (!next) playAlertTone('verify', { force: true });
  };

  const clockSnapshot = useMemo(
    () => computeTimerSnapshot(session, clockMeta, serverOffsetMs, clientNowMs),
    [session, clockMeta, serverOffsetMs, clientNowMs]
  );

  if (loading) return <LoadingSpinner className="h-64" />;
  if (error) return <WorkspaceError message={error} onRetry={() => loadStudioState()} />;
  if (!session) return null;

  const effectiveCanStart = !isTechOperator && capabilities.can_start_sessions;
  const effectiveCanVerify = !isTechOperator && capabilities.can_verify_attendance;
  const effectiveCanOverride = !isTechOperator && capabilities.can_override_attendance;

  return (
    <div className="space-y-6" data-testid="live-session-studio">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <Link
              to="/app/sessions"
              className="text-xs text-slate-400 hover:text-white inline-flex items-center gap-1"
            >
              <ArrowLeftIcon className="w-3.5 h-3.5" /> Back to Sessions
            </Link>
            <span className="text-slate-600">/</span>
            <span className="text-xs font-mono text-slate-400">ID: {session.id}</span>
          </div>
          <h1 className="text-2xl font-bold text-white">
            {session.course_detail?.course_code || 'Session'} — Live Session Studio
          </h1>
          <p className="text-slate-400 text-sm mt-1">
            {session.course_detail?.course_title || ''} · {session.session_date}
            {session.classroom_detail?.code ? ` · Room ${session.classroom_detail.code}` : ''}
            {session.lecturer_detail?.full_name ? ` · ${session.lecturer_detail.full_name}` : ''}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => loadStudioState()}
            className="btn-secondary text-xs flex items-center gap-1.5"
            data-testid="refresh-studio-btn"
          >
            <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>
      </div>

      {/* Authoritative Server Timer + Lifecycle Controls + Web Audio Alerts */}
      <SessionTimerBar
        session={session}
        clockSnapshot={clockSnapshot}
        serverOffsetMs={serverOffsetMs}
        rosterSnapshot={rosterSnapshot}
        canStart={effectiveCanStart}
        audioMuted={audioMuted}
        onToggleMute={handleToggleMute}
        onStart={handleStart}
        onExtend={handleExtend}
        onPause={handlePause}
        onResume={handleResume}
        onStop={handleStop}
        onStopAndFinalize={handleStopAndFinalize}
        onFinalize={handleFinalize}
        busyAction={busyAction}
      />

      {/* Policy strip */}
      {policy && (
        <div className="rounded-lg border border-slate-800 bg-slate-900/50 px-4 py-2.5 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-slate-400">
          <span>
            <strong className="text-slate-200">Policy ({policy.name}):</strong>{' '}
            Grace {policy.grace_period_minutes}m · Late {policy.late_threshold_minutes}m · Early departure {policy.early_departure_minutes}m
          </span>
          <span>
            Thresholds: auto &gt;={policy.high_confidence_threshold} · verify &gt;={policy.low_confidence_threshold} · margin &gt;={policy.match_margin_threshold}
          </span>
          <span>
            Dedup {policy.dedup_window_seconds}s · Interval gap {policy.absence_gap_seconds}s
          </span>
        </div>
      )}

      {/* Main Studio Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Left 7 cols: Frozen Roster + Tier 2 Unenrolled + Tier 3 Unknown Faces */}
        <div className="xl:col-span-7">
          <RosterRecognitionPanel
            rosterSnapshot={rosterSnapshot}
            records={records}
            liveRecognized={liveRecognized}
            unknownFaces={unknownFaces}
            unenrolledFlags={unenrolledFlags}
            canVerify={effectiveCanVerify}
            canOverride={effectiveCanOverride}
            isTechOperator={isTechOperator}
            onOpenOverride={(rec) => setOverrideRecord(rec)}
            onReviewUnknownFace={handleReviewUnknownFace}
            cameraActive={cameraActive}
            onToggleCamera={toggleCamera}
            webcamNode={(
              <Webcam
                ref={webcamRef}
                audio={false}
                screenshotFormat="image/jpeg"
                videoConstraints={{ width: 640, height: 480, facingMode: 'user' }}
                className="w-full h-full object-cover"
              />
            )}
          />
        </div>

        {/* Right 5 cols: Inline Verification Queue + Versioned Receipts & Audit Trail */}
        <div className="xl:col-span-5 space-y-6">
          <VerificationQueuePanel
            pendingObservations={pendingObservations}
            pendingRecords={pendingRecords}
            canVerify={effectiveCanVerify}
            isTechOperator={isTechOperator}
            onVerifyObservation={handleVerifyObservation}
            onApproveRecord={handleApproveRecord}
            onRejectRecord={handleRejectRecord}
            onBulkApproveAll={handleBulkApproveAll}
          />

          <ReceiptHistoryPanel
            receipts={receipts}
            overrides={overrides}
          />
        </div>
      </div>

      {/* Manual Override Drawer (POST /attendance/records/{id}/override/) */}
      {overrideRecord && effectiveCanOverride && (
        <OverrideDrawer
          record={overrideRecord}
          onClose={() => setOverrideRecord(null)}
          onSubmit={handleSubmitOverride}
        />
      )}
    </div>
  );
}
