import React, { useCallback, useEffect, useState } from 'react';
import {
  LinkIcon, ArrowPathIcon, CheckCircleIcon, XCircleIcon,
  ExclamationTriangleIcon, ShieldCheckIcon, CodeBracketIcon, PlusIcon, XMarkIcon,
} from '@heroicons/react/24/outline';
import toast from 'react-hot-toast';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceEmpty, WorkspaceError } from '../common/WorkspaceHeader';

const ADAPTER_TYPES = [
  { value: 'simulated', label: 'Simulated SMS (Demo)' },
  { value: 'rest', label: 'REST API' },
  { value: 'mock', label: 'Mock / Testing' },
  { value: 'csv', label: 'CSV / File Import' },
];

/**
 * Phase 3 — SMS Connectors, Canonical JSON Mapping Config, Dry-Run Diff Preview,
 * max_enrollment_drop_pct Hold Guard & Batched Sync Apply.
 */
export default function ConnectorsSyncPanel({ onDataChanged }) {
  const [connections, setConnections] = useState([]);
  const [syncRuns, setSyncRuns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showCreate, setShowCreate] = useState(false);
  const [savingConn, setSavingConn] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [pushing, setPushing] = useState(false);
  const [newConn, setNewConn] = useState({
    name: '',
    adapter_type: 'simulated',
    base_url: 'http://localhost:8001',
    max_enrollment_drop_pct: 25,
    auth_scheme: 'bearer',
    auth_username: '',
    verify_tls: true,
  });

  // Mapping config drawer state
  const [mappingConn, setMappingConn] = useState(null);
  const [mappingJson, setMappingJson] = useState('');
  const [dropPctInput, setDropPctInput] = useState(25);
  const [mappingSchema, setMappingSchema] = useState(null);
  const [mappingValidation, setMappingValidation] = useState(null);
  const [savingMapping, setSavingMapping] = useState(false);

  // Dry-run preview & hold guard state
  const [previewByConn, setPreviewByConn] = useState({});
  const [holdAlertByConn, setHoldAlertByConn] = useState({});
  const [dropGuardByConn, setDropGuardByConn] = useState({});

  const loadAll = useCallback(() => {
    setLoading(true);
    setError(null);
    Promise.all([
      api.get('/integration/connections/'),
      api.get('/integration/sync-runs/').catch(() => ({ data: { data: { results: [] } } })),
      api.get('/integration/canonical-schema/').catch(() => ({ data: { data: null } })),
    ])
      .then(([connRes, runsRes, schemaRes]) => {
        const conns = connRes.data?.data?.results ?? connRes.data?.results ?? (Array.isArray(connRes.data?.data) ? connRes.data.data : []);
        const runs = runsRes.data?.data?.results ?? runsRes.data?.results ?? [];
        setConnections(conns);
        setSyncRuns(runs);
        setMappingSchema(schemaRes.data?.data || null);
        const guardInit = {};
        conns.forEach((c) => { guardInit[c.id] = c.max_enrollment_drop_pct ?? 25; });
        setDropGuardByConn((prev) => ({ ...guardInit, ...prev }));
      })
      .catch((err) => setError(extractApiErrorSync(err, 'Failed to load SMS connectors')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { loadAll(); }, [loadAll]);

  const handleCreateConnection = async (e) => {
    e.preventDefault();
    setSavingConn(true);
    try {
      const payload = {
        name: newConn.name.trim(),
        adapter_type: newConn.adapter_type,
        base_url: newConn.adapter_type === 'mock' || newConn.adapter_type === 'csv' ? '' : newConn.base_url.trim(),
        max_enrollment_drop_pct: Number(newConn.max_enrollment_drop_pct ?? 25),
        is_active: true,
        field_mapping: mappingSchema?.default_mapping_config || {},
      };
      if (newConn.adapter_type === 'rest') {
        payload.auth_scheme = newConn.auth_scheme;
        payload.auth_username = (newConn.auth_username || '').trim();
        payload.verify_tls = newConn.verify_tls !== false;
      }
      await api.post('/integration/connections/', payload);
      toast.success(`Connector "${payload.name}" created`);
      setNewConn({ name: '', adapter_type: 'simulated', base_url: 'http://localhost:8001', max_enrollment_drop_pct: 25, auth_scheme: 'bearer', auth_username: '', verify_tls: true });
      setShowCreate(false);
      loadAll();
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not create SMS connector'));
    } finally {
      setSavingConn(false);
    }
  };

  const openMappingDrawer = (conn) => {
    setMappingConn(conn);
    const existing = conn.field_mapping && Object.keys(conn.field_mapping).length > 0
      ? conn.field_mapping
      : (mappingSchema?.default_mapping_config || {});
    setMappingJson(JSON.stringify(existing, null, 2));
    setDropPctInput(conn.max_enrollment_drop_pct ?? 25);
    setMappingValidation(null);
  };

  const handleValidateMapping = async () => {
    if (!mappingConn) return;
    let parsed;
    try {
      parsed = JSON.parse(mappingJson || '{}');
    } catch {
      toast.error('Invalid JSON syntax in mapping config');
      return;
    }
    setSavingMapping(true);
    try {
      const r = await api.post(`/integration/connections/${mappingConn.id}/validate-mapping/`, {
        field_mapping: parsed,
      });
      const result = r.data?.data || r.data;
      setMappingValidation(result);
      toast.success(`Mapping valid (${result.mapping_mode} mode)`);
    } catch (err) {
      const body = err?.response?.data;
      setMappingValidation({ valid: false, errors: body?.error?.details?.errors || [body?.detail || 'Validation failed'] });
      toast.error('Mapping config is invalid');
    } finally {
      setSavingMapping(false);
    }
  };

  const handleSaveMapping = async () => {
    if (!mappingConn) return;
    let parsed;
    try {
      parsed = JSON.parse(mappingJson || '{}');
    } catch {
      toast.error('Invalid JSON syntax in mapping config');
      return;
    }
    setSavingMapping(true);
    try {
      await api.patch(`/integration/connections/${mappingConn.id}/`, {
        field_mapping: parsed,
        max_enrollment_drop_pct: Number(dropPctInput ?? 25),
      });
      toast.success('Canonical mapping config & drop guard saved');
      setMappingConn(null);
      loadAll();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not save mapping config'));
    } finally {
      setSavingMapping(false);
    }
  };

  const handleHealthCheck = async (conn) => {
    setBusyId(`health-${conn.id}`);
    try {
      const r = await api.get(`/integration/connections/${conn.id}/health/`);
      const d = r.data?.data || r.data;
      setConnections((prev) => prev.map((c) => (c.id === conn.id ? { ...c, connection_status: d.connection_status } : c)));
      toast.success(d.connected ? 'SMS connection healthy' : 'SMS health check failed');
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Health check failed'));
    } finally {
      setBusyId(null);
    }
  };

  const handleDryRun = async (conn) => {
    setBusyId(`dry-${conn.id}`);
    try {
      const threshold = Number(dropGuardByConn[conn.id] ?? conn.max_enrollment_drop_pct ?? 25);
      const r = await api.post(`/integration/connections/${conn.id}/dry-run/`, {
        max_enrollment_drop_pct: threshold,
      });
      const data = r.data?.data || r.data;
      setPreviewByConn((prev) => ({ ...prev, [conn.id]: data }));
      setHoldAlertByConn((prev) => ({ ...prev, [conn.id]: data.hold_triggered ? data.hold_reason : null }));
      toast.success(
        data.hold_triggered
          ? 'Dry-run complete — enrollment drop guard triggered!'
          : 'Dry-run diff preview ready (zero DB writes)'
      );
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Dry-run preview failed'));
    } finally {
      setBusyId(null);
    }
  };

  const handleApplySync = async (conn, forceOverrideHold = false) => {
    setBusyId(`sync-${conn.id}`);
    try {
      const threshold = Number(dropGuardByConn[conn.id] ?? conn.max_enrollment_drop_pct ?? 25);
      const r = await api.post(`/integration/connections/${conn.id}/sync/`, {
        synchronous: true,
        max_enrollment_drop_pct: threshold,
        force_override_hold: forceOverrideHold,
      });
      const data = r.data?.data || r.data;
      if (data.status === 'held') {
        setHoldAlertByConn((prev) => ({ ...prev, [conn.id]: data.hold_reason || 'Sync held by enrollment drop guard.' }));
        toast.error('Sync held: enrollment drop exceeded safety guard');
      } else {
        setHoldAlertByConn((prev) => ({ ...prev, [conn.id]: null }));
        setPreviewByConn((prev) => ({ ...prev, [conn.id]: null }));
        toast.success(`Canonical sync applied: +${data.records_created || 0} created, ${data.records_updated || 0} updated`);
        loadAll();
        onDataChanged?.();
      }
    } catch (err) {
      const body = err?.response?.data;
      const details = body?.error?.details || body?.data || body;
      if (err?.response?.status === 409 || details?.status === 'held') {
        setHoldAlertByConn((prev) => ({
          ...prev,
          [conn.id]: details?.hold_reason || details?.detail || 'Sync held because incoming enrollment drop exceeded the configured guard.',
        }));
        toast.error('Sync held by enrollment drop safety guard');
        loadAll();
      } else {
        toast.error(await extractApiErrorSync(err, 'Sync failed'));
      }
    } finally {
      setBusyId(null);
    }
  };

  const handlePushAttendance = async () => {
    setPushing(true);
    try {
      const r = await api.post('/integration/push-attendance/');
      const d = r.data?.data || r.data;
      toast.success(`${d.queued || 0} pending attendance record(s) queued for push`);
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not push attendance'));
    } finally {
      setPushing(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} onRetry={loadAll} />;

  return (
    <div className="space-y-6" data-testid="connectors-sync-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-white">SMS Connectors &amp; Canonical Sync Hub</h2>
          <p className="text-sm text-slate-400">
            Configure connectors, edit 5-DTO JSON mappings, run dry-run diff previews, and apply guarded batched syncs.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handlePushAttendance}
            disabled={pushing}
            className="btn-secondary text-sm flex items-center gap-2"
          >
            <ArrowPathIcon className={`w-4 h-4 ${pushing ? 'animate-spin' : ''}`} />
            Push Pending Attendance
          </button>
          <button
            type="button"
            onClick={() => setShowCreate((v) => !v)}
            className="btn-primary text-sm flex items-center gap-1.5"
            data-testid="add-sms-connector-btn"
          >
            <PlusIcon className="w-4 h-4" /> {showCreate ? 'Cancel' : 'Add SMS Connector'}
          </button>
        </div>
      </div>

      {/* Add Connector Form */}
      {showCreate && (
        <form onSubmit={handleCreateConnection} className="card space-y-4" data-testid="create-sms-connector-form">
          <h3 className="font-semibold text-white">New SMS Connector</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="sms-name">Connector name</label>
              <input
                id="sms-name"
                required
                className="input text-sm"
                placeholder="University Banner SIS"
                value={newConn.name}
                onChange={(e) => setNewConn((p) => ({ ...p, name: e.target.value }))}
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="sms-adapter">Adapter type</label>
              <select
                id="sms-adapter"
                className="input text-sm"
                value={newConn.adapter_type}
                onChange={(e) => setNewConn((p) => ({ ...p, adapter_type: e.target.value }))}
              >
                {ADAPTER_TYPES.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="sms-url">Base URL</label>
              <input
                id="sms-url"
                className="input text-sm"
                placeholder="https://sms.university.edu"
                disabled={newConn.adapter_type === 'mock' || newConn.adapter_type === 'csv'}
                value={newConn.base_url}
                onChange={(e) => setNewConn((p) => ({ ...p, base_url: e.target.value }))}
              />
            </div>
            {newConn.adapter_type === 'rest' && (
              <>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sms-auth">Auth scheme</label>
                  <select
                    id="sms-auth"
                    className="input text-sm"
                    value={newConn.auth_scheme}
                    onChange={(e) => setNewConn((p) => ({ ...p, auth_scheme: e.target.value }))}
                  >
                    <option value="bearer">Bearer token</option>
                    <option value="api_key">API key header (X-API-Key)</option>
                    <option value="basic">HTTP Basic (username + key)</option>
                  </select>
                </div>
                {newConn.auth_scheme === 'basic' && (
                  <div>
                    <label className="block text-xs text-slate-400 mb-1" htmlFor="sms-username">API username</label>
                    <input
                      id="sms-username"
                      className="input text-sm"
                      placeholder="sis-service-account"
                      value={newConn.auth_username}
                      onChange={(e) => setNewConn((p) => ({ ...p, auth_username: e.target.value }))}
                    />
                  </div>
                )}
                <div className="flex items-end pb-2">
                  <label className="flex items-center gap-2 text-xs text-slate-300" htmlFor="sms-verify-tls">
                    <input
                      id="sms-verify-tls"
                      type="checkbox"
                      checked={newConn.verify_tls !== false}
                      onChange={(e) => setNewConn((p) => ({ ...p, verify_tls: e.target.checked }))}
                    />
                    Verify school TLS certificate
                  </label>
                </div>
              </>
            )}
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="sms-drop-guard">
                Max enrollment drop (%)
              </label>
              <input
                id="sms-drop-guard"
                type="number"
                min="0"
                max="100"
                step="1"
                className="input text-sm"
                value={newConn.max_enrollment_drop_pct}
                onChange={(e) => setNewConn((p) => ({ ...p, max_enrollment_drop_pct: e.target.value }))}
              />
            </div>
          </div>
          <button type="submit" disabled={savingConn} className="btn-primary text-sm">
            {savingConn ? 'Creating...' : 'Save Connector'}
          </button>
        </form>
      )}

      {/* Connectors List */}
      {connections.length === 0 ? (
        <WorkspaceEmpty
          title="No SMS connectors configured"
          description="Add a Simulated, REST, Mock, or CSV connector to preview and sync academic data."
        />
      ) : (
        <div className="space-y-4">
          {connections.map((conn) => {
            const preview = previewByConn[conn.id];
            const holdMsg = holdAlertByConn[conn.id];
            const guardVal = dropGuardByConn[conn.id] ?? conn.max_enrollment_drop_pct ?? 25;

            return (
              <div key={conn.id} className="card space-y-4" data-testid={`sms-connector-${conn.id}`}>
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div className="flex items-center gap-3 min-w-0">
                    <LinkIcon className="w-7 h-7 text-primary-400 flex-shrink-0" />
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <p className="font-semibold text-white">{conn.name}</p>
                        <span className="badge-info">{conn.adapter_type}</span>
                        {conn.connection_status === 'active' ? (
                          <span className="inline-flex items-center gap-1 text-xs text-green-400">
                            <CheckCircleIcon className="w-4 h-4" /> Healthy
                          </span>
                        ) : conn.connection_status === 'error' ? (
                          <span className="inline-flex items-center gap-1 text-xs text-red-400">
                            <XCircleIcon className="w-4 h-4" /> Error
                          </span>
                        ) : (
                          <span className="text-xs text-slate-400">{conn.connection_status || 'Unchecked'}</span>
                        )}
                      </div>
                      <p className="text-xs text-slate-400 mt-0.5 truncate">
                        {conn.base_url || 'Local / file adapter'} · Canonical mapping:{' '}
                        {conn.field_mapping && Object.keys(conn.field_mapping).length > 0 ? 'Configured' : 'Default'}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <div className="flex items-center gap-1.5 bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1">
                      <label className="text-[11px] text-slate-400" htmlFor={`drop-guard-${conn.id}`}>
                        Drop guard %
                      </label>
                      <input
                        id={`drop-guard-${conn.id}`}
                        type="number"
                        min="0"
                        max="100"
                        aria-label={`Max enrollment drop percent for ${conn.name}`}
                        value={guardVal}
                        onChange={(e) => setDropGuardByConn((prev) => ({ ...prev, [conn.id]: e.target.value }))}
                        className="w-14 bg-transparent text-xs text-white text-right focus:outline-none"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => openMappingDrawer(conn)}
                      className="btn-secondary text-xs flex items-center gap-1"
                    >
                      <CodeBracketIcon className="w-3.5 h-3.5" /> JSON Mapping
                    </button>
                    <button
                      type="button"
                      onClick={() => handleHealthCheck(conn)}
                      disabled={busyId === `health-${conn.id}`}
                      className="btn-secondary text-xs"
                    >
                      Check Health
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDryRun(conn)}
                      disabled={busyId === `dry-${conn.id}`}
                      className="btn-secondary text-xs flex items-center gap-1"
                      data-testid={`dry-run-btn-${conn.id}`}
                    >
                      <ShieldCheckIcon className="w-3.5 h-3.5" />
                      {busyId === `dry-${conn.id}` ? 'Previewing...' : 'Dry-Run Diff'}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleApplySync(conn, false)}
                      disabled={busyId === `sync-${conn.id}`}
                      className="btn-primary text-xs flex items-center gap-1"
                      data-testid={`apply-sync-btn-${conn.id}`}
                    >
                      <ArrowPathIcon className={`w-3.5 h-3.5 ${busyId === `sync-${conn.id}` ? 'animate-spin' : ''}`} />
                      {busyId === `sync-${conn.id}` ? 'Syncing...' : 'Apply Sync'}
                    </button>
                  </div>
                </div>

                {/* Hold Guard Alert */}
                {holdMsg && (
                  <div
                    className="rounded-lg border border-red-500/40 bg-red-500/10 p-3.5 flex flex-wrap items-start justify-between gap-3"
                    data-testid="sync-hold-alert"
                  >
                    <div className="flex items-start gap-2.5">
                      <ExclamationTriangleIcon className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" />
                      <div>
                        <p className="text-sm font-semibold text-red-300">Sync Held by Enrollment Drop Guard</p>
                        <p className="text-xs text-red-200/90 mt-0.5">{holdMsg}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleDryRun(conn)}
                        className="btn-secondary text-xs"
                      >
                        Re-check Dry-Run
                      </button>
                      <button
                        type="button"
                        onClick={() => handleApplySync(conn, true)}
                        disabled={busyId === `sync-${conn.id}`}
                        className="text-xs px-3 py-1.5 rounded border border-red-500/50 text-red-300 hover:bg-red-500/20"
                      >
                        Override &amp; Force Sync
                      </button>
                    </div>
                  </div>
                )}

                {/* Dry-Run Diff Preview Panel */}
                {preview && (
                  <div
                    className="rounded-lg border border-primary-500/30 bg-slate-950/70 p-4 space-y-3"
                    data-testid="dry-run-diff-preview"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-sm font-semibold text-white">
                        Dry-Run Diff Preview (5 Canonical DTOs · Zero DB Writes)
                      </p>
                      <span className={preview.can_apply ? 'badge-success' : 'badge-danger'}>
                        {preview.can_apply ? 'Safe to Apply' : 'Hold Guard Triggered'}
                      </span>
                    </div>

                    {/* Enrollment Guard Summary */}
                    {preview.enrollment_guard && (
                      <div
                        className={`rounded-md px-3 py-2 text-xs flex flex-wrap items-center justify-between gap-2 border ${
                          preview.enrollment_guard.hold_triggered
                            ? 'border-red-500/40 bg-red-500/10 text-red-200'
                            : 'border-green-500/30 bg-green-500/5 text-green-200'
                        }`}
                      >
                        <span>
                          <strong>Enrollment Guard:</strong> {preview.enrollment_guard.current_enrollment_count} current -&gt;{' '}
                          {preview.enrollment_guard.incoming_enrollment_count} incoming (drop:{' '}
                          {preview.enrollment_guard.enrollment_drop_pct}% / limit {preview.enrollment_guard.max_enrollment_drop_pct}%)
                        </span>
                        <span>
                          {preview.enrollment_guard.hold_triggered ? 'HELD' : 'WITHIN SAFE LIMIT'}
                        </span>
                      </div>
                    )}

                    {/* 5 Canonical DTO Diff Grid */}
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-xs">
                      <div className="rounded border border-slate-800 bg-slate-900/70 p-2.5">
                        <p className="font-semibold text-white">OrgNode</p>
                        <p className="text-slate-400 mt-1">Read-only hierarchy</p>
                        <p className="text-slate-300 mt-0.5">
                          {preview.diff?.entities?.OrgNode?.matched_existing || 0} matched /{' '}
                          {preview.diff?.entities?.OrgNode?.incoming || 0} incoming
                        </p>
                      </div>
                      <div className="rounded border border-slate-800 bg-slate-900/70 p-2.5">
                        <p className="font-semibold text-white">Person</p>
                        <p className="text-green-400 mt-1">+{preview.diff?.entities?.Person?.to_create || 0} create</p>
                        <p className="text-amber-300">~{preview.diff?.entities?.Person?.to_update || 0} update · {preview.diff?.entities?.Person?.unchanged || 0} same</p>
                      </div>
                      <div className="rounded border border-slate-800 bg-slate-900/70 p-2.5">
                        <p className="font-semibold text-white">Course</p>
                        <p className="text-green-400 mt-1">+{preview.diff?.entities?.Course?.to_create || 0} create</p>
                        <p className="text-amber-300">~{preview.diff?.entities?.Course?.to_update || 0} update · {preview.diff?.entities?.Course?.unchanged || 0} same</p>
                      </div>
                      <div className="rounded border border-slate-800 bg-slate-900/70 p-2.5">
                        <p className="font-semibold text-white">SectionSlot (Flat)</p>
                        <p className="text-green-400 mt-1">+{preview.diff?.entities?.SectionSlot?.to_create || 0} create</p>
                        <p className="text-primary-300">{preview.diff?.entities?.SectionSlot?.cross_listed_count || 0} cross-listed</p>
                      </div>
                      <div className="rounded border border-slate-800 bg-slate-900/70 p-2.5">
                        <p className="font-semibold text-white">Enrollment</p>
                        <p className="text-green-400 mt-1">+{preview.diff?.entities?.Enrollment?.to_create || 0} new</p>
                        <p className="text-slate-300">-{preview.diff?.entities?.Enrollment?.to_drop || 0} drop ({preview.diff?.entities?.Enrollment?.enrollment_drop_pct || 0}%)</p>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* JSON Mapping Config Drawer */}
      {mappingConn && (
        <div
          className="fixed inset-0 z-[60] flex justify-end bg-black/60"
          onClick={() => setMappingConn(null)}
          role="dialog"
          aria-modal="true"
          aria-labelledby="mapping-drawer-title"
        >
          <div
            className="w-full max-w-xl bg-slate-900 border-l border-slate-700 h-full overflow-y-auto p-6 space-y-4"
            onClick={(e) => e.stopPropagation()}
            data-testid="json-mapping-drawer"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 id="mapping-drawer-title" className="text-lg font-semibold text-white">
                  Canonical JSON Mapping Config — {mappingConn.name}
                </h3>
                <p className="text-xs text-slate-400 mt-1">
                  Map external SMS fields onto the 5 canonical DTOs (OrgNode, Person, Course, SectionSlot, Enrollment).
                </p>
              </div>
              <button
                type="button"
                onClick={() => setMappingConn(null)}
                className="text-slate-400 hover:text-white"
                aria-label="Close mapping config drawer"
              >
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => {
                  if (mappingSchema?.default_mapping_config) {
                    setMappingJson(JSON.stringify(mappingSchema.default_mapping_config, null, 2));
                    toast.success('Loaded default 5-DTO canonical mapping template');
                  }
                }}
                className="btn-secondary text-xs"
              >
                Load 5-DTO Canonical Template
              </button>
              <div className="flex items-center gap-2">
                <label className="text-xs text-slate-400" htmlFor="drawer-drop-pct">max_enrollment_drop_pct</label>
                <input
                  id="drawer-drop-pct"
                  type="number"
                  min="0"
                  max="100"
                  className="input text-xs w-20 py-1"
                  value={dropPctInput}
                  onChange={(e) => setDropPctInput(e.target.value)}
                />
              </div>
            </div>

            <textarea
              aria-label="Canonical JSON mapping configuration"
              data-testid="mapping-json-editor"
              className="input font-mono text-xs min-h-[280px] w-full"
              value={mappingJson}
              onChange={(e) => setMappingJson(e.target.value)}
            />

            {mappingValidation && (
              <div
                className={`rounded-lg border p-3 text-xs space-y-1 ${
                  mappingValidation.valid
                    ? 'border-green-500/40 bg-green-500/10 text-green-200'
                    : 'border-red-500/40 bg-red-500/10 text-red-200'
                }`}
                data-testid="mapping-validation-result"
              >
                {mappingValidation.valid ? (
                  <>
                    <p className="font-semibold">
                      Valid canonical mapping ({mappingValidation.mapping_mode} mode)
                    </p>
                    <p className="text-slate-300">
                      Sample mapped entities ready:{' '}
                      {Object.entries(mappingValidation.sample_mapped || {})
                        .map(([k, v]) => `${k} (${v.length})`)
                        .join(' · ')}
                    </p>
                  </>
                ) : (
                  <>
                    <p className="font-semibold">Validation errors:</p>
                    <ul className="list-disc pl-4">
                      {(mappingValidation.errors || ['Invalid config']).map((e, i) => (
                        <li key={i}>{e}</li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            )}

            <div className="flex items-center gap-2 pt-2">
              <button
                type="button"
                onClick={handleValidateMapping}
                disabled={savingMapping}
                className="btn-secondary text-sm"
              >
                Validate &amp; Sample Map
              </button>
              <button
                type="button"
                onClick={handleSaveMapping}
                disabled={savingMapping}
                className="btn-primary text-sm"
              >
                Save Mapping Config
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Recent Sync Runs */}
      {syncRuns.length > 0 && (
        <div className="card space-y-3">
          <h3 className="font-semibold text-white">Recent Sync Runs</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-4">Connector</th>
                  <th className="pb-2 pr-4">Status</th>
                  <th className="pb-2 pr-4">Created</th>
                  <th className="pb-2 pr-4">Updated</th>
                  <th className="pb-2">Details</th>
                </tr>
              </thead>
              <tbody>
                {syncRuns.slice(0, 10).map((run) => (
                  <tr key={run.id} className="border-b border-slate-800/50">
                    <td className="py-2 pr-4 text-white">{run.connection_name || '—'}</td>
                    <td className="py-2 pr-4">
                      <span className={
                        run.status === 'success' ? 'badge-success'
                          : run.status === 'held' || run.status === 'failed' ? 'badge-danger'
                            : 'badge-warning'
                      }>
                        {run.status}
                      </span>
                    </td>
                    <td className="py-2 pr-4 text-slate-300">{run.records_created}</td>
                    <td className="py-2 pr-4 text-slate-300">{run.records_updated}</td>
                    <td className="py-2 text-xs text-slate-400">
                      {run.hold_reason || run.error_detail || (run.dry_run ? 'Dry run' : 'Completed')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
