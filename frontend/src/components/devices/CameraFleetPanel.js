import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  VideoCameraIcon, KeyIcon, ArrowPathIcon, PlusIcon, XMarkIcon,
  ClipboardDocumentIcon, PlayIcon, PauseIcon, ShieldCheckIcon,
  ExclamationTriangleIcon, WrenchScrewdriverIcon,
} from '@heroicons/react/24/outline';
import api, { storeAuthTokens } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceSection, WorkspaceEmpty, WorkspaceError } from '../common/WorkspaceHeader';

export const SOURCE_TYPES = [
  { value: 'webcam', label: 'USB / Laptop Webcam' },
  { value: 'mobile_stream', label: 'Mobile Stream' },
  { value: 'ip_camera', label: 'IP Camera (RTSP)' },
  { value: 'edge_device', label: 'Edge Processing Device' },
];

export const HEALTH_STATES = [
  { key: 'online', label: 'Online', badge: 'badge-success', text: 'text-green-400' },
  { key: 'connecting', label: 'Connecting', badge: 'bg-sky-900/40 text-sky-300 border border-sky-700/60 text-xs px-2 py-0.5 rounded-full', text: 'text-sky-400' },
  { key: 'processing', label: 'Processing', badge: 'bg-indigo-900/40 text-indigo-300 border border-indigo-700/60 text-xs px-2 py-0.5 rounded-full', text: 'text-indigo-400' },
  { key: 'degraded', label: 'Degraded / Error', badge: 'badge-warning', text: 'text-amber-400' },
  { key: 'offline', label: 'Offline', badge: 'badge-danger', text: 'text-red-400' },
];

export function healthMeta(state) {
  return HEALTH_STATES.find((h) => h.key === state) || {
    key: state,
    label: state || 'Unknown',
    badge: 'badge-warning',
    text: 'text-slate-300',
  };
}

export function errorDetail(e, fallback) {
  const body = e?.response?.data;
  if (body?.error?.message) return body.error.message;
  if (typeof body?.detail === 'string') return body.detail;
  if (typeof body === 'string') return body;
  return fallback;
}

export function flattenErrors(body) {
  if (!body || typeof body !== 'object') return [];
  const out = [];
  Object.entries(body).forEach(([k, v]) => {
    if (Array.isArray(v)) v.forEach((m) => out.push(`${k}: ${m}`));
    else if (typeof v === 'string') out.push(`${k}: ${v}`);
  });
  return out;
}

function timeAgo(value) {
  if (!value) return '—';
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return '—';
  const seconds = Math.max(0, Math.floor((Date.now() - then) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

function fmtDate(value) {
  if (!value) return '—';
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString();
}

function SecretBanner({ title, value, onDismiss }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      toast.success('Copied to clipboard');
      setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error('Could not copy — select and copy manually');
    }
  };
  return (
    <div className="mt-3 p-3 bg-yellow-900/30 border border-yellow-700 rounded-lg text-sm" data-testid="camera-secret-banner">
      <div className="flex items-start justify-between gap-3">
        <p className="text-yellow-300 font-medium mb-1">{title}</p>
        {onDismiss && (
          <button type="button" onClick={onDismiss} className="text-yellow-400 hover:text-yellow-200" aria-label="Dismiss">
            <XMarkIcon className="w-4 h-4" />
          </button>
        )}
      </div>
      <div className="flex items-center gap-2">
        <code className="text-yellow-200 break-all text-xs flex-1">{value}</code>
        <button type="button" onClick={copy} className="btn-secondary text-xs flex items-center gap-1 flex-shrink-0">
          <ClipboardDocumentIcon className="w-3.5 h-3.5" /> {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
    </div>
  );
}

/**
 * Phase 5 — Camera Fleet Management Panel inside /devices.
 *
 * Features:
 *   - 5 TTL-derived health states (ONLINE, CONNECTING, PROCESSING, DEGRADED/ERROR, OFFLINE)
 *   - Activate / Deactivate controls (POST /cameras/{id}/toggle-active/)
 *   - Dual-key grace rotation with configurable grace window + revoke grace key
 *     without dropping active live sessions
 *   - Camera CRUD, connection test, and detail drawer with inline step-up re-auth
 */
export default function CameraFleetPanel({ onOpenDiagnostics }) {
  const { user } = useSelector((s) => s.auth);
  const [cameras, setCameras] = useState([]);
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [apiKeys, setApiKeys] = useState({});
  const [testing, setTesting] = useState({});
  const [toggling, setToggling] = useState({});
  const [healthFilter, setHealthFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all'); // all | active | inactive
  const [search, setSearch] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState({
    name: '', source_type: 'webcam', connection_string: '', description: '',
    is_active: true, classroom: '', dedup_priority: 1, dedup_notes: '',
  });
  const [classrooms, setClassrooms] = useState([]);
  const [saving, setSaving] = useState(false);
  const [selected, setSelected] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [graceSeconds, setGraceSeconds] = useState(300);
  const [rotating, setRotating] = useState({});
  const [revokingGrace, setRevokingGrace] = useState({});
  const [stepUpCamera, setStepUpCamera] = useState(null);
  const [stepUpPassword, setStepUpPassword] = useState('');
  const [stepUpBusy, setStepUpBusy] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    Promise.all([
      api.get('/cameras/'),
      api.get('/cameras/health/').catch(() => null),
    ])
      .then(([listRes, healthRes]) => {
        setCameras(listRes.data.data?.results || listRes.data.data || []);
        setSummary(healthRes ? healthRes.data.data : null);
        setError(null);
      })
      .catch((e) => setError(errorDetail(e, 'Failed to load camera fleet')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  useEffect(() => {
    api.get('/sessions/classrooms/')
      .then((r) => setClassrooms(r.data.data?.results || r.data.data || []))
      .catch(() => setClassrooms([]));
  }, []);

  useEffect(() => {
    if (selected) {
      const fresh = cameras.find((c) => c.id === selected.id);
      if (fresh && fresh !== selected) setSelected(fresh);
    }
  }, [cameras, selected]);

  const filtered = useMemo(() => cameras.filter((cam) => {
    const derived = cam.derived_health_state || cam.health_status || 'offline';
    if (healthFilter !== 'all' && derived !== healthFilter) return false;
    if (statusFilter === 'active' && !cam.is_active) return false;
    if (statusFilter === 'inactive' && cam.is_active) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      const hay = `${cam.name} ${cam.connection_string || ''} ${cam.classroom_name || ''} ${cam.dedup_notes || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  }), [cameras, healthFilter, statusFilter, search]);

  const resetForm = () => {
    setForm({
      name: '', source_type: 'webcam', connection_string: '', description: '',
      is_active: true, classroom: '', dedup_priority: 1, dedup_notes: '',
    });
    setEditing(null);
  };

  const openCreate = () => { resetForm(); setShowForm(true); };

  const openEdit = (cam) => {
    setForm({
      name: cam.name || '',
      source_type: cam.source_type || 'webcam',
      connection_string: cam.connection_string || '',
      description: cam.description || '',
      is_active: cam.is_active !== false,
      classroom: cam.classroom || '',
      dedup_priority: cam.dedup_priority || 1,
      dedup_notes: cam.dedup_notes || '',
    });
    setEditing(cam);
    setShowForm(true);
    setSelected(null);
  };

  const saveCamera = async () => {
    if (!form.name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        ...form,
        classroom: form.classroom || null,
        dedup_priority: Number(form.dedup_priority) || 1,
      };
      if (editing) {
        await api.patch(`/cameras/${editing.id}/`, payload);
        toast.success('Camera updated');
      } else {
        await api.post('/cameras/', payload);
        toast.success('Camera registered');
      }
      setShowForm(false);
      resetForm();
      load();
    } catch (e) {
      const details = flattenErrors(e?.response?.data?.error?.details || e?.response?.data);
      toast.error(details[0] || errorDetail(e, 'Failed to save camera'));
    } finally {
      setSaving(false);
    }
  };

  const deleteCamera = async (cam) => {
    setDeleting(true);
    try {
      await api.delete(`/cameras/${cam.id}/`);
      toast.success('Camera deleted');
      setSelected(null);
      load();
    } catch (e) {
      toast.error(errorDetail(e, 'Failed to delete camera'));
    } finally {
      setDeleting(false);
    }
  };

  const toggleActive = async (cam, e) => {
    if (e) e.stopPropagation();
    setToggling((prev) => ({ ...prev, [cam.id]: true }));
    try {
      const nextActive = !cam.is_active;
      const r = await api.post(`/cameras/${cam.id}/toggle-active/`, { is_active: nextActive });
      const updated = r.data.data?.data || r.data.data;
      setCameras((prev) => prev.map((c) => (c.id === cam.id && updated?.id ? updated : c)));
      if (selected?.id === cam.id && updated?.id) setSelected(updated);
      toast.success(nextActive ? `${cam.name} activated (connecting)` : `${cam.name} deactivated (offline)`);
      load();
    } catch (err) {
      toast.error(errorDetail(err, 'Failed to update camera state'));
    } finally {
      setToggling((prev) => ({ ...prev, [cam.id]: false }));
    }
  };

  const issueOrRotateKey = async (cameraId, overrideGrace = null) => {
    setRotating((prev) => ({ ...prev, [cameraId]: true }));
    try {
      const graceVal = overrideGrace !== null ? overrideGrace : Number(graceSeconds);
      const r = await api.post(`/cameras/${cameraId}/api-key/`, {
        grace_period_seconds: Number.isFinite(graceVal) ? graceVal : 300,
      });
      const data = r.data.data || {};
      setApiKeys((prev) => ({ ...prev, [cameraId]: data }));
      toast.success(
        data.rotated
          ? (data.grace_key_active
            ? `Dual-key grace rotation started (${Math.round((data.grace_period_seconds || 300) / 60)}m window) — active sessions preserved`
            : 'API key rotated — previous key revoked immediately')
          : 'API key issued — copy it now, it will not be shown again'
      );
      load();
    } catch (e) {
      const code = e?.response?.data?.error?.code;
      if (e?.response?.status === 403 && (code === 'step_up_required' || String(e?.response?.data?.detail || '').toLowerCase().includes('recent'))) {
        const cam = cameras.find((c) => c.id === cameraId);
        setStepUpCamera(cam || { id: cameraId, name: 'Camera' });
        setStepUpPassword('');
      } else {
        toast.error(errorDetail(e, 'Failed to issue or rotate API key'));
      }
    } finally {
      setRotating((prev) => ({ ...prev, [cameraId]: false }));
    }
  };

  const handleStepUpReauth = async (e) => {
    e.preventDefault();
    if (!stepUpCamera || !stepUpPassword) return;
    setStepUpBusy(true);
    try {
      const remember = Boolean(localStorage.getItem('ft_remember_me') === '1' || sessionStorage.getItem('access_token'));
      const r = await api.post('/auth/login/', {
        email: user?.email,
        password: stepUpPassword,
        remember,
      });
      const payload = r.data?.data || {};
      if (payload.access) {
        storeAuthTokens(payload.access, payload.refresh, remember, payload.user?.email || '');
        const camId = stepUpCamera.id;
        setStepUpCamera(null);
        setStepUpPassword('');
        toast.success('Identity re-confirmed — completing dual-key grace rotation');
        await issueOrRotateKey(camId);
      } else if (payload.mfa_required) {
        toast.error('MFA verification is required — please sign out and sign back in with MFA, then rotate the key.');
      }
    } catch (err) {
      toast.error(errorDetail(err, 'Re-authentication failed. Please sign out and sign back in.'));
    } finally {
      setStepUpBusy(false);
    }
  };

  const revokeGraceKey = async (cameraId) => {
    setRevokingGrace((prev) => ({ ...prev, [cameraId]: true }));
    try {
      await api.post(`/cameras/${cameraId}/revoke-grace-key/`);
      toast.success('Previous grace key revoked immediately');
      load();
    } catch (e) {
      toast.error(errorDetail(e, 'Failed to revoke grace key'));
    } finally {
      setRevokingGrace((prev) => ({ ...prev, [cameraId]: false }));
    }
  };

  const testConnection = async (cameraId) => {
    setTesting((prev) => ({ ...prev, [cameraId]: true }));
    try {
      const r = await api.post(`/cameras/${cameraId}/test/`);
      const data = r.data.data || {};
      const ok = data.status === 'ok' || data.connected;
      toast[ok ? 'success' : 'error'](data.message || 'Test complete');
      load();
    } catch (e) {
      toast.error(errorDetail(e, 'Camera test failed'));
    } finally {
      setTesting((prev) => ({ ...prev, [cameraId]: false }));
    }
  };

  if (loading && !cameras.length) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} onRetry={load} />;

  const ttl = summary?.ttl_config || { degraded_ttl_seconds: 45, offline_ttl_seconds: 95 };

  return (
    <div className="space-y-4" data-testid="camera-fleet-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm text-slate-400">
            Fleet health derived live from heartbeat TTLs ({ttl.degraded_ttl_seconds}s degraded · {ttl.offline_ttl_seconds}s offline),
            activate/deactivate controls, and dual-key grace rotation.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={load} className="btn-secondary text-xs flex items-center gap-1.5" data-testid="refresh-cameras-btn">
            <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
          </button>
          <button type="button" onClick={openCreate} className="btn-primary text-xs flex items-center gap-1.5" data-testid="register-camera-btn">
            <PlusIcon className="w-3.5 h-3.5" /> Register camera
          </button>
        </div>
      </div>

      {/* 5-State Health KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3" data-testid="camera-health-kpi-strip">
        <div className="card py-3 px-4">
          <p className="text-[11px] uppercase tracking-wide text-slate-500">Total Fleet</p>
          <p className="text-2xl font-semibold text-white" data-testid="kpi-total">{summary?.total ?? cameras.length}</p>
          <p className="text-[11px] text-slate-500">{summary?.active ?? 0} active · {summary?.inactive ?? 0} disabled</p>
        </div>
        {HEALTH_STATES.map((st) => (
          <div key={st.key} className="card py-3 px-4">
            <p className="text-[11px] uppercase tracking-wide text-slate-500">{st.label}</p>
            <p className={`text-2xl font-semibold ${st.text}`} data-testid={`kpi-${st.key}`}>
              {summary?.[st.key] ?? cameras.filter((c) => (c.derived_health_state || c.health_status) === st.key).length}
            </p>
          </div>
        ))}
      </div>

      {showForm && (
        <WorkspaceSection title={editing ? `Edit camera — ${editing.name}` : 'Register camera'}>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="label" htmlFor="cam-name">Name</label>
              <input id="cam-name" className="input" value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="cam-type">Source type</label>
              <select id="cam-type" className="input" value={form.source_type}
                onChange={(e) => setForm({ ...form, source_type: e.target.value })}>
                {SOURCE_TYPES.map((t) => (
                  <option key={t.value} value={t.value}>{t.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="cam-conn">Connection string</label>
              <input id="cam-conn" className="input" placeholder="0 or rtsp://…"
                value={form.connection_string}
                onChange={(e) => setForm({ ...form, connection_string: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="cam-desc">Description</label>
              <input id="cam-desc" className="input" value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="cam-classroom">Classroom (optional)</label>
              <select id="cam-classroom" className="input" value={form.classroom}
                onChange={(e) => setForm({ ...form, classroom: e.target.value })}>
                <option value="">— Unassigned —</option>
                {classrooms.map((c) => (
                  <option key={c.id} value={c.id}>{c.code}{c.name ? ` — ${c.name}` : ''}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="cam-dedup-prio">Multi-camera dedup priority</label>
              <input id="cam-dedup-prio" type="number" min="1" max="100" className="input"
                value={form.dedup_priority}
                onChange={(e) => setForm({ ...form, dedup_priority: e.target.value })} />
            </div>
            <div className="sm:col-span-2">
              <label className="label" htmlFor="cam-dedup-notes">Deduplication notes (multi-camera classroom)</label>
              <input id="cam-dedup-notes" className="input"
                placeholder="e.g. Primary front-of-room view; overlaps with rear cam — deduplicated at 15s window"
                value={form.dedup_notes}
                onChange={(e) => setForm({ ...form, dedup_notes: e.target.value })} />
            </div>
          </div>
          <label className="flex items-center gap-2 mt-4 text-sm text-slate-300">
            <input type="checkbox" checked={form.is_active}
              onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
            Camera is active (edge device may authenticate and submit frames)
          </label>
          <div className="flex gap-3 mt-4">
            <button type="button" onClick={saveCamera} disabled={saving || !form.name.trim()}
              className="btn-primary text-sm disabled:opacity-60" data-testid="save-camera-btn">
              {saving ? 'Saving…' : (editing ? 'Save changes' : 'Save camera')}
            </button>
            <button type="button" onClick={() => { setShowForm(false); resetForm(); }} className="btn-secondary text-sm">
              Cancel
            </button>
          </div>
        </WorkspaceSection>
      )}

      {/* 5-State Filter Bar + Active Filter + Search */}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => setHealthFilter('all')}
          className={`text-xs px-3 py-1.5 rounded-full border transition ${
            healthFilter === 'all'
              ? 'bg-primary-600 border-primary-500 text-white'
              : 'border-slate-700 text-slate-400 hover:text-white hover:border-slate-500'}`}>
          All ({cameras.length})
        </button>
        {HEALTH_STATES.map((h) => (
          <button key={h.key} type="button" onClick={() => setHealthFilter(h.key)}
            data-testid={`filter-health-${h.key}`}
            className={`text-xs px-3 py-1.5 rounded-full border transition ${
              healthFilter === h.key
                ? 'bg-primary-600 border-primary-500 text-white'
                : 'border-slate-700 text-slate-400 hover:text-white hover:border-slate-500'}`}>
            {h.label}
          </button>
        ))}
        <select aria-label="Filter by active state" className="input text-xs w-32"
          value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="all">All states</option>
          <option value="active">Active only</option>
          <option value="inactive">Deactivated</option>
        </select>
        <input value={search} onChange={(e) => setSearch(e.target.value)}
          placeholder="Search cameras…" className="input text-xs ml-auto w-48" />
      </div>

      {filtered.length === 0 ? (
        <WorkspaceEmpty icon={VideoCameraIcon}
          title={cameras.length ? 'No cameras match this filter.' : 'No cameras registered.'}
          hint="Register a camera to start capturing attendance." />
      ) : (
        <div className="card overflow-x-auto p-0">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-slate-400 text-left border-b border-slate-800">
                <th className="py-3 pl-4 pr-3">Camera</th>
                <th className="py-3 pr-3">Classroom &amp; Dedup</th>
                <th className="py-3 pr-3">5-State Health</th>
                <th className="py-3 pr-3">Heartbeat / Frame</th>
                <th className="py-3 pr-3">Agent Telemetry</th>
                <th className="py-3 pr-3">Dual-Key Token</th>
                <th className="py-3 pr-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((cam) => {
                const derived = cam.derived_health_state || cam.health_status || 'offline';
                const hm = healthMeta(derived);
                return (
                  <tr key={cam.id} onClick={() => setSelected(cam)}
                    data-testid={`camera-row-${cam.id}`}
                    className="border-b border-slate-800/50 hover:bg-slate-800/40 cursor-pointer">
                    <td className="py-3 pl-4 pr-3">
                      <p className="font-medium text-white flex items-center gap-2">
                        {cam.name}
                        {!cam.is_active && <span className="badge-danger text-[10px]">Deactivated</span>}
                      </p>
                      <p className="text-xs text-slate-500">
                        {SOURCE_TYPES.find((s) => s.value === cam.source_type)?.label || cam.source_type}
                        {cam.connection_string ? ` · ${cam.connection_string}` : ''}
                      </p>
                    </td>
                    <td className="py-3 pr-3 text-xs">
                      <p className="text-slate-200">
                        {cam.classroom_code || cam.classroom_name || 'Unassigned'}
                        {(cam.classroom_camera_count || 0) >= 2 && (
                          <span className="ml-1.5 badge-warning text-[10px]">
                            {cam.classroom_camera_count} cams · #{cam.dedup_priority || 1}
                          </span>
                        )}
                      </p>
                      {cam.dedup_notes && (
                        <p className="text-[11px] text-slate-500 truncate max-w-[200px]" title={cam.dedup_notes}>
                          {cam.dedup_notes}
                        </p>
                      )}
                    </td>
                    <td className="py-3 pr-3">
                      <span className={hm.badge} data-testid={`health-badge-${cam.id}`}>
                        {hm.label}
                      </span>
                      {cam.health_reason && (
                        <p className="text-[11px] text-slate-500 mt-0.5 max-w-[180px] truncate" title={cam.health_reason}>
                          {cam.health_reason}
                        </p>
                      )}
                    </td>
                    <td className="py-3 pr-3 text-xs text-slate-400">
                      <p>HB: {timeAgo(cam.last_heartbeat_at)}</p>
                      <p className="text-slate-500">
                        Frame: {timeAgo(cam.last_frame_at)}
                        {cam.frames_submitted_count ? ` (${cam.frames_submitted_count})` : ''}
                      </p>
                    </td>
                    <td className="py-3 pr-3 text-xs text-slate-400"
                      data-testid={`telemetry-${cam.id}`}>
                      <p>{cam.frames_per_minute ?? 0} frames/min</p>
                      <p className="text-slate-500">
                        agent {cam.agent_version || '—'}
                      </p>
                    </td>
                    <td className="py-3 pr-3 text-xs">
                      <p className="font-mono text-slate-300">
                        {cam.has_api_key ? `…${cam.api_key_hint || 'issued'} (v${cam.key_generation || 1})` : 'No key'}
                      </p>
                      {cam.grace_key_active && (
                        <span className="badge-warning text-[10px] inline-block mt-0.5" data-testid={`grace-badge-${cam.id}`}>
                          Grace active · old …{cam.previous_api_key_hint || '…'}
                        </span>
                      )}
                    </td>
                    <td className="py-3 pr-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      <button type="button" onClick={(e) => toggleActive(cam, e)} disabled={toggling[cam.id]}
                        data-testid={`toggle-active-${cam.id}`}
                        className="btn-secondary text-xs mr-1.5 inline-flex items-center gap-1 disabled:opacity-50">
                        {cam.is_active ? <PauseIcon className="w-3 h-3" /> : <PlayIcon className="w-3 h-3" />}
                        {toggling[cam.id] ? 'Updating…' : (cam.is_active ? 'Deactivate' : 'Activate')}
                      </button>
                      <button type="button" onClick={() => testConnection(cam.id)} disabled={testing[cam.id]}
                        className="btn-secondary text-xs mr-1.5 disabled:opacity-50">
                        {testing[cam.id] ? 'Testing…' : 'Test'}
                      </button>
                      <button type="button" onClick={() => issueOrRotateKey(cam.id)} disabled={rotating[cam.id]}
                        data-testid={`rotate-key-${cam.id}`}
                        className="btn-secondary text-xs inline-flex items-center gap-1 disabled:opacity-50">
                        <KeyIcon className="w-3 h-3" />
                        {cam.has_api_key ? 'Grace Rotate' : 'Issue Key'}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Newly Issued / Rotated One-Time Key Banners */}
      {Object.entries(apiKeys).filter(([camId]) => camId !== selected?.id).map(([camId, keyPayload]) => {
        const camName = cameras.find((c) => c.id === camId)?.name || 'Camera';
        return (
          <SecretBanner
            key={camId}
            title={`${camName} — ${keyPayload.rotated ? 'new primary API key (copy now — shown once):' : 'API key issued (copy now — shown once):'}`}
            value={keyPayload.api_key}
            onDismiss={() => setApiKeys((prev) => {
              const next = { ...prev };
              delete next[camId];
              return next;
            })}
          />
        );
      })}

      {/* Camera Detail & Dual-Key Rotation Drawer */}
      {selected && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/50" onClick={() => setSelected(null)}>
          <aside className="w-full max-w-md bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5"
            onClick={(e) => e.stopPropagation()} data-testid="camera-detail-drawer">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <VideoCameraIcon className="w-5 h-5 text-primary-400" /> {selected.name}
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  {SOURCE_TYPES.find((s) => s.value === selected.source_type)?.label || selected.source_type}
                </p>
              </div>
              <button type="button" onClick={() => setSelected(null)} className="text-slate-400 hover:text-white" aria-label="Close drawer">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className={healthMeta(selected.derived_health_state || selected.health_status).badge}>
                {healthMeta(selected.derived_health_state || selected.health_status).label}
              </span>
              <span className={selected.is_active ? 'badge-success' : 'badge-danger'}>
                {selected.is_active ? 'Active' : 'Deactivated'}
              </span>
              {selected.grace_key_active && (
                <span className="badge-warning">Dual-key grace active</span>
              )}
            </div>

            {selected.health_reason && (
              <p className="text-xs text-slate-400 bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                {selected.health_reason}
              </p>
            )}

            <dl className="space-y-2 text-sm">
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Connection</dt>
                <dd className="text-slate-200 font-mono text-xs break-all text-right">
                  {selected.connection_string || '—'}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Classroom</dt>
                <dd className="text-slate-200 text-xs">
                  {selected.classroom_code || selected.classroom_name || 'Unassigned'}
                  {selected.classroom_camera_count ? ` (${selected.classroom_camera_count} cam${selected.classroom_camera_count > 1 ? 's' : ''})` : ''}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Dedup Priority</dt>
                <dd className="text-slate-200 text-xs">#{selected.dedup_priority || 1}</dd>
              </div>
              {selected.dedup_notes && (
                <div>
                  <dt className="text-slate-500 text-xs">Deduplication Notes</dt>
                  <dd className="text-slate-300 text-xs mt-1">{selected.dedup_notes}</dd>
                </div>
              )}
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Active Session</dt>
                <dd className="text-slate-200 text-xs">{selected.active_session_course || 'None'}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Last Heartbeat</dt>
                <dd className="text-slate-200 text-xs">{fmtDate(selected.last_heartbeat_at)}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Last Frame / Count</dt>
                <dd className="text-slate-200 text-xs">
                  {fmtDate(selected.last_frame_at)} ({selected.frames_submitted_count || 0})
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Primary Key</dt>
                <dd className="text-slate-200 text-xs font-mono">
                  {selected.has_api_key ? `…${selected.api_key_hint || 'issued'} (gen ${selected.key_generation || 1})` : 'not issued'}
                </dd>
              </div>
              {selected.grace_key_active && (
                <div className="flex justify-between gap-3">
                  <dt className="text-amber-400">Previous Grace Key</dt>
                  <dd className="text-amber-200 text-xs font-mono text-right">
                    …{selected.previous_api_key_hint} · expires {fmtDate(selected.previous_api_key_expires_at)}
                  </dd>
                </div>
              )}
              {selected.last_error_message && (
                <div>
                  <dt className="text-red-400 text-xs flex items-center gap-1">
                    <ExclamationTriangleIcon className="w-3.5 h-3.5" /> Last Error ({selected.frames_error_count} total)
                  </dt>
                  <dd className="text-red-300 text-xs mt-1">{selected.last_error_message}</dd>
                </div>
              )}
            </dl>

            {/* Dual-Key Grace Rotation Controls */}
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-3">
              <p className="text-xs font-semibold text-white flex items-center gap-1.5">
                <ShieldCheckIcon className="w-4 h-4 text-primary-400" /> Dual-Key Grace Rotation
              </p>
              <p className="text-[11px] text-slate-400">
                Keeps the existing edge key valid during the grace window so active live sessions never drop mid-rotation.
              </p>
              <div className="flex items-center gap-2">
                <label htmlFor="grace-window-select" className="text-xs text-slate-400">Grace window:</label>
                <select id="grace-window-select" className="input text-xs flex-1"
                  value={graceSeconds} onChange={(e) => setGraceSeconds(Number(e.target.value))}>
                  <option value={300}>5 minutes (300s) — recommended</option>
                  <option value={900}>15 minutes (900s)</option>
                  <option value={3600}>1 hour (3600s)</option>
                  <option value={0}>Immediate revoke (0s)</option>
                </select>
              </div>
              {selected.grace_key_active && (
                <button type="button" onClick={() => revokeGraceKey(selected.id)} disabled={revokingGrace[selected.id]}
                  data-testid="revoke-grace-key-btn"
                  className="btn-secondary text-xs w-full text-amber-300 border-amber-700/60 disabled:opacity-50">
                  {revokingGrace[selected.id] ? 'Revoking…' : 'Revoke Previous Grace Key Now'}
                </button>
              )}
            </div>

            {apiKeys[selected.id] && (
              <SecretBanner
                title={apiKeys[selected.id].rotated
                  ? 'New primary API key (copy now — shown once):'
                  : 'API key issued (copy now — shown once):'}
                value={apiKeys[selected.id].api_key}
                onDismiss={() => setApiKeys((prev) => {
                  const next = { ...prev };
                  delete next[selected.id];
                  return next;
                })}
              />
            )}

            <div className="grid grid-cols-2 gap-2">
              <button type="button" onClick={(e) => toggleActive(selected, e)} disabled={toggling[selected.id]}
                className="btn-secondary text-sm flex items-center justify-center gap-1.5 disabled:opacity-50">
                {selected.is_active ? <PauseIcon className="w-4 h-4" /> : <PlayIcon className="w-4 h-4" />}
                {selected.is_active ? 'Deactivate' : 'Activate'}
              </button>
              <button type="button" onClick={() => testConnection(selected.id)} disabled={testing[selected.id]}
                className="btn-secondary text-sm disabled:opacity-50">
                {testing[selected.id] ? 'Testing…' : 'Test connection'}
              </button>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <button type="button" onClick={() => issueOrRotateKey(selected.id)} disabled={rotating[selected.id]}
                className="btn-primary text-sm flex items-center justify-center gap-1.5 disabled:opacity-50">
                <KeyIcon className="w-4 h-4" />
                {selected.has_api_key ? 'Grace Rotate Key' : 'Issue Key'}
              </button>
              {onOpenDiagnostics && (
                <button type="button" onClick={() => { const id = selected.id; setSelected(null); onOpenDiagnostics(id); }}
                  className="btn-secondary text-sm flex items-center justify-center gap-1.5">
                  <WrenchScrewdriverIcon className="w-4 h-4" /> Diagnostics
                </button>
              )}
            </div>
            <div className="grid grid-cols-2 gap-2">
              <button type="button" onClick={() => openEdit(selected)} className="btn-secondary text-sm">Edit</button>
              <button type="button" onClick={() => deleteCamera(selected)} disabled={deleting}
                className="btn-secondary text-sm text-red-400 border-red-900 hover:bg-red-900/20 disabled:opacity-50">
                {deleting ? 'Deleting…' : 'Delete'}
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Inline Step-Up Re-Auth Modal when JWT auth_time expired during rotation */}
      {stepUpCamera && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" data-testid="step-up-modal">
          <div className="card max-w-md w-full space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-white">Confirm Identity for Dual-Key Rotation</h3>
                <p className="text-xs text-slate-400 mt-1">
                  Rotating the edge key for <strong>{stepUpCamera.name}</strong> requires recent authentication.
                  Re-enter your password to refresh your token without leaving this workspace.
                </p>
              </div>
              <button type="button" onClick={() => setStepUpCamera(null)} className="text-slate-400 hover:text-white" aria-label="Cancel">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>
            <form onSubmit={handleStepUpReauth} className="space-y-3">
              <div>
                <label className="label" htmlFor="stepup-pw">Current password</label>
                <input id="stepup-pw" type="password" required className="input"
                  value={stepUpPassword} onChange={(e) => setStepUpPassword(e.target.value)} />
              </div>
              <div className="flex gap-2 justify-end">
                <button type="button" onClick={() => setStepUpCamera(null)} className="btn-secondary text-sm">Cancel</button>
                <button type="submit" disabled={stepUpBusy || !stepUpPassword} className="btn-primary text-sm disabled:opacity-50">
                  {stepUpBusy ? 'Verifying…' : 'Verify & Rotate Key'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
