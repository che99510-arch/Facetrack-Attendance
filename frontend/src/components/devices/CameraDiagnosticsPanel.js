import React, { useCallback, useEffect, useState } from 'react';
import {
  WrenchScrewdriverIcon, ArrowPathIcon, VideoCameraIcon,
  ExclamationTriangleIcon, ShieldCheckIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceSection, WorkspaceError } from '../common/WorkspaceHeader';
import { HEALTH_STATES, healthMeta, errorDetail } from './CameraFleetPanel';

/**
 * Phase 5 — Fleet Diagnostics & Scoped recognition/logs/ panel inside /devices.
 *
 * Strictly read-only diagnostics (scoped server-side to caller's institution_id).
 * Never exposes grading, override, or lecturer portal actions for technical_operator.
 */
export default function CameraDiagnosticsPanel({ initialCameraId = '' }) {
  const [cameras, setCameras] = useState([]);
  const [classrooms, setClassrooms] = useState([]);
  const [selectedCamera, setSelectedCamera] = useState(initialCameraId || '');
  const [selectedClassroom, setSelectedClassroom] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [fleetDiag, setFleetDiag] = useState(null);
  const [cameraDiag, setCameraDiag] = useState(null);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (initialCameraId) setSelectedCamera(initialCameraId);
  }, [initialCameraId]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      if (selectedCamera) params.set('camera_id', selectedCamera);
      if (selectedClassroom) params.set('classroom_id', selectedClassroom);
      if (statusFilter) params.set('recognition_status', statusFilter);
      const qs = params.toString() ? `?${params.toString()}` : '';

      const logParams = new URLSearchParams();
      if (selectedCamera) logParams.set('camera_source', selectedCamera);
      if (selectedClassroom) logParams.set('classroom_id', selectedClassroom);
      if (statusFilter) logParams.set('recognition_status', statusFilter);
      const logQs = logParams.toString() ? `?${logParams.toString()}` : '';

      const [diagRes, logRes, camRes, roomRes, singleRes] = await Promise.all([
        api.get(`/cameras/diagnostics/${qs}`),
        api.get(`/recognition/logs/${logQs}`).catch(() => null),
        api.get('/cameras/').catch(() => null),
        api.get('/sessions/classrooms/').catch(() => null),
        selectedCamera ? api.get(`/cameras/${selectedCamera}/diagnostics/`).catch(() => null) : Promise.resolve(null),
      ]);

      setFleetDiag(diagRes.data.data || diagRes.data);
      setLogs(logRes ? (logRes.data.data?.results || logRes.data.data || []) : []);
      setCameras(camRes ? (camRes.data.data?.results || camRes.data.data || []) : []);
      setClassrooms(roomRes ? (roomRes.data.data?.results || roomRes.data.data || []) : []);
      setCameraDiag(singleRes ? (singleRes.data.data || singleRes.data) : null);
    } catch (e) {
      setError(errorDetail(e, 'Failed to load fleet diagnostics'));
    } finally {
      setLoading(false);
    }
  }, [selectedCamera, selectedClassroom, statusFilter]);

  useEffect(() => { load(); }, [load]);

  if (loading && !fleetDiag) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} onRetry={load} />;

  const fh = fleetDiag?.fleet_health || {};
  const mapSum = fleetDiag?.classroom_mapping_summary || {};
  const recSum = fleetDiag?.recognition_logs_summary || {};

  return (
    <div className="space-y-5" data-testid="camera-diagnostics-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm text-slate-400 flex items-center gap-1.5">
            <WrenchScrewdriverIcon className="w-4 h-4 text-primary-400" />
            Institution-scoped fleet telemetry, multi-camera deduplication diagnostics, and read-only recognition logs.
          </p>
        </div>
        <button type="button" onClick={load} className="btn-secondary text-xs flex items-center gap-1.5" data-testid="refresh-diagnostics-btn">
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      {/* Scoped Filters */}
      <div className="card py-3 px-4 flex flex-wrap items-end gap-3">
        <div>
          <label className="label text-[11px]" htmlFor="diag-cam-filter">Camera</label>
          <select id="diag-cam-filter" className="input text-xs w-48"
            value={selectedCamera} onChange={(e) => setSelectedCamera(e.target.value)}>
            <option value="">All cameras</option>
            {cameras.map((c) => (
              <option key={c.id} value={c.id}>{c.name}{c.classroom_code ? ` (${c.classroom_code})` : ''}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="label text-[11px]" htmlFor="diag-room-filter">Classroom</label>
          <select id="diag-room-filter" className="input text-xs w-44"
            value={selectedClassroom} onChange={(e) => setSelectedClassroom(e.target.value)}>
            <option value="">All classrooms</option>
            {classrooms.map((r) => (
              <option key={r.id} value={r.id}>{r.code}{r.name ? ` — ${r.name}` : ''}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="label text-[11px]" htmlFor="diag-status-filter">Recognition status</label>
          <select id="diag-status-filter" className="input text-xs w-44"
            value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All statuses</option>
            <option value="high_confidence">High confidence</option>
            <option value="low_confidence">Low confidence</option>
            <option value="unenrolled">Unenrolled (Tier 2)</option>
            <option value="unknown">Unknown (Tier 3)</option>
            <option value="error">Error</option>
          </select>
        </div>
      </div>

      {/* 5-State Fleet Summary + Recognition Metrics */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {HEALTH_STATES.map((st) => (
          <div key={st.key} className="card py-3 px-4">
            <p className="text-[11px] uppercase tracking-wide text-slate-500">{st.label}</p>
            <p className={`text-2xl font-semibold ${st.text}`}>{fh[st.key] ?? 0}</p>
          </div>
        ))}
        <div className="card py-3 px-4">
          <p className="text-[11px] uppercase tracking-wide text-slate-500">Scoped Logs</p>
          <p className="text-2xl font-semibold text-white">{recSum.total ?? logs.length}</p>
          <p className="text-[11px] text-slate-500">Avg {recSum.avg_processing_ms ?? 0}ms</p>
        </div>
      </div>

      {/* Multi-Camera & Active Sessions Summary */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="card space-y-2">
          <h3 className="text-sm font-semibold text-white flex items-center gap-2">
            <VideoCameraIcon className="w-4 h-4 text-primary-400" /> Classroom Mapping &amp; Deduplication
          </h3>
          <div className="grid grid-cols-3 gap-2 text-xs pt-1">
            <div className="bg-slate-950/60 rounded p-2.5 border border-slate-800">
              <p className="text-slate-500">Classrooms</p>
              <p className="text-lg font-semibold text-white">{mapSum.total_classrooms ?? 0}</p>
            </div>
            <div className="bg-slate-950/60 rounded p-2.5 border border-slate-800">
              <p className="text-slate-500">Multi-Cam Rooms</p>
              <p className="text-lg font-semibold text-amber-400">{mapSum.multi_camera_classrooms ?? 0}</p>
            </div>
            <div className="bg-slate-950/60 rounded p-2.5 border border-slate-800">
              <p className="text-slate-500">Active Sessions</p>
              <p className="text-lg font-semibold text-sky-400">{fleetDiag?.active_sessions_count ?? 0}</p>
            </div>
          </div>
          {mapSum.policy && (
            <p className="text-xs text-slate-400 pt-1">
              Deduplication window: <strong className="text-slate-200">{mapSum.policy.dedup_window_seconds}s</strong> ·
              Interval absence gap: <strong className="text-slate-200">{mapSum.policy.absence_gap_seconds}s</strong>
            </p>
          )}
        </div>

        <div className="card space-y-2">
          <h3 className="text-sm font-semibold text-white flex items-center gap-2">
            <ExclamationTriangleIcon className="w-4 h-4 text-amber-400" /> Cameras With Errors ({(fleetDiag?.error_cameras || []).length})
          </h3>
          {(fleetDiag?.error_cameras || []).length === 0 ? (
            <p className="text-xs text-slate-500 py-3">No active camera errors reported.</p>
          ) : (
            <div className="space-y-1.5 max-h-36 overflow-y-auto">
              {fleetDiag.error_cameras.map((ec) => (
                <div key={ec.camera_id} className="bg-red-950/20 border border-red-900/40 rounded px-2.5 py-1.5 text-xs">
                  <p className="text-red-300 font-medium">
                    {ec.camera_name} {ec.classroom_code ? `(${ec.classroom_code})` : ''} · {ec.consecutive_errors} consecutive
                  </p>
                  <p className="text-red-400/90 truncate">{ec.last_error_message || 'Frame/connection error'}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Per-Camera Deep Diagnostics when a camera is selected */}
      {cameraDiag && (
        <WorkspaceSection title={`Camera Deep Diagnostics — ${cameraDiag.camera?.name || ''}`}>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            <div className="bg-slate-950/60 border border-slate-800 rounded-lg p-3 space-y-1">
              <p className="font-semibold text-white">5-State Health &amp; TTLs</p>
              <p className="text-slate-300">
                State: <span className={healthMeta(cameraDiag.health?.state).badge}>{cameraDiag.health?.label}</span>
              </p>
              <p className="text-slate-400">{cameraDiag.health?.reason}</p>
              <p className="text-slate-500">
                Degraded &gt;{cameraDiag.health?.ttl_config?.degraded_ttl_seconds}s · Offline &gt;{cameraDiag.health?.ttl_config?.offline_ttl_seconds}s
              </p>
            </div>
            <div className="bg-slate-950/60 border border-slate-800 rounded-lg p-3 space-y-1">
              <p className="font-semibold text-white flex items-center gap-1">
                <ShieldCheckIcon className="w-3.5 h-3.5 text-primary-400" /> Dual-Key Token Status
              </p>
              <p className="text-slate-300">
                Primary: {cameraDiag.dual_key_status?.has_primary_key ? `…${cameraDiag.dual_key_status.primary_key_hint} (gen ${cameraDiag.dual_key_status.key_generation})` : 'Not issued'}
              </p>
              <p className={cameraDiag.dual_key_status?.grace_key_active ? 'text-amber-300' : 'text-slate-500'}>
                Grace key: {cameraDiag.dual_key_status?.grace_key_active
                  ? `Active (old …${cameraDiag.dual_key_status.previous_key_hint}, expires ${cameraDiag.dual_key_status.grace_expires_at})`
                  : 'Inactive'}
              </p>
              <p className="text-slate-500">
                Frames submitted: {cameraDiag.telemetry?.frames_submitted_count ?? 0} · Errors: {cameraDiag.telemetry?.frames_error_count ?? 0}
              </p>
            </div>
            <div className="bg-slate-950/60 border border-slate-800 rounded-lg p-3 space-y-1">
              <p className="font-semibold text-white">Classroom Peers &amp; Dedup Notes</p>
              <p className="text-slate-300">
                Room: {cameraDiag.classroom_mapping?.code || 'Unassigned'}
                {cameraDiag.classroom_mapping?.has_multi_camera ? ` (${cameraDiag.classroom_mapping.camera_count} cameras)` : ''}
              </p>
              {(cameraDiag.classroom_peers || []).map((p) => (
                <p key={p.id} className="text-[11px] text-slate-400">
                  #{p.dedup_priority} {p.name}{p.is_current ? ' (this)' : ''}: {p.effective_dedup_note}
                </p>
              ))}
            </div>
          </div>
        </WorkspaceSection>
      )}

      {/* Scoped recognition/logs/ Diagnostic Table */}
      <WorkspaceSection title={`Scoped Recognition Logs (${logs.length})`}>
        <p className="text-xs text-slate-500 mb-3">
          Read-only diagnostics scoped strictly to your institution. Technical operators cannot grade, verify, or override attendance here.
        </p>
        {logs.length === 0 ? (
          <p className="text-sm text-slate-500 py-4 text-center">No recognition logs match the current scope and filters.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-3">Time</th>
                  <th className="pb-2 pr-3">Camera</th>
                  <th className="pb-2 pr-3">Room / Course</th>
                  <th className="pb-2 pr-3">Subject</th>
                  <th className="pb-2 pr-3">Status / Tier</th>
                  <th className="pb-2 pr-3">Confidence</th>
                  <th className="pb-2">Latency</th>
                </tr>
              </thead>
              <tbody>
                {logs.slice(0, 40).map((lg) => (
                  <tr key={lg.id} className="border-b border-slate-800/50">
                    <td className="py-2 pr-3 text-slate-400 whitespace-nowrap">
                      {lg.frame_timestamp ? new Date(lg.frame_timestamp).toLocaleTimeString() : '—'}
                    </td>
                    <td className="py-2 pr-3 text-slate-200">{lg.camera_name || 'Browser / Direct'}</td>
                    <td className="py-2 pr-3 text-slate-400">
                      {[lg.classroom_code, lg.course_code].filter(Boolean).join(' · ') || '—'}
                    </td>
                    <td className="py-2 pr-3 text-white">
                      {lg.student_detail?.full_name || (lg.student ? lg.student : 'Unidentified')}
                    </td>
                    <td className="py-2 pr-3">
                      <span className="badge-warning text-[10px]">{lg.recognition_status}</span>
                      {lg.match_tier && <span className="ml-1 text-slate-500">{lg.match_tier}</span>}
                    </td>
                    <td className="py-2 pr-3 font-mono text-slate-300">
                      {Math.round((lg.confidence_score || 0) * 100)}%
                    </td>
                    <td className="py-2 text-slate-400">{lg.processing_time_ms || 0}ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </WorkspaceSection>
    </div>
  );
}
