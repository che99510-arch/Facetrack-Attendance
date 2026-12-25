import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  ExclamationTriangleIcon, ShieldCheckIcon, DocumentTextIcon,
  ClockIcon, TrashIcon, ArrowDownTrayIcon, ArrowPathIcon,
  XMarkIcon, MagnifyingGlassIcon, UserIcon, FingerPrintIcon,
  CheckCircleIcon, DocumentCheckIcon,
} from '@heroicons/react/24/outline';
import api, { downloadFile, extractApiError, extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceSection } from '../common/WorkspaceHeader';

const fmtDateTime = (v) => {
  if (!v) return '—';
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString();
};

function stateBadge(state) {
  if (state === 'granted') return 'badge-success';
  if (state === 'withdrawn') return 'badge-danger';
  return 'badge-warning';
}

function errorMessage(err, fallback) {
  return extractApiErrorSync(err, fallback);
}

export default function ConsentAndErasurePanel() {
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
  const [policyVersions, setPolicyVersions] = useState(null);
  const [savingRetention, setSavingRetention] = useState(false);
  const [ackingDpa, setAckingDpa] = useState(false);
  const [exportingReceipt, setExportingReceipt] = useState(null);

  // Consent registry & filters
  const [students, setStudents] = useState([]);
  const [consentSummary, setConsentSummary] = useState(null);
  const [search, setSearch] = useState('');
  const [stateFilter, setStateFilter] = useState('');
  const [loadingList, setLoadingList] = useState(false);

  // Consent & Evidence Drawer
  const [inspecting, setInspecting] = useState(null);
  const [inspectLoading, setInspectLoading] = useState(false);
  const [consentAction, setConsentAction] = useState(null);

  // Two-step Biometric Erasure Modal (Step 1 preview -> Step 2 confirm -> Step 3 receipt)
  const [eraseTarget, setEraseTarget] = useState(null);
  const [erasePreview, setErasePreview] = useState(null);
  const [erasePreviewLoading, setErasePreviewLoading] = useState(false);
  const [eraseStep, setEraseStep] = useState(1);
  const [eraseReason, setEraseReason] = useState('');
  const [eraseConfirmText, setEraseConfirmText] = useState('');
  const [eraseAck, setEraseAck] = useState(false);
  const [erasing, setErasing] = useState(false);
  const [eraseResult, setEraseResult] = useState(null);

  const loadBase = useCallback(async () => {
    setLoading(true);
    try {
      const [dpaData, retData, receiptData, reconData, polData] = await Promise.all([
        api.get('/embeddings/dpa/').then(r => r.data.data).catch(() => null),
        api.get('/embeddings/retention/').then(r => r.data.data).catch(() => null),
        api.get('/embeddings/deletion-receipts/').then(r => r.data.data).catch(() => []),
        api.get('/embeddings/consent/reconsent-needed/').then(r => r.data.data).catch(() => null),
        api.get('/embeddings/consent-policy/').then(r => r.data.data).catch(() => null),
      ]);
      if (dpaData) setDpa(dpaData);
      if (retData) setRetention(retData);
      setReceipts(Array.isArray(receiptData) ? receiptData : (receiptData?.results || []));
      if (reconData) setReconsent(reconData.students || []);
      if (polData) setPolicyVersions(polData);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadConsentRegistry = useCallback(async (q = search, st = stateFilter) => {
    setLoadingList(true);
    try {
      const params = {};
      if (q.trim()) params.search = q.trim();
      if (st) params.state = st;
      const r = await api.get('/embeddings/consent/', { params });
      const d = r.data?.data || r.data || {};
      setStudents(d.results || []);
      setConsentSummary(d.summary || null);
    } catch (err) {
      toast.error(errorMessage(err, 'Failed to load student consent registry'));
    } finally {
      setLoadingList(false);
    }
  }, [search, stateFilter]);

  useEffect(() => {
    loadBase();
    loadConsentRegistry('', '');
  }, [loadBase, loadConsentRegistry]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadConsentRegistry(search, stateFilter);
    }, 250);
    return () => clearTimeout(t);
  }, [search, stateFilter, loadConsentRegistry]);

  const openInspector = async (student) => {
    setInspectLoading(true);
    setInspecting({ student, consent: null, evidence: null, evidenceMissing: false, policy: policyVersions });
    try {
      const [consentRes, evidenceRes] = await Promise.all([
        api.get(`/embeddings/consent/${student.student_id || student.id}/`)
          .then(r => ({ data: r.data?.data || r.data }))
          .catch(err => ({ error: err })),
        api.get(`/embeddings/consent/${student.student_id || student.id}/evidence/`)
          .then(r => ({ data: r.data?.data || r.data }))
          .catch(err => ({ error: err, status: err?.response?.status })),
      ]);
      const evidenceMissing = evidenceRes.status === 404;
      setInspecting({
        student,
        consent: consentRes.error ? null : consentRes.data,
        consentError: consentRes.error ? errorMessage(consentRes.error, 'Could not load consent state') : null,
        evidence: (evidenceMissing || evidenceRes.error) ? null : evidenceRes.data,
        evidenceMissing,
        evidenceError: (evidenceRes.error && !evidenceMissing)
          ? errorMessage(evidenceRes.error, 'Could not load consent evidence')
          : null,
        policy: policyVersions,
      });
    } finally {
      setInspectLoading(false);
    }
  };

  const refreshInspector = async () => {
    if (!inspecting?.student) return;
    const s = inspecting.student;
    const sid = s.student_id || s.id;
    try {
      const [consentRes, evidenceRes] = await Promise.all([
        api.get(`/embeddings/consent/${sid}/`).then(r => r.data?.data || r.data).catch(() => null),
        api.get(`/embeddings/consent/${sid}/evidence/`)
          .then(r => ({ data: r.data?.data || r.data }))
          .catch(e => ({ status: e?.response?.status })),
      ]);
      const evidenceMissing = evidenceRes.status === 404;
      setInspecting(prev => (prev ? {
        ...prev,
        consent: consentRes,
        evidence: evidenceMissing ? null : evidenceRes.data,
        evidenceMissing,
      } : prev));
    } catch { /* keep current view */ }
  };

  const handleConsentAction = async (action, studentObj = null) => {
    const target = studentObj || inspecting?.student;
    if (!target) return;
    const sid = target.student_id || target.id;
    setConsentAction(action);
    try {
      const r = await api.post(`/embeddings/consent/${sid}/`, { action });
      const d = r.data?.data || r.data || {};
      if (action === 'withdraw') {
        toast.success(d.embeddings_deleted
          ? `Consent withdrawn — templates erased${d.receipt_number ? ` (${d.receipt_number})` : ''}`
          : 'Consent withdrawn');
      } else {
        toast.success(`Consent granted (policy v${d.policy_version || 'current'})`);
      }
      if (!studentObj) await refreshInspector();
      await Promise.all([loadBase(), loadConsentRegistry()]);
    } catch (err) {
      toast.error(errorMessage(err, `Could not ${action} consent`));
    } finally {
      setConsentAction(null);
    }
  };

  // ── Two-step Biometric Erasure ──────────────────────────────────────────
  const openErase = async (student) => {
    const sid = student.student_id || student.id;
    const identifier = student.student_identifier || student.student_id || '';
    setEraseTarget({ id: sid, full_name: student.full_name, student_id: identifier });
    setErasePreview(null);
    setErasePreviewLoading(true);
    setEraseStep(1);
    setEraseReason('');
    setEraseConfirmText('');
    setEraseAck(false);
    setEraseResult(null);
    try {
      const r = await api.get(`/embeddings/students/${sid}/erase-preview/`);
      setErasePreview(r.data?.data || r.data);
    } catch (err) {
      toast.error(errorMessage(err, 'Could not load erasure preview'));
    } finally {
      setErasePreviewLoading(false);
    }
  };

  const closeErase = () => {
    if (erasing) return;
    setEraseTarget(null);
    setErasePreview(null);
    setEraseResult(null);
  };

  const handleConfirmErase = async () => {
    if (!eraseTarget) return;
    setErasing(true);
    try {
      const r = await api.post(`/embeddings/students/${eraseTarget.id}/erase/`, {
        confirm: true,
        confirmation_text: eraseConfirmText.trim(),
        reason: eraseReason.trim(),
      });
      const d = r.data?.data || r.data || {};
      setEraseResult(d);
      setEraseStep(3);
      toast.success(`Biometric data erased — receipt ${d.receipt_number || ''}`);
      await Promise.all([loadBase(), loadConsentRegistry()]);
      if (inspecting?.student && (inspecting.student.student_id || inspecting.student.id) === eraseTarget.id) {
        refreshInspector();
      }
    } catch (err) {
      toast.error(errorMessage(err, 'Could not erase biometric data'));
    } finally {
      setErasing(false);
    }
  };

  const handleExportDeletionReceipt = async (receiptNumber) => {
    setExportingReceipt(receiptNumber);
    try {
      const saved = await downloadFile(
        `/embeddings/deletion-receipts/${receiptNumber}/export/`,
        `${receiptNumber}.json`
      );
      toast.success(`Downloaded ${saved}`);
    } catch (err) {
      toast.error(await extractApiError(err, 'Failed to export deletion receipt'));
    } finally {
      setExportingReceipt(null);
    }
  };

  const handleAcknowledgeDpa = async () => {
    setAckingDpa(true);
    try {
      await api.post('/embeddings/dpa/acknowledge/', { version: dpa?.version });
      toast.success('DPA acknowledged');
      loadBase();
    } catch (err) {
      toast.error(errorMessage(err, 'Could not acknowledge DPA'));
    } finally {
      setAckingDpa(false);
    }
  };

  const handleSaveRetention = async () => {
    setSavingRetention(true);
    try {
      const r = await api.put('/embeddings/retention/', retention);
      setRetention(r.data?.data || r.data);
      toast.success('Retention settings saved');
    } catch (err) {
      toast.error(errorMessage(err, 'Save failed'));
    } finally {
      setSavingRetention(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;

  const expectedConfirmId = erasePreview?.student_identifier || eraseTarget?.student_id || '';
  const canSubmitErase = (
    eraseAck
    && eraseConfirmText.trim() === expectedConfirmId
    && expectedConfirmId.length > 0
    && !erasing
  );

  return (
    <div className="space-y-6">
      {/* KPI summary */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="card text-center">
          <p className="text-2xl font-bold text-white">{consentSummary?.total_students ?? students.length}</p>
          <p className="text-xs text-slate-400 mt-1">Active Students</p>
        </div>
        <div className="card text-center">
          <p className="text-2xl font-bold text-green-400">{consentSummary?.granted ?? 0}</p>
          <p className="text-xs text-slate-400 mt-1">Consent Granted</p>
        </div>
        <div className="card text-center">
          <p className="text-2xl font-bold text-amber-400">
            {consentSummary?.needs_reconsent ?? reconsent.length}
          </p>
          <p className="text-xs text-slate-400 mt-1">Needs Re-Consent</p>
        </div>
        <div className="card text-center">
          <p className="text-2xl font-bold text-primary-400">{consentSummary?.with_templates ?? 0}</p>
          <p className="text-xs text-slate-400 mt-1">Biometric Templates</p>
        </div>
      </div>

      {/* Consent & Evidence Registry */}
      <WorkspaceSection>
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <div className="flex items-center gap-2">
              <FingerPrintIcon className="w-5 h-5 text-primary-400" />
              <h2 className="font-semibold text-white">Consent &amp; Evidence Registry</h2>
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Inspect versioned biometric consent evidence (<code className="text-slate-300">embeddings/consent/&lt;id&gt;/</code>),
              grant or withdraw consent, or run two-step biometric erasure while preserving anonymized historical totals.
            </p>
          </div>
          <button
            type="button"
            onClick={() => { loadBase(); loadConsentRegistry(); }}
            className="btn-secondary text-xs flex items-center gap-1.5"
          >
            <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>

        <div className="flex flex-wrap gap-3 mb-4">
          <div className="relative flex-1 min-w-[200px]">
            <MagnifyingGlassIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
            <input
              className="input pl-9 text-sm"
              placeholder="Search student by name, ID or email…"
              value={search}
              onChange={e => setSearch(e.target.value)}
              aria-label="Search students by name or ID"
            />
          </div>
          <select
            value={stateFilter}
            onChange={e => setStateFilter(e.target.value)}
            className="input w-44 text-sm"
            aria-label="Filter by consent state"
          >
            <option value="">All consent states</option>
            <option value="granted">Granted</option>
            <option value="pending">Pending</option>
            <option value="withdrawn">Withdrawn</option>
          </select>
        </div>

        {loadingList ? (
          <LoadingSpinner className="h-32" />
        ) : students.length === 0 ? (
          <p className="text-sm text-slate-500 py-6 text-center">No students match the current filter.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-3">Student</th>
                  <th className="pb-2 pr-3">Department</th>
                  <th className="pb-2 pr-3">Consent State</th>
                  <th className="pb-2 pr-3">Policy Version</th>
                  <th className="pb-2 pr-3">Templates</th>
                  <th className="pb-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {students.map(st => (
                  <tr key={st.student_id} className="border-b border-slate-800/60">
                    <td className="py-2.5 pr-3">
                      <p className="text-white font-medium">{st.full_name}</p>
                      <p className="text-xs text-slate-400 font-mono">{st.student_identifier}</p>
                    </td>
                    <td className="py-2.5 pr-3 text-slate-300 text-xs">{st.department_name || '—'}</td>
                    <td className="py-2.5 pr-3">
                      <span className={stateBadge(st.consent_state)}>{st.consent_state}</span>
                    </td>
                    <td className="py-2.5 pr-3 text-xs">
                      {st.policy_version ? (
                        <span className={st.is_current_policy ? 'text-slate-300' : 'text-amber-400'}>
                          v{st.policy_version}{!st.is_current_policy ? ' (outdated)' : ''}
                        </span>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="py-2.5 pr-3 text-slate-300 text-xs">
                      {st.template_count > 0 ? `${st.template_count} active` : <span className="text-slate-500">0</span>}
                    </td>
                    <td className="py-2.5 text-right whitespace-nowrap space-x-2">
                      <button
                        type="button"
                        onClick={() => openInspector(st)}
                        className="btn-secondary text-xs px-2.5 py-1"
                      >
                        Inspect consent
                      </button>
                      <button
                        type="button"
                        onClick={() => openErase(st)}
                        className="btn-danger text-xs px-2.5 py-1 inline-flex items-center gap-1"
                      >
                        <TrashIcon className="w-3.5 h-3.5" /> Erase
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </WorkspaceSection>

      {/* DPA + Retention grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <WorkspaceSection>
          <div className="flex items-center gap-2 mb-3">
            <DocumentTextIcon className="w-5 h-5 text-primary-400" />
            <h2 className="font-semibold text-white">Data Processing Agreement</h2>
            {dpa?.is_current ? (
              <span className="ml-auto text-xs px-2 py-0.5 rounded bg-green-500/20 text-green-400">
                Acknowledged
              </span>
            ) : (
              <span className="ml-auto text-xs px-2 py-0.5 rounded bg-amber-500/20 text-amber-400">
                Not acknowledged
              </span>
            )}
          </div>
          {dpa ? (
            <div className="space-y-3">
              <p className="text-sm text-slate-300">{dpa.summary}</p>
              <ul className="text-xs text-slate-400 list-disc pl-5 space-y-1">
                {(dpa.clauses || []).map((c, i) => <li key={i}>{c}</li>)}
              </ul>
              <div className="flex items-center gap-3 pt-1">
                <span className="text-xs text-slate-500">Version {dpa.version}</span>
                {!dpa.is_current ? (
                  <button
                    type="button"
                    onClick={handleAcknowledgeDpa}
                    disabled={ackingDpa}
                    className="btn-primary text-sm ml-auto flex items-center gap-2"
                  >
                    <ShieldCheckIcon className="w-4 h-4" />
                    {ackingDpa ? 'Acknowledging…' : 'Acknowledge DPA'}
                  </button>
                ) : (
                  <span className="text-xs text-slate-500 ml-auto">
                    Acknowledged {fmtDateTime(dpa.acknowledged_at)}
                    {dpa.acknowledged_by ? ` by ${dpa.acknowledged_by}` : ''}
                  </span>
                )}
              </div>
            </div>
          ) : (
            <p className="text-sm text-slate-500">No DPA information available.</p>
          )}
        </WorkspaceSection>

        <WorkspaceSection>
          <div className="flex items-center gap-2 mb-2">
            <ClockIcon className="w-5 h-5 text-primary-400" />
            <h2 className="font-semibold text-white">Retention Periods</h2>
          </div>
          {[
            ['attendance_retention_days', 'Attendance retention (days)', '0 = retain indefinitely'],
            ['student_data_retention_days', 'Inactive student data retention (days)', '0 = retain indefinitely'],
            ['media_retention_days', 'Temporary media retention (days)', 'Purge enrollment & unknown snapshots'],
            ['reenrollment_period_days', 'Re-enrollment reminder period (days)', '0 = disabled'],
          ].map(([key, label, help]) => (
            <div key={key} className="flex items-center justify-between gap-4 py-2.5 border-b border-slate-800 last:border-0">
              <div>
                <p className="text-sm font-medium text-white">{label}</p>
                <p className="text-xs text-slate-400">{help}</p>
              </div>
              <input
                type="number"
                min="0"
                value={retention[key]}
                onChange={e => setRetention({ ...retention, [key]: e.target.value })}
                className="input w-24 text-right text-sm"
                aria-label={label}
              />
            </div>
          ))}
          <div className="pt-3">
            <button type="button" onClick={handleSaveRetention} disabled={savingRetention} className="btn-primary text-sm">
              {savingRetention ? 'Saving…' : 'Save retention settings'}
            </button>
          </div>
        </WorkspaceSection>
      </div>

      {/* Re-consent Queue + Policy Versions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <WorkspaceSection>
          <div className="flex items-center gap-2 mb-2">
            <ExclamationTriangleIcon className="w-5 h-5 text-amber-400" />
            <h2 className="font-semibold text-white">Students Needing Re-Consent</h2>
            <span className="ml-auto text-xs text-slate-400">{reconsent.length}</span>
          </div>
          {reconsent.length === 0 ? (
            <p className="text-sm text-slate-500 py-3">
              All recorded consents are up to date with policy v{policyVersions?.current_version || 'current'}.
            </p>
          ) : (
            <div className="divide-y divide-slate-800">
              {reconsent.slice(0, 25).map(s => (
                <div key={s.student_id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div>
                    <span className="text-slate-200 font-medium">{s.full_name}</span>
                    <span className="text-xs text-slate-500 font-mono ml-2">{s.student_identifier}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-amber-400">v{s.policy_version}</span>
                    <button
                      type="button"
                      disabled={consentAction === 'grant'}
                      onClick={() => handleConsentAction('grant', s)}
                      className="btn-secondary text-xs px-2 py-1"
                    >
                      Re-grant current
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </WorkspaceSection>

        <WorkspaceSection>
          <div className="flex items-center gap-2 mb-2">
            <DocumentCheckIcon className="w-5 h-5 text-primary-400" />
            <h2 className="font-semibold text-white">Biometric Consent Policy Versions</h2>
            <span className="ml-auto text-xs text-slate-400">
              Current v{policyVersions?.current_version || '—'}
            </span>
          </div>
          <div className="space-y-2 max-h-64 overflow-y-auto">
            {(policyVersions?.versions || []).map(v => (
              <details key={v.version} className="border border-slate-800 rounded-lg p-3">
                <summary className="cursor-pointer flex items-center justify-between text-sm text-white">
                  <span>Policy v{v.version} · effective {v.effective_date}</span>
                  <span className={v.is_current ? 'badge-success' : 'badge-warning'}>
                    {v.is_current ? 'Current' : 'Superseded'}
                  </span>
                </summary>
                <p className="text-xs text-slate-400 mt-2 font-medium">{v.summary}</p>
                <p className="text-xs text-slate-300 mt-1.5 whitespace-pre-wrap bg-slate-950/60 p-2.5 rounded">
                  {v.text}
                </p>
              </details>
            ))}
            {!policyVersions?.versions?.length && (
              <p className="text-sm text-slate-500">Policy version history unavailable.</p>
            )}
          </div>
        </WorkspaceSection>
      </div>

      {/* Deletion Receipts with Anonymized Historical Totals + Authenticated Blob Export */}
      <WorkspaceSection>
        <div className="flex items-center gap-2 mb-3">
          <TrashIcon className="w-5 h-5 text-primary-400" />
          <h2 className="font-semibold text-white">Deletion Receipts &amp; Preserved Historical Totals</h2>
          <span className="ml-auto text-xs text-slate-400">{receipts.length} recorded</span>
        </div>
        {receipts.length === 0 ? (
          <p className="text-sm text-slate-500 py-4 text-center">No biometric deletions recorded yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  <th className="pb-2 pr-3">Receipt #</th>
                  <th className="pb-2 pr-3">Student ID</th>
                  <th className="pb-2 pr-3">Trigger</th>
                  <th className="pb-2 pr-3">Erased</th>
                  <th className="pb-2 pr-3">Anonymized Historical Totals Preserved</th>
                  <th className="pb-2 pr-3">Timestamp</th>
                  <th className="pb-2 text-right">Export</th>
                </tr>
              </thead>
              <tbody>
                {receipts.map(r => {
                  const totals = r.anonymized_historical_totals || {};
                  return (
                    <tr key={r.id || r.receipt_number} className="border-b border-slate-800/60">
                      <td className="py-2.5 pr-3 font-mono text-xs text-primary-300">{r.receipt_number}</td>
                      <td className="py-2.5 pr-3 font-mono text-xs text-slate-200">{r.student_identifier}</td>
                      <td className="py-2.5 pr-3 text-xs text-slate-300">{(r.trigger || '').replace(/_/g, ' ')}</td>
                      <td className="py-2.5 pr-3 text-xs text-slate-400">
                        {r.deleted_embeddings} template(s), {r.deleted_photos} photo(s)
                      </td>
                      <td className="py-2.5 pr-3 text-xs">
                        {totals.total_records > 0 ? (
                          <span className="text-green-400">
                            {totals.records_preserved ?? totals.total_records} record(s) kept anonymously ({totals.present_count ?? 0} present, {totals.avg_attendance_pct ?? 0}% avg)
                          </span>
                        ) : (
                          <span className="text-slate-500">0 historical records</span>
                        )}
                      </td>
                      <td className="py-2.5 pr-3 text-xs text-slate-400 whitespace-nowrap">{fmtDateTime(r.created_at)}</td>
                      <td className="py-2.5 text-right">
                        <button
                          type="button"
                          onClick={() => handleExportDeletionReceipt(r.receipt_number)}
                          disabled={exportingReceipt === r.receipt_number}
                          className="btn-secondary text-xs px-2.5 py-1 inline-flex items-center gap-1"
                        >
                          <ArrowDownTrayIcon className="w-3.5 h-3.5" />
                          {exportingReceipt === r.receipt_number ? 'Exporting…' : 'JSON'}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </WorkspaceSection>

      {/* Consent & Evidence Inspection Drawer */}
      {inspecting && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/50"
          onClick={() => { if (!consentAction) setInspecting(null); }}
        >
          <aside
            className="w-full max-w-lg bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5"
            onClick={e => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-label="Consent evidence"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <UserIcon className="w-5 h-5 text-primary-400" />
                  {inspecting.student.full_name}
                </h2>
                <p className="text-xs text-slate-500 mt-0.5 font-mono">
                  {inspecting.student.student_identifier || inspecting.student.student_id}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setInspecting(null)}
                disabled={!!consentAction}
                className="text-slate-400 hover:text-white disabled:opacity-50"
                aria-label="Close drawer"
              >
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            {inspectLoading ? (
              <LoadingSpinner className="h-32" />
            ) : (
              <>
                <div className="space-y-2">
                  <h3 className="text-xs uppercase tracking-wide text-slate-500">Consent state</h3>
                  {inspecting.consentError ? (
                    <p className="text-sm text-red-400">{inspecting.consentError}</p>
                  ) : inspecting.consent ? (
                    <dl className="space-y-1.5 text-sm">
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">State</dt>
                        <dd>
                          <span className={stateBadge(inspecting.consent.consent_state)}>
                            {inspecting.consent.consent_state || 'pending'}
                          </span>
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Policy version</dt>
                        <dd className="text-slate-200 text-xs">{inspecting.consent.policy_version ? `v${inspecting.consent.policy_version}` : '—'}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Active templates</dt>
                        <dd className="text-slate-200 text-xs">{inspecting.consent.template_count ?? 0}</dd>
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

                <div className="space-y-2">
                  <h3 className="text-xs uppercase tracking-wide text-slate-500">Versioned consent evidence</h3>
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
                        <dt className="text-slate-500">Recorded by</dt>
                        <dd className="text-slate-200 text-xs break-all text-right">
                          {inspecting.evidence.recorded_by || '—'}
                        </dd>
                      </div>
                      {inspecting.evidence.policy_text_snapshot && (
                        <div className="pt-2">
                          <dt className="text-slate-500 mb-1">Verbatim policy snapshot at consent</dt>
                          <dd className="text-slate-300 text-xs bg-slate-800/60 rounded-lg p-3 max-h-48 overflow-y-auto whitespace-pre-wrap">
                            {inspecting.evidence.policy_text_snapshot}
                          </dd>
                        </div>
                      )}
                    </dl>
                  )}
                </div>

                <div className="space-y-2 pt-2 border-t border-slate-800">
                  <h3 className="text-xs uppercase tracking-wide text-slate-500">Compliance actions</h3>
                  <div className="flex flex-wrap gap-2">
                    {inspecting.consent?.consent_state !== 'granted' && (
                      <button
                        type="button"
                        onClick={() => handleConsentAction('grant')}
                        disabled={!!consentAction}
                        className="btn-primary text-sm disabled:opacity-50"
                      >
                        {consentAction === 'grant' ? 'Granting…' : 'Grant consent'}
                      </button>
                    )}
                    {inspecting.consent?.consent_state === 'granted' && (
                      <button
                        type="button"
                        onClick={() => handleConsentAction('withdraw')}
                        disabled={!!consentAction}
                        className="btn-secondary text-sm disabled:opacity-50"
                      >
                        {consentAction === 'withdraw' ? 'Withdrawing…' : 'Withdraw consent'}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        const s = inspecting.student;
                        setInspecting(null);
                        openErase(s);
                      }}
                      disabled={!!consentAction}
                      className="btn-danger text-sm flex items-center gap-1.5 disabled:opacity-50"
                    >
                      <TrashIcon className="w-4 h-4" /> Two-step biometric erasure
                    </button>
                  </div>
                </div>
              </>
            )}
          </aside>
        </div>
      )}

      {/* Two-Step Biometric Erasure Modal */}
      {eraseTarget && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/65 p-4"
          onClick={closeErase}
          role="dialog"
          aria-modal="true"
          aria-labelledby="erase-title"
        >
          <div
            className="w-full max-w-lg bg-slate-900 border border-slate-700 rounded-xl shadow-2xl p-6"
            onClick={e => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 mb-4">
              <div>
                <h2 id="erase-title" className="text-lg font-semibold text-white flex items-center gap-2">
                  <ExclamationTriangleIcon className="w-5 h-5 text-red-400" />
                  Two-Step Biometric Erasure
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Step {eraseStep === 3 ? 'Complete' : `${eraseStep} of 2`}
                </p>
              </div>
              <button
                type="button"
                onClick={closeErase}
                disabled={erasing}
                className="text-slate-400 hover:text-white disabled:opacity-50"
                aria-label="Close erasure modal"
              >
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            {eraseStep === 3 && eraseResult ? (
              <div className="space-y-4">
                <div className="flex items-start gap-3 text-green-400">
                  <CheckCircleIcon className="w-6 h-6 mt-0.5 shrink-0" />
                  <div className="text-sm">
                    <p className="font-semibold text-white">Biometric data erased &amp; receipt issued</p>
                    <p className="text-slate-400 mt-1">
                      {eraseTarget.full_name} ({expectedConfirmId})
                    </p>
                  </div>
                </div>
                <dl className="text-sm bg-slate-800/70 rounded-lg p-4 space-y-2">
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-400">Deletion Receipt</dt>
                    <dd className="font-mono text-xs text-primary-300">{eraseResult.receipt_number || '—'}</dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-400">Biometric templates erased</dt>
                    <dd className="text-white">{eraseResult.deleted_embeddings ?? 0}</dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-400">Enrollment photos erased</dt>
                    <dd className="text-white">{eraseResult.deleted_photos ?? 0}</dd>
                  </div>
                </dl>

                {/* Preserved anonymized historical totals */}
                {eraseResult.anonymized_historical_totals && (
                  <div className="rounded-lg border border-green-500/30 bg-green-500/10 p-3.5 space-y-1.5">
                    <p className="text-xs font-semibold text-green-300">
                      Anonymized Historical Totals Preserved (No PII Retained)
                    </p>
                    <div className="grid grid-cols-3 gap-2 text-xs text-slate-200 pt-1">
                      <div>
                        <span className="text-slate-400 block">Records kept</span>
                        <strong>{eraseResult.anonymized_historical_totals.records_preserved ?? eraseResult.anonymized_historical_totals.total_records ?? 0}</strong>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Present</span>
                        <strong>{eraseResult.anonymized_historical_totals.present_count ?? 0}</strong>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Avg %</span>
                        <strong>{eraseResult.anonymized_historical_totals.avg_attendance_pct ?? 0}%</strong>
                      </div>
                    </div>
                  </div>
                )}

                <div className="flex justify-between items-center gap-3 pt-2">
                  {eraseResult.receipt_number && (
                    <button
                      type="button"
                      onClick={() => handleExportDeletionReceipt(eraseResult.receipt_number)}
                      className="btn-secondary text-xs flex items-center gap-1.5"
                    >
                      <ArrowDownTrayIcon className="w-3.5 h-3.5" /> Download Receipt JSON
                    </button>
                  )}
                  <button type="button" onClick={closeErase} className="btn-primary text-sm ml-auto">
                    Done
                  </button>
                </div>
              </div>
            ) : eraseStep === 1 ? (
              <div className="space-y-4">
                {erasePreviewLoading ? (
                  <LoadingSpinner className="h-32" />
                ) : (
                  <>
                    <p className="text-sm text-slate-300">
                      Review the exact scope of biometric erasure for{' '}
                      <span className="font-semibold text-white">{eraseTarget.full_name}</span>{' '}
                      (<span className="font-mono text-xs">{expectedConfirmId}</span>).
                    </p>
                    <div className="grid grid-cols-2 gap-3 text-sm bg-slate-800/60 rounded-lg p-3.5">
                      <div>
                        <p className="text-xs text-slate-400">Face templates to erase</p>
                        <p className="text-lg font-semibold text-red-400">{erasePreview?.embeddings_count ?? 0}</p>
                      </div>
                      <div>
                        <p className="text-xs text-slate-400">Enrollment photos to erase</p>
                        <p className="text-lg font-semibold text-red-400">{erasePreview?.photos_count ?? 0}</p>
                      </div>
                    </div>
                    <div className="rounded-lg border border-green-500/30 bg-green-500/10 p-3.5 text-xs text-green-200 space-y-1">
                      <p className="font-semibold text-green-300">
                        Preserved Anonymized Historical Totals (Never Deleted)
                      </p>
                      <p>
                        {erasePreview?.historical_totals_to_preserve?.total_records ?? 0} attendance record(s) across{' '}
                        {erasePreview?.historical_totals_to_preserve?.courses_count ?? 0} course(s) will be anonymized in-place
                        so institution reports remain accurate.
                      </p>
                    </div>
                    <div className="flex justify-end gap-3">
                      <button type="button" onClick={closeErase} className="btn-secondary text-sm">
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={erasePreviewLoading || !erasePreview}
                        onClick={() => setEraseStep(2)}
                        className="btn-danger text-sm disabled:opacity-50"
                      >
                        Continue to Step 2
                      </button>
                    </div>
                  </>
                )}
              </div>
            ) : (
              <div className="space-y-4">
                <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">
                  This action permanently removes biometric templates and photos and cannot be undone. Historical attendance totals will be preserved anonymously and an immutable deletion receipt will be issued.
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="erase-confirm-id">
                    Type student ID <span className="font-mono text-white">{expectedConfirmId}</span> to confirm
                  </label>
                  <input
                    id="erase-confirm-id"
                    className="input text-sm font-mono"
                    placeholder={expectedConfirmId}
                    value={eraseConfirmText}
                    onChange={e => setEraseConfirmText(e.target.value)}
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="erase-reason">
                    Reason (recorded on the immutable deletion receipt)
                  </label>
                  <textarea
                    id="erase-reason"
                    className="input text-sm min-h-[68px]"
                    placeholder="e.g. Student requested erasure under data-protection policy"
                    value={eraseReason}
                    onChange={e => setEraseReason(e.target.value)}
                    maxLength={500}
                  />
                </div>
                <label className="flex items-start gap-2 text-sm text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={eraseAck}
                    onChange={e => setEraseAck(e.target.checked)}
                    className="mt-1"
                  />
                  <span>
                    I confirm permanent biometric erasure for {eraseTarget.full_name}.
                  </span>
                </label>
                <div className="flex justify-end gap-3">
                  <button
                    type="button"
                    onClick={() => setEraseStep(1)}
                    disabled={erasing}
                    className="btn-secondary text-sm"
                  >
                    Back
                  </button>
                  <button
                    type="button"
                    onClick={handleConfirmErase}
                    disabled={!canSubmitErase}
                    className="btn-danger text-sm disabled:opacity-50"
                  >
                    {erasing ? 'Erasing…' : 'Confirm & Erase Permanently'}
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
