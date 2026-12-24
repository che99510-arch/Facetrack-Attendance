import React, { useEffect, useState, useCallback } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  ExclamationTriangleIcon, ShieldCheckIcon, DocumentTextIcon,
  ClockIcon, TrashIcon, ServerIcon, DocumentMagnifyingGlassIcon,
  XMarkIcon, MagnifyingGlassIcon, UserIcon, FingerPrintIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import {
  WorkspaceHeader, WorkspaceTabs, WorkspaceSection, WorkspaceError,
} from '../../components/common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';

/**
 * Pull a human-readable message out of the API error envelope.
 *   { status: 'error', error: { code, message, details: { detail: '...' } } }
 */
function errorMessage(e, fallback) {
  const body = e?.response?.data;
  if (body?.error?.details) {
    const d = body.error.details;
    if (typeof d.detail === 'string') return d.detail;
    if (typeof d === 'string') return d;
    for (const v of Object.values(d)) {
      if (Array.isArray(v) && v.length) return String(v[0]);
      if (typeof v === 'string' && v) return v;
    }
  }
  if (typeof body?.detail === 'string') return body.detail;
  if (body?.error?.message && body.error.message !== 'Validation failed') {
    return body.error.message;
  }
  return fallback;
}

const fmtDateTime = (v) => {
  if (!v) return '—';
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString();
};

/**
 * /app/compliance — Workspace 5 of 5 (Stage 5 consolidation).
 *
 * Tabs:
 *   data-protection — DPA acknowledgement, retention, re-consent, receipts
 *   audit-logs      — system audit trail
 *   system-health   — service health, queue status, recognition analytics
 */

export default function ComplianceWorkspace() {
  const { user } = useSelector(s => s.auth);
  const { tab: tabParam } = useParams();
  const navigate = useNavigate();
  const canCompliance = hasPermission(user, 'can_manage_compliance');

  const tabs = [
    ...(canCompliance ? [
      { key: 'data-protection', label: 'Data Protection' },
      { key: 'audit-logs', label: 'Audit Logs' },
    ] : []),
    { key: 'system-health', label: 'System Health' },
  ];
  const valid = tabs.some(t => t.key === tabParam);
  // Derived from the URL — no local mirror, so deep links and the
  // browser back button always agree with the active tab.
  const tab = valid ? tabParam : 'system-health';


  const changeTab = (key) => {
    navigate(key === 'system-health' ? '/app/compliance' : `/app/compliance/${key}`, { replace: true });
  };

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        title="Compliance"
        description="Consent, data protection, audit trail and platform health."
      />
      <WorkspaceTabs tabs={tabs} active={tab} onChange={changeTab} />
      {tab === 'data-protection' && <DataProtectionTab />}
      {tab === 'audit-logs' && <AuditLogsTab />}
      {tab === 'system-health' && <SystemHealthTab />}
    </div>
  );
}

/* ── Data protection ────────────────────────────────────────────── */

function DataProtectionTab() {
  const [loading, setLoading] = useState(true);
  const [dpa, setDpa] = useState(null);
  const [retention, setRetention] = useState({
    media_retention_days: 7,
    attendance_retention_days: 0,
    student_data_retention_days: 0,
    reenrollment_period_days: 365,
  });
  const [receipts, setReceipts] = useState([]);
  const [reconsent, setReconsent] = useState([]);
  const [saving, setSaving] = useState(false);
  const [acking, setAcking] = useState(false);

  // Consent / evidence inspection drawer + erasure modal
  const [studentQuery, setStudentQuery] = useState('');
  const [studentResults, setStudentResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [inspecting, setInspecting] = useState(null); // { student, consent, evidence, policy }
  const [inspectLoading, setInspectLoading] = useState(false);
  const [consentAction, setConsentAction] = useState(null); // 'grant' | 'withdraw'
  const [eraseTarget, setEraseTarget] = useState(null); // student row
  const [eraseStep, setEraseStep] = useState(1);
  const [eraseReason, setEraseReason] = useState('');
  const [eraseAck, setEraseAck] = useState(false);
  const [erasing, setErasing] = useState(false);
  const [eraseResult, setEraseResult] = useState(null);
  const [policyVersions, setPolicyVersions] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    Promise.all([
      api.get('/embeddings/dpa/').then(r => r.data.data).catch(() => null),
      api.get('/embeddings/retention/').then(r => r.data.data).catch(() => null),
      api.get('/embeddings/deletion-receipts/').then(r => r.data.data).catch(() => []),
      api.get('/embeddings/consent/reconsent-needed/').then(r => r.data.data).catch(() => null),
    ]).then(([dpaData, retData, receiptData, reconData]) => {
      if (dpaData) setDpa(dpaData);
      if (retData) setRetention(retData);
      setReceipts(Array.isArray(receiptData) ? receiptData : (receiptData?.results || []));
      if (reconData) setReconsent(reconData.students || []);
    }).finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  // Debounced student lookup for the consent inspector.
  useEffect(() => {
    const q = studentQuery.trim();
    if (q.length < 2) { setStudentResults([]); return undefined; }
    setSearching(true);
    const t = setTimeout(() => {
      api.get('/students/', { params: { search: q, page_size: 10 } })
        .then(r => setStudentResults(r.data.data?.results || []))
        .catch(() => setStudentResults([]))
        .finally(() => setSearching(false));
    }, 300);
    return () => clearTimeout(t);
  }, [studentQuery]);

  const openInspector = async (student) => {
    setInspectLoading(true);
    setInspecting({ student, consent: null, evidence: null, evidenceMissing: false, policy: null });
    try {
      const [consentRes, evidenceRes, policyRes] = await Promise.all([
        api.get(`/embeddings/consent/${student.id}/`).then(r => r.data.data).catch(e => ({ _error: e })),
        api.get(`/embeddings/consent/${student.id}/evidence/`)
          .then(r => r.data.data)
          .catch(e => ({ _error: e, _status: e?.response?.status })),
        policyVersions ? Promise.resolve(policyVersions) : api.get('/embeddings/consent-policy/').then(r => r.data.data).catch(() => null),
      ]);
      if (policyRes && !policyVersions) setPolicyVersions(policyRes);
      const evidenceMissing = evidenceRes?._status === 404;
      setInspecting({
        student,
        consent: consentRes?._error ? null : consentRes,
        consentError: consentRes?._error ? errorMessage(consentRes._error, 'Could not load consent state') : null,
        evidence: evidenceMissing ? null : (evidenceRes?._error ? null : evidenceRes),
        evidenceMissing,
        evidenceError: (evidenceRes?._error && !evidenceMissing)
          ? errorMessage(evidenceRes._error, 'Could not load consent evidence') : null,
        policy: policyRes,
      });
    } finally {
      setInspectLoading(false);
    }
  };

  const refreshInspector = async () => {
    if (!inspecting?.student) return;
    const s = inspecting.student;
    try {
      const [consentRes, evidenceRes] = await Promise.all([
        api.get(`/embeddings/consent/${s.id}/`).then(r => r.data.data).catch(() => null),
        api.get(`/embeddings/consent/${s.id}/evidence/`)
          .then(r => r.data.data)
          .catch(e => ({ _status: e?.response?.status })),
      ]);
      const evidenceMissing = evidenceRes?._status === 404;
      setInspecting(prev => prev ? {
        ...prev,
        consent: consentRes,
        evidence: evidenceMissing ? null : evidenceRes,
        evidenceMissing,
      } : prev);
    } catch { /* keep previous view */ }
  };

  const handleConsentAction = async (action) => {
    if (!inspecting?.student) return;
    setConsentAction(action);
    try {
      const r = await api.post(`/embeddings/consent/${inspecting.student.id}/`, { action });
      const d = r.data.data || {};
      if (action === 'withdraw') {
        toast.success(d.embeddings_deleted
          ? 'Consent withdrawn — biometric templates erased'
          : 'Consent withdrawn');
      } else {
        toast.success('Consent granted');
      }
      await refreshInspector();
      load();
    } catch (e) {
      toast.error(errorMessage(e, `Could not ${action} consent`));
    } finally {
      setConsentAction(null);
    }
  };

  const openErase = (student) => {
    setEraseTarget(student);
    setEraseStep(1);
    setEraseReason('');
    setEraseAck(false);
    setEraseResult(null);
  };

  const closeErase = () => {
    if (erasing) return;
    setEraseTarget(null);
    setEraseResult(null);
  };

  const handleErase = async () => {
    if (!eraseTarget) return;
    setErasing(true);
    try {
      const r = await api.post(`/embeddings/students/${eraseTarget.id}/erase/`, {
        reason: eraseReason.trim(),
      });
      const d = r.data.data || {};
      setEraseResult(d);
      toast.success(`Biometric data erased — receipt ${d.receipt_number || ''}`);
      load();
      // Reflect the erasure in the open inspector, if any.
      if (inspecting?.student?.id === eraseTarget.id) refreshInspector();
    } catch (e) {
      toast.error(errorMessage(e, 'Could not erase biometric data'));
    } finally {
      setErasing(false);
    }
  };

  const handleAcknowledge = async () => {
    setAcking(true);
    try {
      await api.post('/embeddings/dpa/acknowledge/', { version: dpa?.version });
      toast.success('DPA acknowledged');
      load();
    } catch (e) {
      toast.error(e.response?.data?.error?.detail || 'Could not acknowledge DPA');
    } finally {
      setAcking(false);
    }
  };

  const handleSaveRetention = async () => {
    setSaving(true);
    try {
      const r = await api.put('/embeddings/retention/', retention);
      setRetention(r.data.data);
      toast.success('Retention settings saved');
    } catch (e) {
      toast.error(e.response?.data?.error?.detail || 'Save failed');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;

  const field = (key, label, help) => (
    <div className="flex items-center justify-between gap-4 py-3 border-b border-slate-800 last:border-0">
      <div>
        <p className="text-sm font-medium text-white">{label}</p>
        <p className="text-xs text-slate-400 mt-0.5">{help}</p>
      </div>
      <input
        type="number"
        min="0"
        value={retention[key]}
        onChange={e => setRetention({ ...retention, [key]: e.target.value })}
        className="input w-28 text-right"
      />
    </div>
  );

  return (
    <div className="space-y-4 max-w-4xl">
      {/* DPA */}
      <WorkspaceSection>
        <div className="flex items-center gap-2 mb-3">
          <DocumentTextIcon className="w-5 h-5 text-primary-400" />
          <h2 className="font-semibold text-white">Data Processing Agreement</h2>
          {dpa?.is_current
            ? <span className="ml-auto text-xs px-2 py-0.5 rounded bg-green-500/20 text-green-400">Acknowledged</span>
            : <span className="ml-auto text-xs px-2 py-0.5 rounded bg-amber-500/20 text-amber-400">Not acknowledged</span>}
        </div>
        {dpa ? (
          <div className="space-y-3">
            <p className="text-sm text-slate-300">{dpa.summary}</p>
            <ul className="text-xs text-slate-400 list-disc pl-5 space-y-1">
              {(dpa.clauses || []).map((c, i) => <li key={i}>{c}</li>)}
            </ul>
            <div className="flex items-center gap-3">
              <span className="text-xs text-slate-500">Version {dpa.version}</span>
              {!dpa.is_current && (
                <button onClick={handleAcknowledge} disabled={acking}
                  className="btn-primary text-sm ml-auto flex items-center gap-2">
                  <ShieldCheckIcon className="w-4 h-4" />
                  {acking ? 'Acknowledging…' : 'Acknowledge DPA'}
                </button>
              )}
              {dpa.is_current && dpa.acknowledged_at && (
                <span className="text-xs text-slate-500 ml-auto">
                  Acknowledged {new Date(dpa.acknowledged_at).toLocaleString()}
                  {dpa.acknowledged_by ? ` by ${dpa.acknowledged_by}` : ''}
                </span>
              )}
            </div>
          </div>
        ) : (
          <p className="text-sm text-slate-500">No DPA information available.</p>
        )}
      </WorkspaceSection>

      {/* Biometric consent & erasure */}
      <WorkspaceSection>
        <div className="flex items-center gap-2 mb-1">
          <FingerPrintIcon className="w-5 h-5 text-primary-400" />
          <h2 className="font-semibold text-white">Biometric consent &amp; erasure</h2>
          {policyVersions?.current_version && (
            <span className="ml-auto text-xs text-slate-500">
              Current policy v{policyVersions.current_version}
            </span>
          )}
        </div>
        <p className="text-xs text-slate-400 mb-3">
          Look up a student to inspect their consent record and versioned evidence, or
          irreversibly erase their biometric templates and photos (a deletion receipt is issued).
        </p>

        <div className="relative">
          <MagnifyingGlassIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
          <input
            className="input pl-9 text-sm"
            placeholder="Search student by name, ID or email…"
            value={studentQuery}
            onChange={e => setStudentQuery(e.target.value)}
            aria-label="Search students for consent inspection"
          />
        </div>

        {studentQuery.trim().length >= 2 && (
          <div className="mt-2 border border-slate-800 rounded-lg overflow-hidden">
            {searching ? (
              <p className="text-xs text-slate-500 px-3 py-3">Searching…</p>
            ) : studentResults.length === 0 ? (
              <p className="text-xs text-slate-500 px-3 py-3">No students match.</p>
            ) : (
              <div className="divide-y divide-slate-800">
                {studentResults.map(st => (
                  <div key={st.id} className="flex items-center justify-between gap-3 px-3 py-2">
                    <div className="min-w-0">
                      <p className="text-sm text-white truncate">{st.full_name}</p>
                      <p className="text-xs text-slate-500 font-mono">{st.student_id}</p>
                    </div>
                    <div className="flex items-center gap-2 flex-shrink-0">
                      <button type="button" onClick={() => openInspector(st)}
                        className="btn-secondary text-xs px-2 py-1">
                        Inspect consent
                      </button>
                      <button type="button" onClick={() => openErase(st)}
                        className="btn-danger text-xs px-2 py-1 flex items-center gap-1">
                        <TrashIcon className="w-3 h-3" /> Erase
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </WorkspaceSection>

      {/* Retention */}
      <WorkspaceSection>
        <div className="flex items-center gap-2 mb-2">
          <ClockIcon className="w-5 h-5 text-primary-400" />
          <h2 className="font-semibold text-white">Retention periods</h2>
        </div>
        {field('attendance_retention_days', 'Attendance retention (days)',
          'Delete attendance records older than this after the session date. 0 = keep.')}
        {field('student_data_retention_days', 'Inactive student data retention (days)',
          'Erase personal data of inactive students after this many days. 0 = keep.')}
        {field('media_retention_days', 'Temporary media retention (days)',
          'Purge enrollment photos and unknown-face snapshots after this many days.')}
        {field('reenrollment_period_days', 'Re-enrollment reminder period (days)',
          'Ask students to re-enroll when their template is older than this. 0 = off.')}
        <div className="pt-3">
          <button onClick={handleSaveRetention} disabled={saving} className="btn-primary text-sm">
            {saving ? 'Saving…' : 'Save retention settings'}
          </button>
        </div>
      </WorkspaceSection>

      {/* Re-consent needed */}
      <WorkspaceSection>
        <div className="flex items-center gap-2 mb-2">
          <ExclamationTriangleIcon className="w-5 h-5 text-amber-400" />
          <h2 className="font-semibold text-white">Students needing re-consent</h2>
          <span className="ml-auto text-xs text-slate-400">{reconsent.length}</span>
        </div>
        {reconsent.length === 0 ? (
          <p className="text-sm text-slate-500">
            All recorded consents are against the current policy version.
          </p>
        ) : (
          <div className="divide-y divide-slate-800">
            {reconsent.slice(0, 20).map(s => (
              <div key={s.student_id} className="flex items-center justify-between py-2 text-sm">
                <span className="text-slate-300">{s.full_name} · {s.student_identifier}</span>
                <span className="text-xs text-amber-400">v{s.policy_version}</span>
              </div>
            ))}
          </div>
        )}
      </WorkspaceSection>

      {/* Deletion receipts */}
      <WorkspaceSection>
        <div className="flex items-center gap-2 mb-2">
          <TrashIcon className="w-5 h-5 text-primary-400" />
          <h2 className="font-semibold text-white">Deletion receipts</h2>
          <span className="ml-auto text-xs text-slate-400">{receipts.length}</span>
        </div>
        {receipts.length === 0 ? (
          <p className="text-sm text-slate-500">No data deletions recorded yet.</p>
        ) : (
          <div className="divide-y divide-slate-800">
            {receipts.map(r => (
              <div key={r.id || r.receipt_number} className="py-2 text-sm">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs text-slate-300">{r.receipt_number}</span>
                  <span className="text-xs text-slate-500">
                    {new Date(r.created_at).toLocaleString()}
                  </span>
                </div>
                <p className="text-xs text-slate-400 mt-0.5">
                  {r.student_identifier} · {r.trigger.replace(/_/g, ' ')} ·
                  {' '}{r.deleted_embeddings} template(s), {r.deleted_photos} photo(s) erased
                  {r.requested_by ? ` · by ${r.requested_by}` : ''}
                </p>
              </div>
            ))}
          </div>
        )}
      </WorkspaceSection>

      {/* Consent & evidence inspection drawer */}
      {inspecting && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/50"
          onClick={() => { if (!consentAction) setInspecting(null); }}>
          <aside className="w-full max-w-lg bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5"
            onClick={e => e.stopPropagation()}
            role="dialog" aria-modal="true" aria-label="Consent evidence">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <UserIcon className="w-5 h-5 text-primary-400" />
                  {inspecting.student.full_name}
                </h2>
                <p className="text-xs text-slate-500 mt-0.5 font-mono">
                  {inspecting.student.student_id}
                </p>
              </div>
              <button type="button" onClick={() => setInspecting(null)} disabled={!!consentAction}
                className="text-slate-400 hover:text-white disabled:opacity-50" aria-label="Close drawer">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            {inspectLoading ? (
              <LoadingSpinner className="h-32" />
            ) : (
              <>
                {/* Current consent state */}
                <div className="space-y-2">
                  <h3 className="text-xs uppercase tracking-wide text-slate-500">Consent state</h3>
                  {inspecting.consentError ? (
                    <p className="text-sm text-red-400">{inspecting.consentError}</p>
                  ) : inspecting.consent ? (
                    <dl className="space-y-1.5 text-sm">
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">State</dt>
                        <dd>
                          <span className={
                            inspecting.consent.consent_state === 'granted'
                              ? 'badge-success'
                              : inspecting.consent.consent_state === 'withdrawn'
                                ? 'badge-danger'
                                : 'badge-warning'
                          }>
                            {inspecting.consent.consent_state || 'pending'}
                          </span>
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Granted at</dt>
                        <dd className="text-slate-200 text-xs">{fmtDateTime(inspecting.consent.granted_at)}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Withdrawn at</dt>
                        <dd className="text-slate-200 text-xs">{fmtDateTime(inspecting.consent.withdrawn_at)}</dd>
                      </div>
                    </dl>
                  ) : (
                    <p className="text-sm text-slate-500">No consent record.</p>
                  )}
                </div>

                {/* Versioned evidence */}
                <div className="space-y-2">
                  <h3 className="text-xs uppercase tracking-wide text-slate-500">Consent evidence</h3>
                  {inspecting.evidenceError ? (
                    <p className="text-sm text-red-400">{inspecting.evidenceError}</p>
                  ) : inspecting.evidenceMissing || !inspecting.evidence ? (
                    <p className="text-sm text-slate-500">
                      No versioned consent evidence has been recorded for this student yet.
                    </p>
                  ) : (
                    <dl className="space-y-1.5 text-sm">
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Recorded state</dt>
                        <dd className="text-slate-200">{inspecting.evidence.state || '—'}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Policy version</dt>
                        <dd className="text-slate-200">
                          {inspecting.evidence.policy_version || '—'}
                          {inspecting.evidence.is_current_policy === false && (
                            <span className="ml-1.5 text-xs text-amber-400">(outdated)</span>
                          )}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Granted at</dt>
                        <dd className="text-slate-200 text-xs">{fmtDateTime(inspecting.evidence.granted_at)}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Withdrawn at</dt>
                        <dd className="text-slate-200 text-xs">{fmtDateTime(inspecting.evidence.withdrawn_at)}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Recorded by</dt>
                        <dd className="text-slate-200 text-xs break-all text-right">
                          {inspecting.evidence.recorded_by || '—'}
                        </dd>
                      </div>
                      {inspecting.evidence.policy_text_snapshot && (
                        <div className="pt-1">
                          <dt className="text-slate-500 mb-1">Policy text at consent</dt>
                          <dd className="text-slate-300 text-xs bg-slate-800/60 rounded-lg p-3 max-h-48 overflow-y-auto whitespace-pre-wrap">
                            {inspecting.evidence.policy_text_snapshot}
                          </dd>
                        </div>
                      )}
                    </dl>
                  )}
                </div>

                {/* Actions */}
                <div className="space-y-2 pt-2 border-t border-slate-800">
                  <h3 className="text-xs uppercase tracking-wide text-slate-500">Admin actions</h3>
                  <div className="flex flex-wrap gap-2">
                    {inspecting.consent?.consent_state !== 'granted' && (
                      <button type="button"
                        onClick={() => handleConsentAction('grant')}
                        disabled={!!consentAction}
                        className="btn-primary text-sm disabled:opacity-50">
                        {consentAction === 'grant' ? 'Granting…' : 'Grant consent'}
                      </button>
                    )}
                    {inspecting.consent?.consent_state === 'granted' && (
                      <button type="button"
                        onClick={() => handleConsentAction('withdraw')}
                        disabled={!!consentAction}
                        className="btn-secondary text-sm disabled:opacity-50">
                        {consentAction === 'withdraw' ? 'Withdrawing…' : 'Withdraw consent'}
                      </button>
                    )}
                    <button type="button"
                      onClick={() => { setInspecting(null); openErase(inspecting.student); }}
                      disabled={!!consentAction}
                      className="btn-danger text-sm flex items-center gap-1.5 disabled:opacity-50">
                      <TrashIcon className="w-4 h-4" /> Erase biometric data
                    </button>
                  </div>
                  <p className="text-xs text-slate-500">
                    Withdrawing consent deletes active templates. Erasure permanently removes
                    templates and photos and issues a deletion receipt.
                  </p>
                </div>
              </>
            )}
          </aside>
        </div>
      )}

      {/* Two-step erasure confirmation modal */}
      {eraseTarget && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4"
          onClick={closeErase} role="dialog" aria-modal="true" aria-labelledby="erase-title">
          <div className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-xl shadow-2xl p-6"
            onClick={e => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-3 mb-4">
              <h2 id="erase-title" className="text-lg font-semibold text-white flex items-center gap-2">
                <ExclamationTriangleIcon className="w-5 h-5 text-red-400" />
                Erase biometric data
              </h2>
              <button type="button" onClick={closeErase} disabled={erasing}
                className="text-slate-400 hover:text-white disabled:opacity-50" aria-label="Close">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            {eraseResult ? (
              <div className="space-y-4">
                <div className="flex items-start gap-3 text-green-400">
                  <ShieldCheckIcon className="w-5 h-5 mt-0.5 shrink-0" />
                  <div className="text-sm">
                    <p className="font-medium text-white">Biometric data erased</p>
                    <p className="text-slate-400 mt-1">
                      {eraseTarget.full_name} ({eraseTarget.student_id})
                    </p>
                  </div>
                </div>
                <dl className="text-sm bg-slate-800/60 rounded-lg p-3 space-y-1.5">
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-400">Receipt number</dt>
                    <dd className="font-mono text-xs text-primary-300">{eraseResult.receipt_number || '—'}</dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-400">Templates erased</dt>
                    <dd className="text-white">{eraseResult.deleted_embeddings}</dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-400">Photos erased</dt>
                    <dd className="text-white">{eraseResult.deleted_photos}</dd>
                  </div>
                </dl>
                <div className="flex justify-end">
                  <button type="button" onClick={closeErase} className="btn-primary text-sm">Done</button>
                </div>
              </div>
            ) : eraseStep === 1 ? (
              <div className="space-y-4">
                <p className="text-sm text-slate-300">
                  You are about to permanently erase the biometric templates and enrollment
                  photos for <span className="font-medium text-white">{eraseTarget.full_name}</span>
                  {' '}(<span className="font-mono text-xs">{eraseTarget.student_id}</span>).
                </p>
                <p className="text-sm text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">
                  This cannot be undone. A deletion receipt will be recorded.
                </p>
                <div className="flex justify-end gap-3">
                  <button type="button" onClick={closeErase} className="btn-secondary text-sm">Cancel</button>
                  <button type="button" onClick={() => setEraseStep(2)} className="btn-danger text-sm">
                    Continue
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <label className="block text-xs text-slate-400" htmlFor="erase-reason">
                  Reason (stored on the deletion receipt)
                </label>
                <textarea
                  id="erase-reason"
                  className="input text-sm min-h-[72px]"
                  placeholder="e.g. Student requested erasure under data-protection policy"
                  value={eraseReason}
                  onChange={e => setEraseReason(e.target.value)}
                  maxLength={500}
                />
                <label className="flex items-start gap-2 text-sm text-slate-300 cursor-pointer">
                  <input type="checkbox" checked={eraseAck}
                    onChange={e => setEraseAck(e.target.checked)} className="mt-1" />
                  <span>
                    I understand this permanently deletes {eraseTarget.full_name}'s biometric
                    templates and photos and cannot be undone.
                  </span>
                </label>
                <div className="flex justify-end gap-3">
                  <button type="button" onClick={() => setEraseStep(1)} disabled={erasing}
                    className="btn-secondary text-sm">Back</button>
                  <button type="button" onClick={handleErase}
                    disabled={!eraseAck || erasing}
                    className="btn-danger text-sm disabled:opacity-50">
                    {erasing ? 'Erasing…' : 'Erase permanently'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/* ── Audit logs ─────────────────────────────────────────────────── */

function AuditLogsTab() {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.get('/admin-monitor/audit-logs/')
      .then(r => { setLogs(r.data.data?.results || []); setError(null); })
      .catch(() => setError('Failed to load audit logs'))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} />;

  return (
    <WorkspaceSection title="Audit Logs"
      description="Every privileged action is recorded here with its actor and timestamp.">
      {logs.length === 0 ? (
        <p className="text-sm text-slate-500 py-6 text-center">No audit events recorded yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-slate-400 text-left border-b border-slate-800">
                <th className="pb-2 pr-4">Time</th>
                <th className="pb-2 pr-4">Actor</th>
                <th className="pb-2 pr-4">Action</th>
                <th className="pb-2">Resource</th>
              </tr>
            </thead>
            <tbody>
              {logs.map(log => (
                <tr key={log.id} className="border-b border-slate-800/50">
                  <td className="py-2 pr-4 text-slate-400 text-xs whitespace-nowrap">
                    {new Date(log.created_at).toLocaleString()}
                  </td>
                  <td className="py-2 pr-4 text-slate-300">{log.user_email || log.user || '—'}</td>
                  <td className="py-2 pr-4 text-white">{log.action}</td>
                  <td className="py-2 text-slate-400">
                    {log.resource_type}{log.resource_id ? ` · ${log.resource_id}` : ''}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </WorkspaceSection>
  );
}

/* ── System health ──────────────────────────────────────────────── */

function SystemHealthTab() {
  const [health, setHealth] = useState(null);
  const [queue, setQueue] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    Promise.all([
      api.get('/admin-monitor/system-health/').then(r => r.data.data).catch(() => null),
      api.get('/admin-monitor/queue-status/').then(r => r.data.data).catch(() => null),
      api.get('/admin-monitor/recognition-analytics/').then(r => r.data.data).catch(() => null),
    ]).then(([h, q, a]) => {
      setHealth(h); setQueue(q); setAnalytics(a);
      if (!h && !q && !a) setError('Unable to load system health');
    }).finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-4">
      <WorkspaceError message={error} />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <HealthCard icon={ServerIcon} title="Service health" data={health} />
        <HealthCard icon={ClockIcon} title="Queue status" data={queue} />
        <HealthCard icon={DocumentMagnifyingGlassIcon} title="Recognition analytics" data={analytics} />
      </div>
    </div>
  );
}

function HealthCard({ icon: Icon, title, data }) {
  return (
    <WorkspaceSection>
      <div className="flex items-center gap-2 mb-3">
        <Icon className="w-5 h-5 text-primary-400" />
        <h2 className="font-semibold text-white">{title}</h2>
      </div>
      {!data ? (
        <p className="text-sm text-slate-500">No data available.</p>
      ) : (
        <dl className="space-y-1.5">
          {Object.entries(data).map(([k, v]) => (
            <div key={k} className="flex items-center justify-between gap-4 text-sm">
              <dt className="text-slate-400 capitalize">{k.replace(/_/g, ' ')}</dt>
              <dd className="text-white font-medium text-right break-all">
                {typeof v === 'object' ? JSON.stringify(v) : String(v)}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </WorkspaceSection>
  );
}
