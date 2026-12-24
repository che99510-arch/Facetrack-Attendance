import React, { useEffect, useRef, useState, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useDispatch, useSelector } from 'react-redux';
import Webcam from 'react-webcam';
import toast from 'react-hot-toast';
import {
  PlayIcon, StopIcon, PauseIcon, ExclamationTriangleIcon,
  CheckCircleIcon, XCircleIcon, UserIcon, ClockIcon,
} from '@heroicons/react/24/outline';
import {
  addRecognizedStudent, addUnknownFaceAlert,
  updateSessionStatus, clearSessionData, setCurrentSession
} from '../../store/slices/sessionSlice';
import { connectSessionWS, wsManager, sendFrame } from '../../services/websocket';
import api from '../../services/api';
import ConfidenceBadge from '../../components/common/ConfidenceBadge';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import AttendanceRecordsPanel from '../../components/attendance/AttendanceRecordsPanel';

const FRAME_INTERVAL_MS = 3000; // capture every 3 seconds

/**
 * Short two-tone alert chime synthesised with the Web Audio API.
 *
 * The previous implementation tried to play `/alert.mp3`, an asset that
 * never existed in public/ — every unknown-face alert silently threw.
 * Synthesising the tone removes the dependency on a binary asset and works
 * in any browser once the page has had a user gesture (the Start Session
 * click). Failures (e.g. no audio device, autoplay policy) are swallowed so
 * an alert can never break the recognition loop.
 */
let audioCtx = null;
function playAlertSound() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    if (!audioCtx) audioCtx = new Ctx();
    if (audioCtx.state === 'suspended') audioCtx.resume();
    const now = audioCtx.currentTime;
    [880, 660].forEach((freq, i) => {
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = 'sine';
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, now + i * 0.18);
      gain.gain.exponentialRampToValueAtTime(0.25, now + i * 0.18 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.18 + 0.16);
      osc.connect(gain).connect(audioCtx.destination);
      osc.start(now + i * 0.18);
      osc.stop(now + i * 0.18 + 0.17);
    });
  } catch (_) { /* audio unavailable — non-fatal */ }
}

export default function LecturerSession() {
  const { sessionId } = useParams();
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const { currentSession, recognizedStudents, unknownFaceAlerts, stats } = useSelector(s => s.session);

  const webcamRef = useRef(null);
  const frameTimerRef = useRef(null);
  const [sessionData, setSessionData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [cameraActive, setCameraActive] = useState(false);
  const [pendingApprovals, setPendingApprovals] = useState([]);
  const [extending, setExtending] = useState(false);
  const [extendCustom, setExtendCustom] = useState('');
  const [showCustomExtend, setShowCustomExtend] = useState(false);

  // Load session data
  useEffect(() => {
    api.get(`/sessions/${sessionId}/`)
      .then(r => {
        setSessionData(r.data.data);
        dispatch(setCurrentSession(r.data.data));
      })
      .catch(() => navigate('/lecturer/sessions'))
      .finally(() => setLoading(false));

    return () => {
      dispatch(clearSessionData());
      stopFrameCapture();
      wsManager.disconnect(`/ws/session/${sessionId}/`);
    };
  }, [sessionId]);

  // Connect WebSocket
  useEffect(() => {
    if (!sessionId) return;

    connectSessionWS(sessionId, {
      onMessage: handleWsMessage,
      autoReconnect: true,
    });
  }, [sessionId]);

  // Load pending approvals
  useEffect(() => {
    api.get('/attendance/pending/', { params: { session: sessionId } })
      .then(r => setPendingApprovals(r.data.data?.results || []));
  }, [sessionId]);

  const handleWsMessage = useCallback((data) => {
    switch (data.type) {
      case 'attendance_update':
        dispatch(addRecognizedStudent(data));
        if (data.requires_review) {
          setPendingApprovals(prev => [data, ...prev]);
        }
        break;
      case 'unknown_face_alert':
        dispatch(addUnknownFaceAlert(data));
        toast.error('⚠️ Unknown face detected!', { duration: 6000 });
        // Play alert sound (synthesised — no asset dependency)
        playAlertSound();
        break;
      case 'session_status_update':
        dispatch(updateSessionStatus(data));
        setSessionData(prev => prev ? { ...prev, status: data.status } : prev);
        // `session_extended` carries no end_time — refetch so the header and
        // controls show the new boundary when another operator extended it.
        if (data.event === 'session_extended') {
          api.get(`/sessions/${sessionId}/`)
            .then(r => setSessionData(r.data.data))
            .catch(() => {});
        }
        break;
      default:
        break;
    }
  }, [dispatch]);

  // Frame capture loop
  const startFrameCapture = useCallback(() => {
    if (frameTimerRef.current) return;
    frameTimerRef.current = setInterval(() => {
      if (webcamRef.current) {
        const imageSrc = webcamRef.current.getScreenshot();
        if (imageSrc) {
          // Strip data URL prefix to get raw base64
          const base64 = imageSrc.split(',')[1];
          sendFrame(sessionId, base64);
        }
      }
    }, FRAME_INTERVAL_MS);
  }, [sessionId]);

  const stopFrameCapture = useCallback(() => {
    if (frameTimerRef.current) {
      clearInterval(frameTimerRef.current);
      frameTimerRef.current = null;
    }
  }, []);

  const handleStartSession = async () => {
    try {
      const r = await api.post(`/sessions/${sessionId}/start/`);
      setSessionData(r.data.data);
      setCameraActive(true);
      startFrameCapture();
      toast.success('Session started — recognition active');
    } catch (e) {
      toast.error(e.response?.data?.error?.message || 'Failed to start session');
    }
  };

  const handleStopSession = async () => {
    stopFrameCapture();
    setCameraActive(false);
    try {
      const r = await api.post(`/sessions/${sessionId}/stop/`);
      setSessionData(r.data.data);
      toast.success('Session stopped');
    } catch {
      toast.error('Failed to stop session');
    }
  };

  const handleApprove = async (recordId) => {
    try {
      await api.post(`/attendance/${recordId}/approve/`);
      setPendingApprovals(prev => prev.filter(r => r.id !== recordId));
      toast.success('Attendance approved');
    } catch {
      toast.error('Approval failed');
    }
  };

  const handleReject = async (recordId) => {
    try {
      await api.post(`/attendance/${recordId}/reject/`);
      setPendingApprovals(prev => prev.filter(r => r.id !== recordId));
      toast.success('Attendance rejected');
    } catch {
      toast.error('Rejection failed');
    }
  };

  const handleBulkApprove = async () => {
    try {
      const r = await api.post(`/attendance/sessions/${sessionId}/approve-all/`);
      setPendingApprovals([]);
      toast.success(`${r.data.data.approved_count} records approved`);
    } catch {
      toast.error('Bulk approval failed');
    }
  };

  /**
   * POST /sessions/<id>/extend/ expects an absolute ISO `end_time` that is
   * later than the current end (or the scheduled end / start when unset).
   * The UI offers +15 / +30 / custom minutes and computes the timestamp from
   * the latest known boundary, never from the browser clock.
   */
  const handleExtendSession = async (minutes) => {
    const mins = Number(minutes);
    if (!Number.isFinite(mins) || mins <= 0) {
      toast.error('Enter a number of minutes greater than 0');
      return;
    }
    const baseRaw = sessionData?.end_time
      || sessionData?.scheduled_end_time
      || sessionData?.start_time;
    const base = new Date(baseRaw);
    if (Number.isNaN(base.getTime())) {
      toast.error('Cannot determine the current end time for this session');
      return;
    }
    const newEnd = new Date(base.getTime() + mins * 60 * 1000);

    setExtending(true);
    try {
      const r = await api.post(`/sessions/${sessionId}/extend/`, {
        end_time: newEnd.toISOString(),
      });
      const updated = r.data.data || {};
      setSessionData(prev => (prev ? { ...prev, ...updated } : updated));
      dispatch(setCurrentSession(updated));
      toast.success(`Session extended by ${mins} min — now ends ${new Date(updated.end_time || newEnd).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`);
      setExtendCustom('');
      setShowCustomExtend(false);
    } catch (e) {
      const status = e?.response?.status;
      const body = e?.response?.data;
      const detail = body?.error?.details?.detail
        || (typeof body?.detail === 'string' ? body.detail : null)
        || body?.error?.message
        || body?.error?.details?.non_field_errors?.[0];
      if (status === 403) {
        toast.error('You do not have permission to extend this session.');
      } else if (status === 404) {
        toast.error(detail || 'Session not found or no longer extendable.');
      } else if (status === 409) {
        toast.error(detail || 'Session state changed — refresh and try again.');
      } else if (status === 400) {
        toast.error(detail || 'This session cannot be extended by that amount.');
      } else {
        toast.error(detail || 'Failed to extend session');
      }
    } finally {
      setExtending(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  const isActive = sessionData?.status === 'active';
  const isClosed = ['closed', 'approved', 'cancelled'].includes(sessionData?.status);
  // Backend SessionExtendView accepts only scheduled/active sessions.
  const canExtend = sessionData?.status === 'active' || sessionData?.status === 'scheduled';
  const currentEnd = sessionData?.end_time
    || sessionData?.scheduled_end_time
    || null;
  const fmtEnd = (value) => {
    if (!value) return '—';
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString([], {
      hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short',
    });
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">
            {sessionData?.course_detail?.course_code} — Live Session
          </h1>
          <p className="text-slate-400 text-sm mt-1">
            {sessionData?.course_detail?.course_title} · {sessionData?.session_date}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {isActive && (
            <span className="flex items-center gap-1.5 text-green-400 text-sm font-medium">
              <span className="w-2 h-2 bg-green-400 rounded-full live-pulse" />
              LIVE
            </span>
          )}
          <span className={`badge-${isActive ? 'success' : isClosed ? 'info' : 'warning'}`}>
            {sessionData?.status?.replace('_', ' ').toUpperCase()}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">

        {/* Left: Camera + Controls */}
        <div className="xl:col-span-2 space-y-4">

          {/* Camera feed */}
          <div className="card p-0 overflow-hidden">
            <div className="bg-black aspect-video flex items-center justify-center relative">
              {cameraActive ? (
                <Webcam
                  ref={webcamRef}
                  audio={false}
                  screenshotFormat="image/jpeg"
                  screenshotQuality={0.8}
                  videoConstraints={{ width: 640, height: 480, facingMode: 'user' }}
                  className="w-full h-full object-cover"
                />
              ) : (
                <div className="text-center text-slate-500">
                  <svg className="w-16 h-16 mx-auto mb-3 opacity-30" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1}
                      d="M15 10l4.553-2.069A1 1 0 0121 8.82v6.36a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z" />
                  </svg>
                  <p className="text-sm">Camera inactive</p>
                </div>
              )}

              {/* Unknown face alert overlay */}
              {unknownFaceAlerts.length > 0 && (
                <div className="absolute top-3 right-3 bg-red-900/90 border border-red-500
                                rounded-lg px-3 py-2 flex items-center gap-2">
                  <ExclamationTriangleIcon className="w-4 h-4 text-red-400" />
                  <span className="text-red-300 text-xs font-medium">
                    {unknownFaceAlerts.length} unknown face{unknownFaceAlerts.length > 1 ? 's' : ''}
                  </span>
                </div>
              )}
            </div>

            {/* Session controls */}
            <div className="p-4 border-t border-slate-800 space-y-3">
              <div className="flex flex-wrap items-center gap-3">
                {!isActive && !isClosed && (
                  <button onClick={handleStartSession} className="btn-primary flex items-center gap-2">
                    <PlayIcon className="w-4 h-4" /> Start Session
                  </button>
                )}
                {isActive && (
                  <button onClick={handleStopSession} className="btn-danger flex items-center gap-2">
                    <StopIcon className="w-4 h-4" /> Stop Session
                  </button>
                )}
                {isClosed && pendingApprovals.length > 0 && (
                  <button onClick={handleBulkApprove} className="btn-primary flex items-center gap-2">
                    <CheckCircleIcon className="w-4 h-4" /> Approve All ({pendingApprovals.length})
                  </button>
                )}

                {/* Scheduled end time + extension count */}
                <div className="ml-auto flex items-center gap-2 text-xs text-slate-400">
                  <ClockIcon className="w-4 h-4 text-slate-500" />
                  <span>
                    Ends <span className="text-slate-200 font-medium">{fmtEnd(currentEnd)}</span>
                  </span>
                  {sessionData?.extension_count > 0 && (
                    <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300">
                      extended ×{sessionData.extension_count}
                    </span>
                  )}
                </div>
              </div>

              {/* Extend session — POST /sessions/<id>/extend/ with an absolute end_time */}
              {canExtend && (
                <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-slate-800/70">
                  <span className="text-xs text-slate-500 mr-1">Extend session:</span>
                  {[15, 30].map(mins => (
                    <button
                      key={mins}
                      type="button"
                      onClick={() => handleExtendSession(mins)}
                      disabled={extending}
                      className="btn-secondary text-xs px-3 py-1.5 disabled:opacity-50"
                    >
                      +{mins} min
                    </button>
                  ))}
                  {!showCustomExtend ? (
                    <button
                      type="button"
                      onClick={() => setShowCustomExtend(true)}
                      disabled={extending}
                      className="text-xs text-primary-400 hover:text-primary-300 px-2 disabled:opacity-50"
                    >
                      Custom…
                    </button>
                  ) : (
                    <span className="inline-flex items-center gap-1.5">
                      <input
                        type="number"
                        min="1"
                        max="600"
                        value={extendCustom}
                        onChange={e => setExtendCustom(e.target.value)}
                        placeholder="min"
                        aria-label="Custom minutes to extend"
                        className="input text-xs w-20 py-1"
                        onKeyDown={e => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            handleExtendSession(extendCustom);
                          }
                        }}
                      />
                      <button
                        type="button"
                        onClick={() => handleExtendSession(extendCustom)}
                        disabled={extending || !extendCustom}
                        className="btn-primary text-xs px-3 py-1.5 disabled:opacity-50"
                      >
                        {extending ? 'Extending…' : 'Apply'}
                      </button>
                      <button
                        type="button"
                        onClick={() => { setShowCustomExtend(false); setExtendCustom(''); }}
                        disabled={extending}
                        className="text-xs text-slate-500 hover:text-slate-300 px-1 disabled:opacity-50"
                      >
                        Cancel
                      </button>
                    </span>
                  )}
                  {extending && (
                    <span className="text-xs text-slate-400 ml-1">Updating end time…</span>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Stats bar */}
          <div className="grid grid-cols-4 gap-3">
            {[
              { label: 'Recognized', value: stats.recognized, color: 'text-green-400' },
              { label: 'Pending', value: stats.pending, color: 'text-yellow-400' },
              { label: 'Approved', value: stats.approved, color: 'text-blue-400' },
              { label: 'Unknown', value: stats.unknown, color: 'text-red-400' },
            ].map(s => (
              <div key={s.label} className="card text-center py-3">
                <p className={`text-2xl font-bold ${s.color}`}>{s.value}</p>
                <p className="text-xs text-slate-400 mt-1">{s.label}</p>
              </div>
            ))}
          </div>

          {/* Pending approvals */}
          {pendingApprovals.length > 0 && (
            <div className="card">
              <div className="flex items-center justify-between mb-4">
                <h3 className="font-semibold text-white">Pending Approvals</h3>
                <button onClick={handleBulkApprove} className="btn-primary text-xs">
                  Approve All
                </button>
              </div>
              <div className="space-y-2 max-h-64 overflow-y-auto">
                {pendingApprovals.map(record => (
                  <div key={record.id}
                    className="flex items-center justify-between bg-slate-800 rounded-lg px-3 py-2">
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 bg-slate-700 rounded-full flex items-center justify-center">
                        <UserIcon className="w-4 h-4 text-slate-400" />
                      </div>
                      <div>
                        <p className="text-sm font-medium text-white">
                          {record.student_name || record.student_detail?.full_name}
                        </p>
                        <p className="text-xs text-slate-400">
                          {record.student_number || record.student_detail?.student_id}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <ConfidenceBadge score={record.confidence || record.confidence_score} />
                      <button onClick={() => handleApprove(record.id)}
                        className="p-1.5 text-green-400 hover:bg-green-900/30 rounded transition-colors"
                        title="Approve">
                        <CheckCircleIcon className="w-5 h-5" />
                      </button>
                      <button onClick={() => handleReject(record.id)}
                        className="p-1.5 text-red-400 hover:bg-red-900/30 rounded transition-colors"
                        title="Reject">
                        <XCircleIcon className="w-5 h-5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Right: Recognized students + Unknown alerts */}
        <div className="space-y-4">

          {/* Recognized students */}
          <div className="card">
            <h3 className="font-semibold text-white mb-3">
              Recognized ({recognizedStudents.length})
            </h3>
            <div className="space-y-2 max-h-80 overflow-y-auto">
              {recognizedStudents.length === 0 ? (
                <p className="text-slate-500 text-sm text-center py-4">
                  No students recognized yet
                </p>
              ) : recognizedStudents.map((s, i) => (
                <div key={i} className="flex items-center gap-3 bg-slate-800 rounded-lg px-3 py-2">
                  <div className="w-8 h-8 bg-green-900/50 rounded-full flex items-center justify-center">
                    <UserIcon className="w-4 h-4 text-green-400" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-white truncate">{s.student_name}</p>
                    <p className="text-xs text-slate-400">{s.student_number}</p>
                  </div>
                  <ConfidenceBadge score={s.confidence} />
                </div>
              ))}
            </div>
          </div>

          {/* Unknown face alerts */}
          {unknownFaceAlerts.length > 0 && (
            <div className="card border-red-900/50">
              <h3 className="font-semibold text-red-400 mb-3 flex items-center gap-2">
                <ExclamationTriangleIcon className="w-5 h-5" />
                Unknown Faces ({unknownFaceAlerts.length})
              </h3>
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {unknownFaceAlerts.map(alert => (
                  <div key={alert.id}
                    className="bg-red-900/20 border border-red-900/50 rounded-lg px-3 py-2">
                    <p className="text-xs text-red-300">
                      Detected at {new Date(alert.timestamp).toLocaleTimeString()}
                    </p>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Confidence: {Math.round((alert.confidence || 0) * 100)}%
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Attendance records + manual override (Stage 2-F) */}
      <div className="card">
        <AttendanceRecordsPanel sessionId={sessionId} title="Session Attendance Records" />
      </div>
    </div>
  );
}
