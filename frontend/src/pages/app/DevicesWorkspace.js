import React, { useCallback, useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  KeyIcon, ArrowPathIcon, LinkIcon, CheckCircleIcon, XCircleIcon,
  PlusIcon, XMarkIcon, ExclamationTriangleIcon, WrenchScrewdriverIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import {
  WorkspaceHeader, WorkspaceTabs, WorkspaceSection, WorkspaceError, WorkspaceEmpty,
} from '../../components/common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';
import CameraFleetPanel, { errorDetail, flattenErrors } from '../../components/devices/CameraFleetPanel';
import ClassroomCrudPanel from '../../components/devices/ClassroomCrudPanel';
import CameraDiagnosticsPanel from '../../components/devices/CameraDiagnosticsPanel';

/**
 * /devices & /app/devices — Camera Fleet, 5-State Health, Dual-Key Rotation,
 * Multi-Camera Classroom Mapping & Full Classroom CRUD (Phase 5).
 *
 * Tabs:
 *   cameras      — 5-state TTL health, activate/deactivate, dual-key grace rotation
 *   classrooms   — full classroom CRUD + multi-camera mapping & deduplication notes
 *   diagnostics  — institution-scoped fleet diagnostics & read-only recognition/logs/
 *   integrations — SMS connector CRUD, adapter selection, field mapping,
 *                  diagnostics, sync runs and per-record sync logs
 */

export default function DevicesWorkspace() {
  const { user } = useSelector(s => s.auth);
  const { tab: tabParam } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const canDevices = hasPermission(user, 'can_manage_devices');
  const canIntegrations = hasPermission(user, 'can_manage_integrations');
  const [diagCameraId, setDiagCameraId] = useState('');

  // Preserve whichever prefix the user navigated to (/devices or /app/devices)
  const basePath = location.pathname.startsWith('/devices') ? '/devices' : '/app/devices';

  const tabs = [
    ...(canDevices ? [{ key: 'cameras', label: 'Cameras' }] : []),
    ...(canDevices ? [{ key: 'classrooms', label: 'Classrooms' }] : []),
    ...(canDevices ? [{ key: 'diagnostics', label: 'Diagnostics' }] : []),
    ...(canIntegrations ? [{ key: 'integrations', label: 'Integrations' }] : []),
  ];
  const valid = tabs.some(t => t.key === tabParam);
  const tab = valid ? tabParam : (tabs[0]?.key || 'cameras');

  const changeTab = (key) => {
    navigate(`${basePath}/${key}`, { replace: true });
  };

  const openCameraDiagnostics = (cameraId) => {
    setDiagCameraId(cameraId || '');
    navigate(`${basePath}/diagnostics`);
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
        description="Camera fleet 5-state health, dual-key grace rotation, classroom mapping & CRUD, diagnostics, and SMS integrations."
      />
      <WorkspaceTabs tabs={tabs} active={tab} onChange={changeTab} />
      {tab === 'cameras' && <CameraFleetPanel onOpenDiagnostics={openCameraDiagnostics} />}
      {tab === 'classrooms' && <ClassroomCrudPanel />}
      {tab === 'diagnostics' && <CameraDiagnosticsPanel initialCameraId={diagCameraId} />}
      {tab === 'integrations' && <IntegrationsTab />}
    </div>
  );
}

/* ── shared integration helpers ─────────────────────────────────── */

const ADAPTER_TYPES = [
  { value: 'rest', label: 'REST API', hint: 'External School Management System over HTTP.' },
  { value: 'simulated', label: 'Simulated SMS (Demo)', hint: 'In-repo demo SMS service.' },
  { value: 'csv', label: 'CSV / File Import', hint: 'Bulk file import — no live endpoint.' },
  { value: 'mock', label: 'Mock (Testing)', hint: 'Empty stub that always succeeds.' },
];

const ADAPTER_LABELS = Object.fromEntries(ADAPTER_TYPES.map(a => [a.value, a.label]));

const EMPTY_CONNECTION = {
  name: '', adapter_type: 'simulated', base_url: '', timeout_seconds: 30,
  is_active: true, field_mapping: {},
};

const MAPPING_FIELDS = [
  { key: 'student_id', label: 'Student number' },
  { key: 'first_name', label: 'First name' },
  { key: 'last_name', label: 'Last name' },
  { key: 'email', label: 'Email' },
  { key: 'department_name', label: 'Department' },
  { key: 'course_code', label: 'Course code' },
  { key: 'title', label: 'Course title' },
];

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
  return (
    <div className="mt-3 p-3 bg-yellow-900/30 border border-yellow-700 rounded-lg text-sm">
      <div className="flex items-start justify-between gap-3">
        <p className="text-yellow-300 font-medium mb-1">{title}</p>
        {onDismiss && (
          <button type="button" onClick={onDismiss} className="text-yellow-400 hover:text-yellow-200" aria-label="Dismiss">
            <XMarkIcon className="w-4 h-4" />
          </button>
        )}
      </div>
      <code className="text-yellow-200 break-all text-xs block">{value}</code>
    </div>
  );
}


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
