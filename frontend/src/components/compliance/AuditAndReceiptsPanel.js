import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  ShieldCheckIcon, DocumentMagnifyingGlassIcon, ArrowDownTrayIcon,
  ArrowPathIcon, XMarkIcon, MagnifyingGlassIcon, CheckCircleIcon,
  ExclamationTriangleIcon, LinkIcon, KeyIcon, FingerPrintIcon,
} from '@heroicons/react/24/outline';
import api, {
  downloadFile, downloadFileWithParams, extractApiError, extractApiErrorSync,
} from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceError, WorkspaceSection } from '../common/WorkspaceHeader';

const fmtDateTime = (v) => {
  if (!v) return '—';
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString();
};

export default function AuditAndReceiptsPanel() {
  const [subTab, setSubTab] = useState('receipts'); // 'receipts' | 'audit-logs'

  // ── Session Receipts state ───────────────────────────────────────────
  const [receipts, setReceipts] = useState([]);
  const [receiptSummary, setReceiptSummary] = useState(null);
  const [receiptsLoading, setReceiptsLoading] = useState(true);
  const [receiptError, setReceiptError] = useState(null);
  const [receiptSearch, setReceiptSearch] = useState('');
  const [algFilter, setAlgFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [exportingReceipt, setExportingReceipt] = useState(null);

  // Receipt detail + cryptographic verification + lineage drawer
  const [selectedReceipt, setSelectedReceipt] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);

  // ── Audit Logs state ─────────────────────────────────────────────────
  const [logs, setLogs] = useState([]);
  const [logsLoading, setLogsLoading] = useState(true);
  const [logsError, setLogsError] = useState(null);
  const [logSearch, setLogSearch] = useState('');
  const [actionFilter, setActionFilter] = useState('');
  const [exportingLogs, setExportingLogs] = useState(false);

  const loadReceipts = useCallback(async () => {
    setReceiptsLoading(true);
    setReceiptError(null);
    try {
      const params = {};
      if (receiptSearch.trim()) params.search = receiptSearch.trim();
      if (algFilter) params.algorithm = algFilter;
      if (typeFilter) params.receipt_type = typeFilter;
      const r = await api.get('/admin-monitor/session-receipts/', { params });
      const d = r.data?.data || r.data || {};
      setReceipts(d.results || []);
      setReceiptSummary(d.summary || null);
    } catch (err) {
      setReceiptError(extractApiErrorSync(err, 'Failed to load session receipts'));
    } finally {
      setReceiptsLoading(false);
    }
  }, [receiptSearch, algFilter, typeFilter]);

  const loadLogs = useCallback(async () => {
    setLogsLoading(true);
    setLogsError(null);
    try {
      const params = { page_size: 150 };
      if (logSearch.trim()) params.search = logSearch.trim();
      if (actionFilter.trim()) params.action = actionFilter.trim();
      const r = await api.get('/admin-monitor/audit-logs/', { params });
      const d = r.data?.data || r.data || {};
      setLogs(d.results || (Array.isArray(d) ? d : []));
    } catch (err) {
      setLogsError(extractApiErrorSync(err, 'Failed to load audit logs'));
    } finally {
      setLogsLoading(false);
    }
  }, [logSearch, actionFilter]);

  useEffect(() => {
    const t = setTimeout(() => { loadReceipts(); }, 200);
    return () => clearTimeout(t);
  }, [loadReceipts]);

  useEffect(() => {
    const t = setTimeout(() => { loadLogs(); }, 200);
    return () => clearTimeout(t);
  }, [loadLogs]);

  const openReceiptDetail = async (receiptId) => {
    setDetailLoading(true);
    try {
      const r = await api.get(`/admin-monitor/session-receipts/${receiptId}/`);
      setSelectedReceipt(r.data?.data || r.data);
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not load receipt detail'));
    } finally {
      setDetailLoading(false);
    }
  };

  const handleVerifyReceipt = async (receiptId) => {
    setVerifying(true);
    try {
      const r = await api.post(`/admin-monitor/session-receipts/${receiptId}/verify/`);
      const d = r.data?.data || r.data;
      setSelectedReceipt(prev => (prev && prev.id === receiptId ? {
        ...prev,
        verification: d.verification,
        chain: d.chain,
      } : prev));
      if (d.verification?.verified && d.chain?.chain_valid) {
        toast.success(`Cryptographically verified (${d.verification.signature_algorithm})`);
      } else {
        toast.error('Verification failed — check canonical hash or signature integrity');
      }
      loadLogs();
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Verification request failed'));
    } finally {
      setVerifying(false);
    }
  };

  const handleExportReceiptJSON = async (receipt) => {
    setExportingReceipt(receipt.id);
    try {
      const saved = await downloadFile(
        `/admin-monitor/session-receipts/${receipt.id}/export/`,
        `${receipt.receipt_number || 'session-receipt'}.json`
      );
      toast.success(`Downloaded ${saved}`);
    } catch (err) {
      toast.error(await extractApiError(err, 'Receipt export failed'));
    } finally {
      setExportingReceipt(null);
    }
  };

  const handleExportAuditCSV = async () => {
    setExportingLogs(true);
    try {
      const params = {};
      if (logSearch.trim()) params.search = logSearch.trim();
      if (actionFilter.trim()) params.action = actionFilter.trim();
      const saved = await downloadFileWithParams(
        '/admin-monitor/audit-logs/export/',
        params,
        'facetrack-audit-logs.csv'
      );
      toast.success(`Downloaded ${saved}`);
    } catch (err) {
      toast.error(await extractApiError(err, 'Audit export failed'));
    } finally {
      setExportingLogs(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Sub-tab bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="flex gap-2" role="tablist" aria-label="Audit and receipts views">
          <button
            type="button"
            role="tab"
            aria-selected={subTab === 'receipts'}
            onClick={() => setSubTab('receipts')}
            className={`px-3.5 py-1.5 rounded-lg text-sm font-medium transition-colors flex items-center gap-2 ${
              subTab === 'receipts' ? 'bg-primary-600 text-white' : 'bg-slate-900 text-slate-400 hover:text-white'
            }`}
          >
            <FingerPrintIcon className="w-4 h-4" /> HMAC / Ed25519 Session Receipts
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={subTab === 'audit-logs'}
            onClick={() => setSubTab('audit-logs')}
            className={`px-3.5 py-1.5 rounded-lg text-sm font-medium transition-colors flex items-center gap-2 ${
              subTab === 'audit-logs' ? 'bg-primary-600 text-white' : 'bg-slate-900 text-slate-400 hover:text-white'
            }`}
          >
            <DocumentMagnifyingGlassIcon className="w-4 h-4" /> System Audit Logs
          </button>
        </div>
        <button
          type="button"
          onClick={() => { loadReceipts(); loadLogs(); }}
          className="btn-secondary text-xs flex items-center gap-1.5"
        >
          <ArrowPathIcon className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      {subTab === 'receipts' && (
        <div className="space-y-4">
          {/* Summary KPIs */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="card text-center">
              <p className="text-2xl font-bold text-white">{receiptSummary?.total ?? receipts.length}</p>
              <p className="text-xs text-slate-400 mt-1">Total Session Receipts</p>
            </div>
            <div className="card text-center">
              <p className="text-2xl font-bold text-green-400">{receiptSummary?.ed25519_count ?? 0}</p>
              <p className="text-xs text-slate-400 mt-1">Ed25519 Signed</p>
            </div>
            <div className="card text-center">
              <p className="text-2xl font-bold text-primary-400">{receiptSummary?.hmac_count ?? 0}</p>
              <p className="text-xs text-slate-400 mt-1">HMAC-SHA256 Signed</p>
            </div>
            <div className="card text-center">
              <p className="text-2xl font-bold text-amber-400">{receiptSummary?.override_revisions ?? 0}</p>
              <p className="text-xs text-slate-400 mt-1">Override Revisions</p>
            </div>
          </div>

          <WorkspaceSection>
            <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
              <div>
                <h3 className="font-semibold text-white flex items-center gap-2">
                  <ShieldCheckIcon className="w-5 h-5 text-primary-400" />
                  Signed Session Attendance Receipts
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Canonical JSON SHA-256 hashed receipts with Ed25519 / HMAC-SHA256 signatures and full{' '}
                  <code className="text-slate-300">supersedes_receipt_id</code> version lineage.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap gap-3 mb-4">
              <div className="relative flex-1 min-w-[200px]">
                <MagnifyingGlassIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                <input
                  className="input pl-9 text-sm"
                  placeholder="Search receipt #, session code, course…"
                  value={receiptSearch}
                  onChange={e => setReceiptSearch(e.target.value)}
                  aria-label="Search session receipts"
                />
              </div>
              <select
                value={algFilter}
                onChange={e => setAlgFilter(e.target.value)}
                className="input w-40 text-sm"
                aria-label="Filter by signing algorithm"
              >
                <option value="">All algorithms</option>
                <option value="Ed25519">Ed25519</option>
                <option value="HMAC-SHA256">HMAC-SHA256</option>
              </select>
              <select
                value={typeFilter}
                onChange={e => setTypeFilter(e.target.value)}
                className="input w-44 text-sm"
                aria-label="Filter by receipt type"
              >
                <option value="">All types</option>
                <option value="session_finalization">Finalization</option>
                <option value="override_revision">Override revision</option>
              </select>
            </div>

            {receiptError ? (
              <WorkspaceError message={receiptError} />
            ) : receiptsLoading ? (
              <LoadingSpinner className="h-36" />
            ) : receipts.length === 0 ? (
              <p className="text-sm text-slate-500 py-8 text-center">
                No session receipts issued yet. Finalize a session to generate a signed receipt.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-slate-400 text-left border-b border-slate-800">
                      <th className="pb-2 pr-3">Receipt #</th>
                      <th className="pb-2 pr-3">Session / Course</th>
                      <th className="pb-2 pr-3">Version</th>
                      <th className="pb-2 pr-3">Algorithm</th>
                      <th className="pb-2 pr-3">Canonical SHA-256</th>
                      <th className="pb-2 pr-3">Supersedes</th>
                      <th className="pb-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {receipts.map(r => (
                      <tr key={r.id} className="border-b border-slate-800/60">
                        <td className="py-2.5 pr-3 font-mono text-xs text-primary-300">{r.receipt_number}</td>
                        <td className="py-2.5 pr-3 text-xs">
                          <p className="text-white font-medium">{r.course_code || 'Session'}</p>
                          <p className="text-slate-400 font-mono">{r.session_code} · {r.session_date}</p>
                        </td>
                        <td className="py-2.5 pr-3 text-xs">
                          <span className={r.is_current ? 'badge-success' : 'badge-warning'}>
                            v{r.version} {r.is_current ? 'Current' : 'Superseded'}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3 text-xs">
                          <span className={`px-2 py-0.5 rounded font-mono ${
                            r.signature_algorithm === 'Ed25519'
                              ? 'bg-emerald-500/20 text-emerald-300'
                              : 'bg-sky-500/20 text-sky-300'
                          }`}>
                            {r.signature_algorithm}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-xs text-slate-300">
                          {(r.canonical_hash || '').slice(0, 14)}…
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-xs text-slate-400">
                          {r.supersedes_receipt_id ? `${r.supersedes_receipt_id.slice(0, 8)}…` : '—'}
                        </td>
                        <td className="py-2.5 text-right whitespace-nowrap space-x-2">
                          <button
                            type="button"
                            onClick={() => openReceiptDetail(r.id)}
                            className="btn-secondary text-xs px-2.5 py-1"
                          >
                            Inspect &amp; Verify
                          </button>
                          <button
                            type="button"
                            onClick={() => handleExportReceiptJSON(r)}
                            disabled={exportingReceipt === r.id}
                            className="btn-secondary text-xs px-2.5 py-1 inline-flex items-center gap-1"
                          >
                            <ArrowDownTrayIcon className="w-3.5 h-3.5" />
                            {exportingReceipt === r.id ? 'Exporting…' : 'JSON'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </WorkspaceSection>
        </div>
      )}

      {subTab === 'audit-logs' && (
        <WorkspaceSection>
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <div>
              <h3 className="font-semibold text-white">System Audit Trail</h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Institution-scoped immutable log of privileged compliance, attendance, and security actions.
              </p>
            </div>
            <button
              type="button"
              onClick={handleExportAuditCSV}
              disabled={exportingLogs}
              className="btn-primary text-xs flex items-center gap-1.5 disabled:opacity-60"
            >
              <ArrowDownTrayIcon className="w-3.5 h-3.5" />
              {exportingLogs ? 'Exporting…' : 'Export Audit CSV'}
            </button>
          </div>

          <div className="flex flex-wrap gap-3 mb-4">
            <div className="relative flex-1 min-w-[200px]">
              <MagnifyingGlassIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
              <input
                className="input pl-9 text-sm"
                placeholder="Search action, resource ID, or actor email…"
                value={logSearch}
                onChange={e => setLogSearch(e.target.value)}
                aria-label="Search audit logs"
              />
            </div>
            <input
              className="input w-48 text-sm"
              placeholder="Filter by action (e.g. ERASED)"
              value={actionFilter}
              onChange={e => setActionFilter(e.target.value)}
              aria-label="Filter audit logs by action"
            />
          </div>

          {logsError ? (
            <WorkspaceError message={logsError} />
          ) : logsLoading ? (
            <LoadingSpinner className="h-36" />
          ) : logs.length === 0 ? (
            <p className="text-sm text-slate-500 py-8 text-center">No audit events match this filter.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-slate-400 text-left border-b border-slate-800">
                    <th className="pb-2 pr-3">Timestamp</th>
                    <th className="pb-2 pr-3">Actor</th>
                    <th className="pb-2 pr-3">Action</th>
                    <th className="pb-2 pr-3">Resource</th>
                    <th className="pb-2 pr-3">IP</th>
                    <th className="pb-2">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map(log => (
                    <tr key={log.id} className="border-b border-slate-800/50 align-top">
                      <td className="py-2.5 pr-3 text-slate-400 text-xs whitespace-nowrap">
                        {fmtDateTime(log.created_at)}
                      </td>
                      <td className="py-2.5 pr-3 text-xs">
                        <p className="text-slate-200">{log.user_email || 'System'}</p>
                        {log.user_role && <p className="text-slate-500">{log.user_role}</p>}
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-xs text-white">{log.action}</td>
                      <td className="py-2.5 pr-3 text-xs text-slate-400">
                        {log.resource_type}{log.resource_id ? ` · ${log.resource_id.slice(0, 12)}` : ''}
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-xs text-slate-400">{log.ip_address || '—'}</td>
                      <td className="py-2.5 text-xs text-slate-400 max-w-xs">
                        {log.extra_data && Object.keys(log.extra_data).length > 0 ? (
                          <details>
                            <summary className="cursor-pointer text-primary-400">View metadata</summary>
                            <pre className="mt-1 text-[11px] bg-slate-950 p-2 rounded overflow-x-auto text-slate-300">
                              {JSON.stringify(log.extra_data, null, 2)}
                            </pre>
                          </details>
                        ) : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </WorkspaceSection>
      )}

      {/* Receipt Detail + Cryptographic Verification + supersedes_receipt_id Lineage Drawer */}
      {(selectedReceipt || detailLoading) && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/55"
          onClick={() => { if (!verifying) setSelectedReceipt(null); }}
        >
          <aside
            className="w-full max-w-2xl bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5"
            onClick={e => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-label="Session receipt verification and lineage"
          >
            {detailLoading && !selectedReceipt ? (
              <LoadingSpinner className="h-48" />
            ) : selectedReceipt && (
              <>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                      <KeyIcon className="w-5 h-5 text-primary-400" />
                      {selectedReceipt.receipt_number}
                    </h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      {selectedReceipt.course_code} · {selectedReceipt.session_code} · Version {selectedReceipt.version}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelectedReceipt(null)}
                    disabled={verifying}
                    className="text-slate-400 hover:text-white"
                    aria-label="Close receipt drawer"
                  >
                    <XMarkIcon className="w-5 h-5" />
                  </button>
                </div>

                {/* Verification status banner */}
                {selectedReceipt.verification && (
                  <div className={`rounded-lg border p-4 space-y-2 ${
                    selectedReceipt.verification.verified && selectedReceipt.chain?.chain_valid
                      ? 'border-green-500/40 bg-green-500/10'
                      : 'border-red-500/40 bg-red-500/10'
                  }`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold flex items-center gap-1.5 text-white">
                        {selectedReceipt.verification.verified ? (
                          <><CheckCircleIcon className="w-5 h-5 text-green-400" /> Cryptographically Verified</>
                        ) : (
                          <><ExclamationTriangleIcon className="w-5 h-5 text-red-400" /> Verification Failed</>
                        )}
                      </span>
                      <button
                        type="button"
                        disabled={verifying}
                        onClick={() => handleVerifyReceipt(selectedReceipt.id)}
                        className="btn-secondary text-xs"
                      >
                        {verifying ? 'Verifying…' : 'Re-verify Signature'}
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-2 text-xs pt-1">
                      <div>
                        <span className="text-slate-400 block">Algorithm</span>
                        <span className="font-mono text-white">{selectedReceipt.signature_algorithm}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Signing Key ID</span>
                        <span className="font-mono text-slate-200 break-all">{selectedReceipt.signing_key_id || '—'}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Canonical SHA-256 Hash</span>
                        <span className="font-mono text-slate-200 break-all">{selectedReceipt.canonical_hash}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Signature Integrity</span>
                        <span className={selectedReceipt.verification.signature_valid ? 'text-green-400' : 'text-red-400'}>
                          {selectedReceipt.verification.signature_valid ? 'Valid' : 'Invalid'}
                          {' · Chain '}
                          {selectedReceipt.chain?.chain_valid ? 'Valid' : 'Broken'}
                        </span>
                      </div>
                    </div>
                  </div>
                )}

                {/* supersedes_receipt_id lineage chain */}
                <div className="space-y-2">
                  <h3 className="text-xs uppercase tracking-wide text-slate-400 flex items-center gap-1.5">
                    <LinkIcon className="w-4 h-4 text-primary-400" />
                    Supersedes Lineage Chain (<code className="normal-case">supersedes_receipt_id</code>)
                  </h3>
                  <div className="space-y-2">
                    {(selectedReceipt.chain?.lineage || []).map((node, idx) => (
                      <button
                        key={node.id}
                        type="button"
                        onClick={() => openReceiptDetail(node.id)}
                        className={`w-full text-left p-3 rounded-lg border text-xs transition-colors ${
                          node.id === selectedReceipt.id
                            ? 'border-primary-500 bg-primary-950/40'
                            : 'border-slate-800 bg-slate-800/40 hover:border-slate-700'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-white">
                            v{node.version} · {node.receipt_number}
                          </span>
                          <span className={node.is_current ? 'badge-success' : 'badge-warning'}>
                            {node.is_current ? 'Current' : 'Superseded'}
                          </span>
                        </div>
                        <p className="text-slate-400 mt-1 font-mono break-all">
                          {idx === 0
                            ? 'Root receipt (supersedes: none)'
                            : `supersedes_receipt_id: ${node.supersedes_receipt_id}`}
                        </p>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Canonical JSON payload */}
                <div className="space-y-2">
                  <h3 className="text-xs uppercase tracking-wide text-slate-400">Canonical JSON Payload</h3>
                  <pre className="text-xs bg-slate-950 border border-slate-800 rounded-lg p-3 max-h-64 overflow-auto text-slate-200">
                    {JSON.stringify(selectedReceipt.canonical_payload || {}, null, 2)}
                  </pre>
                </div>

                <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
                  <button
                    type="button"
                    onClick={() => handleExportReceiptJSON(selectedReceipt)}
                    className="btn-primary text-sm flex items-center gap-1.5"
                  >
                    <ArrowDownTrayIcon className="w-4 h-4" /> Download Receipt JSON
                  </button>
                </div>
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
