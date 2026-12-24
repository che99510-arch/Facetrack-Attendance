import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  VideoCameraIcon, KeyIcon, ArrowPathIcon, LinkIcon,
  CheckCircleIcon, XCircleIcon, PlusIcon, XMarkIcon,
  ExclamationTriangleIcon, ClipboardDocumentIcon,
  WrenchScrewdriverIcon, BuildingOfficeIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import {
  WorkspaceHeader, WorkspaceTabs, WorkspaceSection, WorkspaceEmpty, WorkspaceError,
} from '../../components/common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';

/**
 * /app/devices — Workspace 4 of 5 (Stage 5 consolidation, Stage 6 polish).
 *
 * Tabs:
 *   cameras      — camera health table, detail drawer, API key rotation
 *   integrations — SMS connector CRUD, adapter selection, field mapping,
 *                  diagnostics, sync runs and per-record sync logs
 */

export default function DevicesWorkspace() {
  const { user } = useSelector(s => s.auth);
  const { tab: tabParam } = useParams();
  const navigate = useNavigate();
  const canDevices = hasPermission(user, 'can_manage_devices');
  const canIntegrations = hasPermission(user, 'can_manage_integrations');
  // Classroom create is restricted to super_admin/school_admin on the backend
  // (ClassroomListCreateView POST → IsSuperAdmin). department_admin and
  // technical_operator can list classrooms but cannot create them.
  const canCreateClassroom = ['super_admin', 'school_admin'].includes(user?.role);

  const tabs = [
    ...(canDevices ? [{ key: 'cameras', label: 'Cameras' }] : []),
    ...(canDevices ? [{ key: 'classrooms', label: 'Classrooms' }] : []),
    ...(canIntegrations ? [{ key: 'integrations', label: 'Integrations' }] : []),
  ];
  const valid = tabs.some(t => t.key === tabParam);
  // Derived from the URL — no local mirror, so deep links and the
  // browser back button always agree with the active tab.
  const tab = valid ? tabParam : 'cameras';

  const changeTab = (key) => {
    navigate(`/app/devices/${key}`, { replace: true });
  };

  if (!tabs.length) {
    return (
      <div className="space-y-6">
        <WorkspaceHeader title="Devices" description="Camera and integration management." />
        <WorkspaceError message="You do not have permission to manage devices." />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        title="Devices"
        description="Cameras, edge devices and the SMS connections that sync your school data."
      />
      <WorkspaceTabs tabs={tabs} active={tab} onChange={changeTab} />
      {tab === 'cameras' && <CamerasTab />}
      {tab === 'classrooms' && <ClassroomsTab canCreate={canCreateClassroom} />}
      {tab === 'integrations' && <IntegrationsTab />}
    </div>
  );
}

/* ── shared helpers ─────────────────────────────────────────────── */

const SOURCE_TYPES = [
  { value: 'webcam', label: 'USB / Laptop Webcam' },
  { value: 'mobile_stream', label: 'Mobile Stream' },
  { value: 'ip_camera', label: 'IP Camera (RTSP)' },
  { value: 'edge_device', label: 'Edge Processing Device' },
];

const ADAPTER_TYPES = [
  { value: 'rest', label: 'REST API', hint: 'External School Management System over HTTP.' },
  { value: 'simulated', label: 'Simulated SMS (Demo)', hint: 'In-repo demo SMS service.' },
  { value: 'csv', label: 'CSV / File Import', hint: 'Bulk file import — no live endpoint.' },
  { value: 'mock', label: 'Mock (Testing)', hint: 'Empty stub that always succeeds.' },
];

const ADAPTER_LABELS = Object.fromEntries(ADAPTER_TYPES.map(a => [a.value, a.label]));

const MAPPING_FIELDS = [
  { key: 'student_id', label: 'Student number' },
  { key: 'first_name', label: 'First name' },
  { key: 'last_name', label: 'Last name' },
  { key: 'email', label: 'Email' },
  { key: 'department_name', label: 'Department' },
  { key: 'course_code', label: 'Course code' },
  { key: 'title', label: 'Course title' },
];

const HEALTH_STYLES = {
  online: 'badge-success',
  degraded: 'badge-warning',
  offline: 'badge-danger',
  unknown: 'badge-warning',
};

const HEALTH_LABELS = {
  online: 'Online', degraded: 'Degraded', offline: 'Offline', unknown: 'Unknown',
};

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

function errorDetail(e, fallback) {
  const body = e?.response?.data;
  if (body?.error?.message) return body.error.message;
  if (typeof body?.detail === 'string') return body.detail;
  if (typeof body === 'string') return body;
  return fallback;
}

function flattenErrors(body) {
  // DRF validation errors come back as { field: ["msg"] } or a list.
  if (!body || typeof body !== 'object') return [];
  const out = [];
  Object.entries(body).forEach(([k, v]) => {
    if (Array.isArray(v)) v.forEach(m => out.push(`${k}: ${m}`));
    else if (typeof v === 'string') out.push(`${k}: ${v}`);
  });
  return out;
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
    <div className="mt-3 p-3 bg-yellow-900/30 border border-yellow-700 rounded-lg text-sm">
      <div className="flex items-start justify-between gap-3">
        <p className="text-yellow-300 font-medium mb-1">{title}</p>
        {onDismiss && (
          <button onClick={onDismiss} className="text-yellow-400 hover:text-yellow-200" aria-label="Dismiss">
            <XMarkIcon className="w-4 h-4" />
          </button>
        )}
      </div>
      <div className="flex items-center gap-2">
        <code className="text-yellow-200 break-all text-xs flex-1">{value}</code>
        <button onClick={copy} className="btn-secondary text-xs flex items-center gap-1 flex-shrink-0">
          <ClipboardDocumentIcon className="w-3.5 h-3.5" />
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
    </div>
  );
}

/* ── Cameras ────────────────────────────────────────────────────── */

function CamerasTab() {
  const [cameras, setCameras] = useState([]);
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [apiKeys, setApiKeys] = useState({});
  const [testing, setTesting] = useState({});
  const [healthFilter, setHealthFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState({
    name: '', source_type: 'webcam', connection_string: '', description: '',
    is_active: true, classroom: '',
  });
  const [classrooms, setClassrooms] = useState([]);
  const [saving, setSaving] = useState(false);
  const [selected, setSelected] = useState(null);
  const [deleting, setDeleting] = useState(false);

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
      .catch(() => setError('Failed to load cameras'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  // Classrooms for the optional camera→classroom assignment (best-effort).
  useEffect(() => {
    api.get('/sessions/classrooms/')
      .then(r => setClassrooms(r.data.data?.results || r.data.data || []))
      .catch(() => setClassrooms([]));
  }, []);

  // Keep the drawer camera in sync after a reload.
  useEffect(() => {
    if (selected) {
      const fresh = cameras.find(c => c.id === selected.id);
      if (fresh && fresh !== selected) setSelected(fresh);
    }
  }, [cameras, selected]);

  const filtered = useMemo(() => cameras.filter(cam => {
    if (healthFilter !== 'all' && cam.health_status !== healthFilter) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      const hay = `${cam.name} ${cam.connection_string || ''} ${cam.classroom_name || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  }), [cameras, healthFilter, search]);

  const resetForm = () => {
    setForm({ name: '', source_type: 'webcam', connection_string: '', description: '', is_active: true, classroom: '' });
    setEditing(null);
  };

  const openCreate = () => {
    resetForm();
    setShowForm(true);
  };

  const openEdit = (cam) => {
    setForm({
      name: cam.name || '',
      source_type: cam.source_type || 'webcam',
      connection_string: cam.connection_string || '',
      description: cam.description || '',
      is_active: cam.is_active !== false,
      classroom: cam.classroom || '',
    });
    setEditing(cam);
    setShowForm(true);
    setSelected(null);
  };

  const saveCamera = async () => {
    if (!form.name.trim()) return;
    setSaving(true);
    try {
      const payload = { ...form, classroom: form.classroom || null };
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

  const issueKey = async (cameraId) => {
    try {
      const r = await api.post(`/cameras/${cameraId}/api-key/`);
      const data = r.data.data || {};
      setApiKeys(prev => ({ ...prev, [cameraId]: data }));
      toast.success(data.rotated
        ? 'API key rotated — the previous key no longer works'
        : 'API key issued — copy it now, it will not be shown again');
      load();
    } catch (e) {
      if (e?.response?.status === 403) {
        toast.error('Re-authentication required: sign out and back in, then rotate the key.');
      } else {
        toast.error(errorDetail(e, 'Failed to issue API key'));
      }
    }
  };

  const testConnection = async (cameraId) => {
    setTesting(prev => ({ ...prev, [cameraId]: true }));
    try {
      const r = await api.post(`/cameras/${cameraId}/test/`);
      const data = r.data.data || {};
      const ok = data.status === 'ok' || data.connected;
      toast[ok ? 'success' : 'error'](data.message || 'Test complete');
      load();
    } catch (e) {
      toast.error(errorDetail(e, 'Camera test failed'));
    } finally {
      setTesting(prev => ({ ...prev, [cameraId]: false }));
    }
  };

  if (loading && !cameras.length) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} />;

  const cards = summary ? [
    { label: 'Total', value: summary.total, tone: 'text-white' },
    { label: 'Online', value: summary.online, tone: 'text-green-400' },
    { label: 'Degraded', value: summary.degraded, tone: 'text-amber-400' },
    { label: 'Offline', value: summary.offline, tone: 'text-red-400' },
    { label: 'No key yet', value: (summary.total || 0) - (summary.with_key || 0), tone: 'text-slate-300' },
  ] : [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-400">
          Registered cameras, their health and the API keys edge devices use to authenticate.
        </p>
        <button onClick={openCreate} className="btn-primary text-xs flex items-center gap-1.5">
          <PlusIcon className="w-3.5 h-3.5" /> Register camera
        </button>
      </div>

      {summary && (
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {cards.map(c => (
            <div key={c.label} className="card py-3 px-4">
              <p className="text-[11px] uppercase tracking-wide text-slate-500">{c.label}</p>
              <p className={`text-2xl font-semibold ${c.tone}`}>{c.value ?? 0}</p>
            </div>
          ))}
        </div>
      )}

      {showForm && (
        <WorkspaceSection title={editing ? `Edit camera — ${editing.name}` : 'Register camera'}>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="label" htmlFor="cam-name">Name</label>
              <input id="cam-name" className="input" value={form.name}
                onChange={e => setForm({ ...form, name: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="cam-type">Source type</label>
              <select id="cam-type" className="input" value={form.source_type}
                onChange={e => setForm({ ...form, source_type: e.target.value })}>
                {SOURCE_TYPES.map(t => (
                  <option key={t.value} value={t.value}>{t.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="cam-conn">Connection string</label>
              <input id="cam-conn" className="input" placeholder="0 or rtsp://…"
                value={form.connection_string}
                onChange={e => setForm({ ...form, connection_string: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="cam-desc">Description</label>
              <input id="cam-desc" className="input" value={form.description}
                onChange={e => setForm({ ...form, description: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="cam-classroom">Classroom (optional)</label>
              <select id="cam-classroom" className="input" value={form.classroom}
                onChange={e => setForm({ ...form, classroom: e.target.value })}>
                <option value="">— Unassigned —</option>
                {classrooms.map(c => (
                  <option key={c.id} value={c.id}>{c.code}{c.name ? ` — ${c.name}` : ''}</option>
                ))}
              </select>
            </div>
          </div>
          <label className="flex items-center gap-2 mt-4 text-sm text-slate-300">
            <input type="checkbox" checked={form.is_active}
              onChange={e => setForm({ ...form, is_active: e.target.checked })} />
            Camera is active (edge device may submit frames)
          </label>
          <div className="flex gap-3 mt-4">
            <button onClick={saveCamera} disabled={saving || !form.name.trim()}
              className="btn-primary text-sm disabled:opacity-60">
              {saving ? 'Saving…' : (editing ? 'Save changes' : 'Save camera')}
            </button>
            <button onClick={() => { setShowForm(false); resetForm(); }} className="btn-secondary text-sm">
              Cancel
            </button>
          </div>
        </WorkspaceSection>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {['all', 'online', 'degraded', 'offline', 'unknown'].map(h => (
          <button key={h} onClick={() => setHealthFilter(h)}
            className={`text-xs px-3 py-1.5 rounded-full border transition ${
              healthFilter === h
                ? 'bg-primary-600 border-primary-500 text-white'
                : 'border-slate-700 text-slate-400 hover:text-white hover:border-slate-500'}`}>
            {h === 'all' ? 'All' : HEALTH_LABELS[h]}
          </button>
        ))}
        <input value={search} onChange={e => setSearch(e.target.value)}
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
                <th className="py-3 pr-3">Source</th>
                <th className="py-3 pr-3">Classroom</th>
                <th className="py-3 pr-3">Health</th>
                <th className="py-3 pr-3">Last heartbeat</th>
                <th className="py-3 pr-3">API key</th>
                <th className="py-3 pr-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map(cam => (
                <tr key={cam.id} onClick={() => setSelected(cam)}
                  className="border-b border-slate-800/50 hover:bg-slate-800/40 cursor-pointer">
                  <td className="py-3 pl-4 pr-3">
                    <p className="font-medium text-white">{cam.name}</p>
                    {cam.description && (
                      <p className="text-xs text-slate-500 truncate max-w-[220px]">{cam.description}</p>
                    )}
                  </td>
                  <td className="py-3 pr-3 text-slate-400 text-xs">
                    {SOURCE_TYPES.find(s => s.value === cam.source_type)?.label || cam.source_type}
                    <p className="text-slate-500 font-mono">{cam.connection_string || '—'}</p>
                  </td>
                  <td className="py-3 pr-3 text-slate-400 text-xs">
                    {cam.classroom_name || '—'}
                  </td>
                  <td className="py-3 pr-3">
                    <span className={HEALTH_STYLES[cam.health_status] || 'badge-warning'}>
                      {HEALTH_LABELS[cam.health_status] || cam.health_status}
                    </span>
                    {!cam.is_active && <span className="ml-1 badge-warning">disabled</span>}
                  </td>
                  <td className="py-3 pr-3 text-slate-400 text-xs">{timeAgo(cam.last_heartbeat_at)}</td>
                  <td className="py-3 pr-3 text-xs font-mono text-slate-400">
                    {cam.has_api_key ? `…${cam.api_key_hint || 'issued'}` : 'not issued'}
                  </td>
                  <td className="py-3 pr-4 text-right whitespace-nowrap"
                    onClick={e => e.stopPropagation()}>
                    <button onClick={() => testConnection(cam.id)} disabled={testing[cam.id]}
                      className="btn-secondary text-xs mr-1 disabled:opacity-50">
                      {testing[cam.id] ? 'Testing…' : 'Test'}
                    </button>
                    <button onClick={() => issueKey(cam.id)}
                      className="btn-secondary text-xs inline-flex items-center gap-1">
                      <KeyIcon className="w-3 h-3" /> {cam.has_api_key ? 'Rotate key' : 'Issue key'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Camera detail drawer */}
      {selected && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/50"
          onClick={() => setSelected(null)}>
          <aside className="w-full max-w-md bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5"
            onClick={e => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <VideoCameraIcon className="w-5 h-5 text-primary-400" /> {selected.name}
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  {ADAPTER_LABELS[selected.source_type] || selected.source_type}
                </p>
              </div>
              <button onClick={() => setSelected(null)} className="text-slate-400 hover:text-white"
                aria-label="Close drawer">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            <div className="flex items-center gap-2">
              <span className={HEALTH_STYLES[selected.health_status] || 'badge-warning'}>
                {HEALTH_LABELS[selected.health_status] || selected.health_status}
              </span>
              <span className={selected.is_active ? 'badge-success' : 'badge-warning'}>
                {selected.is_active ? 'Active' : 'Disabled'}
              </span>
            </div>

            <dl className="space-y-2 text-sm">
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Connection</dt>
                <dd className="text-slate-200 font-mono text-xs break-all text-right">
                  {selected.connection_string || '—'}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Classroom</dt>
                <dd className="text-slate-200 text-xs">{selected.classroom_name || '—'}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Last heartbeat</dt>
                <dd className="text-slate-200 text-xs">{fmtDate(selected.last_heartbeat_at)}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">API key</dt>
                <dd className="text-slate-200 text-xs font-mono">
                  {selected.has_api_key ? `…${selected.api_key_hint || 'issued'}` : 'not issued'}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-slate-500">Registered</dt>
                <dd className="text-slate-200 text-xs">{fmtDate(selected.created_at)}</dd>
              </div>
              {selected.description && (
                <div>
                  <dt className="text-slate-500">Description</dt>
                  <dd className="text-slate-300 text-xs mt-1">{selected.description}</dd>
                </div>
              )}
            </dl>

            {apiKeys[selected.id] && (
              <SecretBanner
                title={apiKeys[selected.id].rotated
                  ? 'New API key (copy now — shown once):'
                  : 'API key issued (copy now — shown once):'}
                value={apiKeys[selected.id].api_key}
                onDismiss={() => setApiKeys(prev => {
                  const next = { ...prev };
                  delete next[selected.id];
                  return next;
                })}
              />
            )}

            <div className="grid grid-cols-2 gap-2">
              <button onClick={() => testConnection(selected.id)} disabled={testing[selected.id]}
                className="btn-secondary text-sm disabled:opacity-50">
                {testing[selected.id] ? 'Testing…' : 'Test connection'}
              </button>
              <button onClick={() => issueKey(selected.id)}
                className="btn-primary text-sm flex items-center justify-center gap-1.5">
                <KeyIcon className="w-4 h-4" />
                {selected.has_api_key ? 'Rotate key' : 'Issue key'}
              </button>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <button onClick={() => openEdit(selected)} className="btn-secondary text-sm">Edit</button>
              <button onClick={() => deleteCamera(selected)} disabled={deleting}
                className="btn-secondary text-sm text-red-400 border-red-900 hover:bg-red-900/20 disabled:opacity-50">
                {deleting ? 'Deleting…' : 'Delete'}
              </button>
            </div>
            <p className="text-[11px] text-slate-500">
              Rotating a key requires a recent sign-in. The previous key stops working immediately.
            </p>
          </aside>
        </div>
      )}
    </div>
  );
}

/* ── Classrooms ─────────────────────────────────────────────────── */

/**
 * Classrooms tab — GET/POST /sessions/classrooms/.
 *
 * Contract notes (see report):
 *   - The backend exposes list + create only (no detail/update/delete route),
 *     so edit/archive are not offered here rather than faking no-op buttons.
 *   - POST is restricted to super_admin / school_admin (IsSuperAdmin); other
 *     roles see the list read-only.
 *   - The model has no `building` field — code, name, capacity, external_id.
 */
function ClassroomsTab({ canCreate }) {
  const [classrooms, setClassrooms] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);
  const [form, setForm] = useState({ code: '', name: '', capacity: '', external_id: '' });

  const load = useCallback(() => {
    setLoading(true);
    api.get('/sessions/classrooms/')
      .then(r => {
        setClassrooms(r.data.data?.results || r.data.data || []);
        setError(null);
      })
      .catch(e => setError(errorDetail(e, 'Failed to load classrooms')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  const resetForm = () => setForm({ code: '', name: '', capacity: '', external_id: '' });

  const handleCreate = async (e) => {
    e.preventDefault();
    setFormError(null);
    const code = form.code.trim();
    if (!code) { setFormError('Code is required.'); return; }
    const capacity = form.capacity === '' ? 0 : Number(form.capacity);
    if (!Number.isInteger(capacity) || capacity < 0) {
      setFormError('Capacity must be a whole number of 0 or more.');
      return;
    }
    setSaving(true);
    try {
      const payload = { code, name: form.name.trim(), capacity };
      if (form.external_id.trim()) payload.external_id = form.external_id.trim();
      await api.post('/sessions/classrooms/', payload);
      toast.success(`Classroom ${code} created`);
      resetForm();
      setShowForm(false);
      load();
    } catch (err) {
      const status = err?.response?.status;
      const details = err?.response?.data?.error?.details;
      const first = details ? Object.values(details).flat()[0] : null;
      if (status === 403) {
        setFormError('You do not have permission to create classrooms (requires School Admin).');
      } else if (first) {
        setFormError(String(first));
      } else {
        setFormError(errorDetail(err, 'Could not create classroom'));
      }
    } finally {
      setSaving(false);
    }
  };

  if (loading && !classrooms.length) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-400">
          Rooms available for scheduling sessions and assigning cameras.
        </p>
        {canCreate && (
          <button onClick={() => { setShowForm(v => !v); setFormError(null); }}
            className="btn-primary text-xs flex items-center gap-1.5">
            <PlusIcon className="w-3.5 h-3.5" /> {showForm ? 'Cancel' : 'New classroom'}
          </button>
        )}
      </div>

      {!canCreate && (
        <p className="text-xs text-slate-500">
          Only School Admins can create classrooms. You can view the list here.
        </p>
      )}

      <WorkspaceError message={error} />

      {showForm && canCreate && (
        <WorkspaceSection title="New classroom">
          <form onSubmit={handleCreate} className="space-y-4" noValidate>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div>
                <label className="label" htmlFor="room-code">Code</label>
                <input id="room-code" className="input" value={form.code}
                  placeholder="e.g. LT-101"
                  onChange={e => setForm({ ...form, code: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor="room-name">Name</label>
                <input id="room-name" className="input" value={form.name}
                  placeholder="e.g. Lecture Theatre 101"
                  onChange={e => setForm({ ...form, name: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor="room-cap">Capacity</label>
                <input id="room-cap" type="number" min="0" className="input" value={form.capacity}
                  placeholder="0"
                  onChange={e => setForm({ ...form, capacity: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor="room-ext">External ID (optional)</label>
                <input id="room-ext" className="input" value={form.external_id}
                  placeholder="SMS room ID"
                  onChange={e => setForm({ ...form, external_id: e.target.value })} />
              </div>
            </div>
            {formError && (
              <p className="text-sm text-red-400" role="alert">{formError}</p>
            )}
            <div className="flex gap-3">
              <button type="submit" disabled={saving || !form.code.trim()}
                className="btn-primary text-sm disabled:opacity-60">
                {saving ? 'Creating…' : 'Create classroom'}
              </button>
              <button type="button" onClick={() => { setShowForm(false); resetForm(); setFormError(null); }}
                className="btn-secondary text-sm">
                Cancel
              </button>
            </div>
          </form>
        </WorkspaceSection>
      )}

      {classrooms.length === 0 ? (
        <WorkspaceEmpty icon={BuildingOfficeIcon}
          title="No classrooms yet."
          hint={canCreate ? 'Create a classroom to assign cameras and schedule sessions.' : undefined} />
      ) : (
        <div className="card overflow-x-auto p-0">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-slate-400 text-left border-b border-slate-800">
                <th className="py-3 pl-4 pr-3">Code</th>
                <th className="py-3 pr-3">Name</th>
                <th className="py-3 pr-3">Capacity</th>
                <th className="py-3 pr-3">External ID</th>
                <th className="py-3 pr-4">Created</th>
              </tr>
            </thead>
            <tbody>
              {classrooms.map(c => (
                <tr key={c.id} className="border-b border-slate-800/50">
                  <td className="py-3 pl-4 pr-3 font-mono text-white">{c.code}</td>
                  <td className="py-3 pr-3 text-slate-300">{c.name || '—'}</td>
                  <td className="py-3 pr-3 text-slate-400">{c.capacity ?? 0}</td>
                  <td className="py-3 pr-3 text-slate-400 font-mono text-xs">{c.external_id || '—'}</td>
                  <td className="py-3 pr-4 text-slate-500 text-xs">{fmtDate(c.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/* ── Integrations ───────────────────────────────────────────────── */

const EMPTY_CONNECTION = {
  name: '', adapter_type: 'simulated', base_url: '', timeout_seconds: 30,
  is_active: true, field_mapping: {},
};

function IntegrationsTab() {
  const [connections, setConnections] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [syncing, setSyncing] = useState({});
  const [pushing, setPushing] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(EMPTY_CONNECTION);
  const [saving, setSaving] = useState(false);
  const [diagnostics, setDiagnostics] = useState(null);
  const [diagLoading, setDiagLoading] = useState(false);
  const [rotated, setRotated] = useState(null);
  const [logRefresh, setLogRefresh] = useState(0);

  const load = useCallback(() => {
    setLoading(true);
    api.get('/integration/connections/')
      .then(r => { setConnections(r.data.data?.results || r.data.data || []); setError(null); })
      .catch(() => setError('Failed to load connections'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  const resetForm = () => {
    setForm(EMPTY_CONNECTION);
    setEditing(null);
  };

  const openCreate = () => {
    resetForm();
    setShowForm(true);
  };

  const openEdit = (conn) => {
    setForm({
      name: conn.name || '',
      adapter_type: conn.adapter_type || 'simulated',
      base_url: conn.base_url || '',
      timeout_seconds: conn.timeout_seconds || 30,
      is_active: conn.is_active !== false,
      field_mapping: conn.field_mapping || {},
    });
    setEditing(conn);
    setShowForm(true);
  };

  const setMapping = (key, value) => {
    setForm(prev => {
      const next = { ...prev.field_mapping };
      if (value) next[key] = value;
      else delete next[key];
      return { ...prev, field_mapping: next };
    });
  };

  const saveConnection = async () => {
    if (!form.name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        ...form,
        timeout_seconds: Number(form.timeout_seconds) || 30,
      };
      if (editing) {
        await api.patch(`/integration/connections/${editing.id}/`, payload);
        toast.success('Connection updated');
      } else {
        await api.post('/integration/connections/', payload);
        toast.success('Connection created');
      }
      setShowForm(false);
      resetForm();
      load();
    } catch (e) {
      const body = e?.response?.data?.error?.details || e?.response?.data;
      const details = flattenErrors(body);
      toast.error(details[0] || errorDetail(e, 'Failed to save connection'));
    } finally {
      setSaving(false);
    }
  };

  const deleteConnection = async (conn) => {
    try {
      await api.delete(`/integration/connections/${conn.id}/`);
      toast.success('Connection deleted');
      if (diagnostics?.connection?.id === conn.id) setDiagnostics(null);
      load();
    } catch (e) {
      toast.error(errorDetail(e, 'Failed to delete connection'));
    }
  };

  const checkHealth = async (conn) => {
    try {
      const r = await api.get(`/integration/connections/${conn.id}/health/`);
      const data = r.data.data || {};
      setConnections(prev => prev.map(c => c.id === conn.id
        ? { ...c, connection_status: data.connection_status } : c));
      if (data.connected) {
        toast.success('Connected');
      } else {
        toast.error(data.error || 'Connection failed');
      }
      return data;
    } catch (e) {
      toast.error(errorDetail(e, 'Health check failed'));
      return null;
    }
  };

  const openDiagnostics = async (conn) => {
    setDiagLoading(true);
    setDiagnostics({ connection: conn, loading: true });
    try {
      const r = await api.get(`/integration/connections/${conn.id}/diagnostics/`);
      setDiagnostics(r.data.data);
      load();
    } catch (e) {
      setDiagnostics({ connection: conn, error: errorDetail(e, 'Diagnostics failed') });
    } finally {
      setDiagLoading(false);
    }
  };

  const triggerSync = async (conn) => {
    setSyncing(prev => ({ ...prev, [conn.id]: true }));
    try {
      await api.post(`/integration/connections/${conn.id}/sync/`);
      toast.success('Full sync queued');
    } catch (e) {
      toast.error(errorDetail(e, 'Sync failed to queue'));
    } finally {
      setSyncing(prev => ({ ...prev, [conn.id]: false }));
    }
  };

  const rotateKey = async (conn, credential) => {
    try {
      const r = await api.post(`/integration/connections/${conn.id}/rotate-key/`,
        { credential });
      const data = r.data.data || {};
      setRotated({ ...data, connectionId: conn.id });
      toast.success('Credential rotated — copy it now');
      load();
    } catch (e) {
      if (e?.response?.status === 403) {
        toast.error('Re-authentication required: sign out and back in, then rotate the key.');
      } else {
        toast.error(errorDetail(e, 'Failed to rotate credential'));
      }
    }
  };

  const pushAttendance = async () => {
    setPushing(true);
    try {
      const r = await api.post('/integration/push-attendance/');
      toast.success(`${r.data.data.queued} records queued for push`);
      setLogRefresh(v => v + 1);
    } catch (e) {
      toast.error(errorDetail(e, 'Push failed'));
    } finally {
      setPushing(false);
    }
  };

  if (loading && !connections.length) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} />;

  const adapterHint = ADAPTER_TYPES.find(a => a.value === form.adapter_type)?.hint || '';
  const needsUrl = form.adapter_type === 'rest' || form.adapter_type === 'simulated';

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-400">
          Manage connections to your School Management System.
        </p>
        <div className="flex items-center gap-2">
          <button onClick={openCreate} className="btn-secondary text-xs flex items-center gap-1.5">
            <PlusIcon className="w-3.5 h-3.5" /> New connection
          </button>
          <button onClick={pushAttendance} disabled={pushing}
            className="btn-primary text-xs flex items-center gap-1.5 disabled:opacity-60">
            <ArrowPathIcon className="w-3.5 h-3.5" /> Push Pending Attendance
          </button>
        </div>
      </div>

      {showForm && (
        <WorkspaceSection title={editing ? `Edit connection — ${editing.name}` : 'New SMS connection'}>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="label" htmlFor="conn-name">Name</label>
              <input id="conn-name" className="input" value={form.name}
                placeholder="e.g. Primary SIS"
                onChange={e => setForm({ ...form, name: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="conn-adapter">Adapter</label>
              <select id="conn-adapter" className="input" value={form.adapter_type}
                onChange={e => setForm({ ...form, adapter_type: e.target.value })}>
                {ADAPTER_TYPES.map(a => (
                  <option key={a.value} value={a.value}>{a.label}</option>
                ))}
              </select>
              {adapterHint && <p className="text-[11px] text-slate-500 mt-1">{adapterHint}</p>}
            </div>
            <div>
              <label className="label" htmlFor="conn-url">
                Base URL {needsUrl ? '' : '(optional)'}
              </label>
              <input id="conn-url" className="input" placeholder="https://sis.example.edu"
                value={form.base_url}
                onChange={e => setForm({ ...form, base_url: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="conn-timeout">Timeout (seconds)</label>
              <input id="conn-timeout" type="number" min={5} max={300} className="input"
                value={form.timeout_seconds}
                onChange={e => setForm({ ...form, timeout_seconds: e.target.value })} />
            </div>
          </div>

          <label className="flex items-center gap-2 mt-4 text-sm text-slate-300">
            <input type="checkbox" checked={form.is_active}
              onChange={e => setForm({ ...form, is_active: e.target.checked })} />
            Connection is enabled
          </label>

          <div className="mt-5">
            <p className="text-sm font-medium text-white">Field mapping</p>
            <p className="text-[11px] text-slate-500 mb-2">
              Map your SMS field names to FaceTrack fields. Leave a row blank when your SMS already
              uses the FaceTrack name.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {MAPPING_FIELDS.map(f => (
                <div key={f.key}>
                  <label className="label text-[11px]" htmlFor={`map-${f.key}`}>
                    {f.label} <span className="text-slate-600">({f.key})</span>
                  </label>
                  <input id={`map-${f.key}`} className="input text-xs"
                    placeholder={`SMS field for ${f.key}`}
                    value={form.field_mapping?.[f.key] || ''}
                    onChange={e => setMapping(f.key, e.target.value)} />
                </div>
              ))}
            </div>
          </div>

          <div className="flex gap-3 mt-4">
            <button onClick={saveConnection} disabled={saving || !form.name.trim()}
              className="btn-primary text-sm disabled:opacity-60">
              {saving ? 'Saving…' : (editing ? 'Save changes' : 'Create connection')}
            </button>
            <button onClick={() => { setShowForm(false); resetForm(); }} className="btn-secondary text-sm">
              Cancel
            </button>
          </div>
        </WorkspaceSection>
      )}

      {connections.length === 0 ? (
        <WorkspaceEmpty icon={LinkIcon} title="No SMS connections configured."
          hint="Create a connection to sync students, courses and attendance with your school system." />
      ) : (
        <div className="space-y-4">
          {connections.map(conn => (
            <div key={conn.id} className="card">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="flex items-center gap-3">
                  <LinkIcon className="w-8 h-8 text-primary-400 flex-shrink-0" />
                  <div>
                    <p className="font-medium text-white flex items-center gap-2">
                      {conn.name}
                      {!conn.is_active && <span className="badge-warning">disabled</span>}
                    </p>
                    <p className="text-xs text-slate-400">
                      {ADAPTER_LABELS[conn.adapter_type] || conn.adapter_type} ·{' '}
                      {conn.base_url || 'in-process demo'}
                    </p>
                    <p className="text-[11px] text-slate-500 mt-0.5">
                      {conn.has_api_key ? `API key …${conn.api_key_hint}` : 'No API key stored'}
                      {conn.last_checked_at ? ` · checked ${timeAgo(conn.last_checked_at)}` : ''}
                      {Object.keys(conn.field_mapping || {}).length
                        ? ` · ${Object.keys(conn.field_mapping).length} mapped field(s)` : ''}
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {conn.connection_status === 'active'
                    ? <CheckCircleIcon className="w-5 h-5 text-green-400" />
                    : conn.connection_status === 'error'
                      ? <XCircleIcon className="w-5 h-5 text-red-400" />
                      : <span className="w-5 h-5 rounded-full bg-slate-600" />}
                  <button onClick={() => checkHealth(conn)} className="btn-secondary text-xs">
                    Check
                  </button>
                  <button onClick={() => openDiagnostics(conn)} className="btn-secondary text-xs flex items-center gap-1">
                    <WrenchScrewdriverIcon className="w-3.5 h-3.5" /> Diagnostics
                  </button>
                  <button onClick={() => triggerSync(conn)} disabled={syncing[conn.id] || !conn.is_active}
                    className="btn-primary text-xs flex items-center gap-1 disabled:opacity-50">
                    <ArrowPathIcon className={`w-3 h-3 ${syncing[conn.id] ? 'animate-spin' : ''}`} />
                    {syncing[conn.id] ? 'Syncing…' : 'Full Sync'}
                  </button>
                  <button onClick={() => openEdit(conn)} className="btn-secondary text-xs">Edit</button>
                  <button onClick={() => deleteConnection(conn)}
                    className="btn-secondary text-xs text-red-400 border-red-900 hover:bg-red-900/20">
                    Delete
                  </button>
                </div>
              </div>

              {rotated?.connectionId === conn.id && (
                <SecretBanner
                  title={`New ${rotated.credential === 'webhook_secret' ? 'webhook secret' : 'API key'} (copy now — shown once):`}
                  value={rotated.value}
                  onDismiss={() => setRotated(null)}
                />
              )}
            </div>
          ))}
        </div>
      )}

      {diagnostics && (
        <WorkspaceSection
          title={`Diagnostics — ${diagnostics.connection?.name || 'connection'}`}
          action={
            <button onClick={() => setDiagnostics(null)} className="text-slate-400 hover:text-white"
              aria-label="Close diagnostics">
              <XMarkIcon className="w-4 h-4" />
            </button>
          }
        >
          {diagnostics.loading || diagLoading ? (
            <LoadingSpinner className="h-24" />
          ) : diagnostics.error ? (
            <WorkspaceError message={diagnostics.error} />
          ) : (
            <div className="space-y-4">
              <div className={`flex items-start gap-2 rounded-lg px-3 py-2 text-sm ${
                diagnostics.healthy
                  ? 'bg-green-900/20 border border-green-800 text-green-300'
                  : 'bg-red-900/20 border border-red-900 text-red-300'}`}>
                {diagnostics.healthy
                  ? <CheckCircleIcon className="w-5 h-5 flex-shrink-0" />
                  : <ExclamationTriangleIcon className="w-5 h-5 flex-shrink-0" />}
                <span>
                  {diagnostics.healthy
                    ? 'Connection healthy — the SMS responded to the health check.'
                    : (diagnostics.error || 'Connection unhealthy.')}
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {(diagnostics.checks || []).map(check => (
                  <div key={check.key} className="flex items-start gap-2 text-xs">
                    {check.ok
                      ? <CheckCircleIcon className="w-4 h-4 text-green-400 flex-shrink-0 mt-0.5" />
                      : <XCircleIcon className="w-4 h-4 text-red-400 flex-shrink-0 mt-0.5" />}
                    <div>
                      <p className="text-slate-200 capitalize">{check.key.replace(/_/g, ' ')}</p>
                      <p className="text-slate-500 break-all">{check.detail}</p>
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button onClick={() => rotateKey(diagnostics.connection, 'api_key')}
                  className="btn-secondary text-xs flex items-center gap-1">
                  <KeyIcon className="w-3.5 h-3.5" /> Rotate API key
                </button>
                <button onClick={() => rotateKey(diagnostics.connection, 'webhook_secret')}
                  className="btn-secondary text-xs flex items-center gap-1">
                  <KeyIcon className="w-3.5 h-3.5" /> Rotate webhook secret
                </button>
                <button onClick={() => openDiagnostics(diagnostics.connection)}
                  className="btn-secondary text-xs flex items-center gap-1">
                  <ArrowPathIcon className="w-3.5 h-3.5" /> Re-check
                </button>
              </div>

              {rotated?.connectionId === diagnostics.connection?.id && (
                <SecretBanner
                  title={`New ${rotated.credential === 'webhook_secret' ? 'webhook secret' : 'API key'} (copy now — shown once):`}
                  value={rotated.value}
                  onDismiss={() => setRotated(null)}
                />
              )}

              {(diagnostics.recent_failures || []).length > 0 && (
                <div>
                  <p className="text-sm font-medium text-white mb-2">
                    Recent push failures ({diagnostics.failed_log_count || diagnostics.recent_failures.length})
                  </p>
                  <div className="space-y-2">
                    {diagnostics.recent_failures.slice(0, 5).map(log => (
                      <div key={log.id}
                        className="bg-red-900/20 border border-red-900/50 rounded-lg px-3 py-2 text-xs">
                        <div className="flex justify-between text-slate-300">
                          <span>{log.student_id} — {log.course_code}</span>
                          <span className="text-slate-500">attempt {log.attempt_count}</span>
                        </div>
                        <p className="text-red-400 mt-0.5 break-words">{log.error_message}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {(diagnostics.recent_runs || []).length > 0 && (
                <div>
                  <p className="text-sm font-medium text-white mb-2">Recent sync runs</p>
                  <div className="space-y-1 text-xs">
                    {diagnostics.recent_runs.map(run => (
                      <div key={run.id} className="flex items-center justify-between gap-3 text-slate-400">
                        <span className="capitalize">{run.run_type?.replace('_', ' ')}</span>
                        <span className={`badge-${
                          run.status === 'success' ? 'success' :
                          run.status === 'failed' ? 'danger' : 'warning'}`}>
                          {run.status}
                        </span>
                        <span>{fmtDate(run.started_at)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </WorkspaceSection>
      )}

      <SyncRunHistory refreshKey={logRefresh} />
      <SyncLogPanel refreshKey={logRefresh} />
    </div>
  );
}

function SyncRunHistory({ refreshKey }) {
  const [runs, setRuns] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    api.get('/integration/sync-runs/')
      .then(r => setRuns(r.data.data?.results || []))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load, refreshKey]);

  if (loading && !runs.length) return null;
  if (!runs.length) return null;

  return (
    <WorkspaceSection title="Recent Sync Runs">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-slate-400 text-left border-b border-slate-800">
              <th className="pb-2 pr-4">Connection</th>
              <th className="pb-2 pr-4">Type</th>
              <th className="pb-2 pr-4">Status</th>
              <th className="pb-2 pr-4">Fetched</th>
              <th className="pb-2 pr-4">Created</th>
              <th className="pb-2 pr-4">Updated</th>
              <th className="pb-2 pr-4">Errors</th>
              <th className="pb-2">Started</th>
            </tr>
          </thead>
          <tbody>
            {runs.slice(0, 10).map(run => (
              <tr key={run.id} className="border-b border-slate-800/50">
                <td className="py-2 pr-4 text-slate-300">{run.connection_name || '—'}</td>
                <td className="py-2 pr-4 text-white capitalize">
                  {run.run_type?.replace('_', ' ')}
                </td>
                <td className="py-2 pr-4">
                  <span className={`badge-${
                    run.status === 'success' ? 'success' :
                    run.status === 'failed' ? 'danger' : 'warning'}`}>
                    {run.status}
                  </span>
                  {run.error_detail && (
                    <p className="text-[11px] text-red-400 mt-0.5 max-w-[260px] truncate"
                      title={run.error_detail}>{run.error_detail}</p>
                  )}
                </td>
                <td className="py-2 pr-4 text-slate-400">{run.records_fetched ?? 0}</td>
                <td className="py-2 pr-4 text-slate-400">{run.records_created}</td>
                <td className="py-2 pr-4 text-slate-400">{run.records_updated}</td>
                <td className="py-2 pr-4 text-red-400">{run.records_failed || 0}</td>
                <td className="py-2 text-slate-400 text-xs">{fmtDate(run.started_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </WorkspaceSection>
  );
}

const LOG_STATUSES = ['all', 'failed', 'pending', 'retrying', 'success'];

function SyncLogPanel({ refreshKey }) {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [logStatus, setLogStatus] = useState('failed');
  const [search, setSearch] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    const params = new URLSearchParams();
    if (logStatus !== 'all') params.set('status', logStatus);
    if (search.trim()) params.set('search', search.trim());
    api.get(`/integration/sync-logs/?${params.toString()}`)
      .then(r => setLogs(r.data.data?.results || []))
      .catch(() => setLogs([]))
      .finally(() => setLoading(false));
  }, [logStatus, search]);

  useEffect(() => {
    const t = setTimeout(load, search ? 300 : 0);
    return () => clearTimeout(t);
  }, [load, refreshKey, search]);

  return (
    <WorkspaceSection
      title="Attendance Push Logs"
      action={
        <button onClick={load} className="btn-secondary text-xs flex items-center gap-1">
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      }
    >
      <div className="flex flex-wrap items-center gap-2 mb-3">
        {LOG_STATUSES.map(s => (
          <button key={s} onClick={() => setLogStatus(s)}
            className={`text-xs px-3 py-1.5 rounded-full border transition ${
              logStatus === s
                ? 'bg-primary-600 border-primary-500 text-white'
                : 'border-slate-700 text-slate-400 hover:text-white hover:border-slate-500'}`}>
            {s === 'all' ? 'All' : s}
          </button>
        ))}
        <input value={search} onChange={e => setSearch(e.target.value)}
          placeholder="Student or course…" className="input text-xs ml-auto w-44" />
      </div>

      {loading && !logs.length ? (
        <LoadingSpinner className="h-16" />
      ) : logs.length === 0 ? (
        <p className="text-sm text-slate-500 py-4">
          No {logStatus === 'all' ? '' : logStatus} push logs.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-slate-400 text-left border-b border-slate-800">
                <th className="pb-2 pr-4">Student</th>
                <th className="pb-2 pr-4">Course</th>
                <th className="pb-2 pr-4">Status</th>
                <th className="pb-2 pr-4">Attempts</th>
                <th className="pb-2 pr-4">Last attempt</th>
                <th className="pb-2">Error</th>
              </tr>
            </thead>
            <tbody>
              {logs.slice(0, 20).map(log => (
                <tr key={log.id} className="border-b border-slate-800/50">
                  <td className="py-2 pr-4 text-white">{log.student_id}</td>
                  <td className="py-2 pr-4 text-slate-300">{log.course_code}</td>
                  <td className="py-2 pr-4">
                    <span className={`badge-${
                      log.sync_status === 'success' ? 'success' :
                      log.sync_status === 'failed' ? 'danger' : 'warning'}`}>
                      {log.sync_status}
                    </span>
                  </td>
                  <td className="py-2 pr-4 text-slate-400">{log.attempt_count}</td>
                  <td className="py-2 pr-4 text-slate-400 text-xs">{timeAgo(log.last_attempt_at)}</td>
                  <td className="py-2 text-red-400 text-xs max-w-[280px] truncate"
                    title={log.error_message || ''}>{log.error_message || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </WorkspaceSection>
  );
}
