import React, { useState } from 'react';
import toast from 'react-hot-toast';
import {
  ArrowDownTrayIcon, TrashIcon, ExclamationTriangleIcon,
  CheckCircleIcon, ShieldCheckIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';

/**
 * Student data-rights page (Phase C7-F).
 *
 *  - Export a JSON copy of the student's personal data.
 *  - Delete biometric data (withdraws consent, issues a deletion receipt).
 */
export default function StudentPrivacy() {
  const [exporting, setExporting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [receipt, setReceipt] = useState(null);

  const handleExport = async () => {
    setExporting(true);
    try {
      const res = await api.get('/student/data/export/');
      const data = res.data.data;
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `facetrack-data-export-${data.student?.student_id || 'me'}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast.success('Data export downloaded');
    } catch (e) {
      toast.error(extractApiErrorSync(e, 'Export failed'));
    } finally {
      setExporting(false);
    }
  };

  const handleDelete = async () => {
    setDeleting(true);
    setReceipt(null);
    try {
      const res = await api.post('/student/data/delete/', {});
      const data = res.data.data;
      setReceipt(data.receipt_number);
      setConfirming(false);
      toast.success('Your biometric data has been deleted');
    } catch (e) {
      toast.error(extractApiErrorSync(e, 'Deletion failed'));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <div>
        <h1 className="text-2xl font-bold text-white">My Data &amp; Privacy</h1>
        <p className="text-slate-400 text-sm mt-1">
          Export a copy of your personal data, or delete your biometric data.
        </p>
      </div>

      {/* Export */}
      <div className="card space-y-3">
        <div className="flex items-center gap-2">
          <ArrowDownTrayIcon className="w-5 h-5 text-primary-400" />
          <h2 className="font-semibold text-white">Export my data</h2>
        </div>
        <p className="text-sm text-slate-400">
          Download a JSON copy of your profile, consent record, attendance history,
          notifications, and deletion receipts. Face templates are encrypted and are
          not included.
        </p>
        <button onClick={handleExport} disabled={exporting}
          className="btn-primary text-sm flex items-center gap-2">
          <ArrowDownTrayIcon className="w-4 h-4" />
          {exporting ? 'Preparing export…' : 'Download my data (JSON)'}
        </button>
      </div>

      {/* Delete */}
      <div className="card space-y-3 border-red-500/30">
        <div className="flex items-center gap-2">
          <TrashIcon className="w-5 h-5 text-red-400" />
          <h2 className="font-semibold text-white">Delete my biometric data</h2>
        </div>
        <p className="text-sm text-slate-400">
          This withdraws your biometric consent, permanently deletes your face template
          and any stored photos, and issues a deletion receipt. Your student account
          stays; you can re-enroll later.
        </p>

        {receipt && (
          <div className="flex items-start gap-2 text-green-400 text-sm">
            <CheckCircleIcon className="w-5 h-5 mt-0.5 shrink-0" />
            <span>Data deleted. Receipt number: <span className="font-mono">{receipt}</span></span>
          </div>
        )}

        {!confirming ? (
          <button onClick={() => setConfirming(true)}
            className="btn-secondary text-sm text-red-400 border-red-500/40 flex items-center gap-2">
            <TrashIcon className="w-4 h-4" />
            Delete my biometric data
          </button>
        ) : (
          <div className="rounded-lg border border-red-500/40 bg-red-500/5 p-4 space-y-3">
            <div className="flex items-start gap-2 text-red-400 text-sm">
              <ExclamationTriangleIcon className="w-5 h-5 mt-0.5 shrink-0" />
              <span>
                This cannot be undone. Your face template will be deleted and you will
                need to re-enroll to be recognised at attendance sessions.
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button onClick={handleDelete} disabled={deleting}
                className="btn-primary text-sm bg-red-600 hover:bg-red-500 flex items-center gap-2">
                <ShieldCheckIcon className="w-4 h-4" />
                {deleting ? 'Deleting…' : 'Yes, delete permanently'}
              </button>
              <button onClick={() => setConfirming(false)} disabled={deleting}
                className="btn-secondary text-sm">
                Cancel
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
