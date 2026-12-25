import React from 'react';
import { DocumentCheckIcon } from '@heroicons/react/24/outline';

/**
 * Phase 4 — Versioned Session Receipts & Override Audit Trail inside /sessions/:id.
 */
export default function ReceiptHistoryPanel({ receipts = [], overrides = [] }) {
  return (
    <div className="card space-y-5" data-testid="receipt-history-panel">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold text-white flex items-center gap-2">
            <DocumentCheckIcon className="w-5 h-5 text-primary-400" />
            Versioned Session Receipts ({receipts.length})
          </h3>
          <p className="text-xs text-slate-400 mt-0.5">
            Each finalization issues v1; every manual override issues a new cryptographic receipt version linked via <code>supersedes_receipt</code>.
          </p>
        </div>
      </div>

      {receipts.length === 0 ? (
        <p className="text-xs text-slate-500">
          No attendance receipt issued yet. Finalize the session to issue Receipt v1.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 text-left">
                <th className="py-2 px-3">Version</th>
                <th className="py-2 px-3">Receipt #</th>
                <th className="py-2 px-3">Type</th>
                <th className="py-2 px-3">Canonical SHA-256</th>
                <th className="py-2 px-3">Supersedes / Reason</th>
                <th className="py-2 px-3">Status</th>
              </tr>
            </thead>
            <tbody>
              {receipts.map((r) => (
                <tr
                  key={r.id}
                  data-testid={`receipt-row-v${r.version}`}
                  className="border-b border-slate-800/50 last:border-0"
                >
                  <td className="py-2.5 px-3 font-mono font-semibold text-white">v{r.version}</td>
                  <td className="py-2.5 px-3 font-mono text-primary-300">{r.receipt_number}</td>
                  <td className="py-2.5 px-3 text-slate-300">
                    {String(r.receipt_type || '').replace(/_/g, ' ')}
                  </td>
                  <td className="py-2.5 px-3 font-mono text-slate-400">
                    {(r.canonical_hash || '').slice(0, 14)}…
                    <span className="block text-[10px] text-slate-500">{r.signature_algorithm}</span>
                  </td>
                  <td className="py-2.5 px-3 text-slate-300">
                    {r.supersedes_receipt_number && (
                      <span className="block font-mono text-[11px] text-amber-300">
                        Supersedes {r.supersedes_receipt_number}
                      </span>
                    )}
                    <span>{r.reason || '—'}</span>
                  </td>
                  <td className="py-2.5 px-3">
                    {r.is_current ? (
                      <span className="badge-success">Current</span>
                    ) : (
                      <span className="badge-info">Superseded</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Override History */}
      {overrides.length > 0 && (
        <div className="pt-4 border-t border-slate-800 space-y-2">
          <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
            Manual Override Audit Trail ({overrides.length})
          </h4>
          <div className="space-y-1.5">
            {overrides.map((ov) => (
              <div key={ov.id} className="rounded bg-slate-800/50 px-3 py-2 text-xs flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="text-white font-medium">{ov.student_name}</span>
                  <span className="text-slate-400 ml-1.5">({ov.student_code})</span>
                  <span className="text-slate-300 ml-2">
                    {ov.previous_status} → <strong className="text-primary-300">{ov.updated_status}</strong>
                  </span>
                </div>
                <span className="text-slate-400">
                  {ov.reason} · by {ov.user_email || 'staff'}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
