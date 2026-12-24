import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import { CheckCircleIcon, ClockIcon } from '@heroicons/react/24/outline';

const STATUS_META = {
  intake: { label: 'Intake', tone: 'slate', step: 0 },
  pending_verification: { label: 'Intake', tone: 'slate', step: 0 },
  pending_approval: { label: 'Pending approval', tone: 'amber', step: 1 },
  proof_verified: { label: 'Proof verified', tone: 'blue', step: 2 },
  approved: { label: 'Approved', tone: 'green', step: 3 },
  trial_active: { label: 'Trial active', tone: 'green', step: 4 },
  rejected: { label: 'Rejected', tone: 'red', step: -1 },
  suspended: { label: 'Suspended', tone: 'red', step: -1 },
  expired: { label: 'Expired', tone: 'red', step: -1 },
  archived: { label: 'Archived', tone: 'red', step: -1 },
};

const STEPS = ['Application received', 'Email verified', 'Institution proof', 'Platform approval', 'Trial active'];

const TONES = {
  green: 'bg-green-900/30 border-green-700 text-green-400',
  amber: 'bg-amber-900/30 border-amber-700 text-amber-400',
  blue: 'bg-blue-900/30 border-blue-700 text-blue-400',
  red: 'bg-red-900/30 border-red-700 text-red-400',
  slate: 'bg-slate-800 border-slate-700 text-slate-400',
};

/**
 * Pending / suspended / rejected institution landing screen. Shown when the
 * signed-in school admin's institution is not operational yet.
 */
export default function PendingApprovalPage() {
  const [state, setState] = useState('loading');
  const [app, setApp] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api.get('/register/application/')
      .then((r) => { setApp(r.data.data || r.data); setState('ready'); })
      .catch((err) => {
        setError(err.response?.data?.error?.message || 'Could not load application status.');
        setState('error');
      });
  }, []);

  if (state === 'loading') return <LoadingSpinner className="h-64" />;
  if (state === 'error') {
    return <div className="card text-sm text-red-400">{error}</div>;
  }

  const meta = STATUS_META[app.status] || { label: app.status, tone: 'slate', step: 0 };

  return (
    <div className="max-w-2xl mx-auto space-y-6">
      <div className="card space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h1 className="text-xl font-bold text-white">{app.institution_name}</h1>
            <p className="text-sm text-slate-400">Application status for your institution</p>
          </div>
          <span className={`text-xs px-2.5 py-1 rounded-full border ${TONES[meta.tone]}`}>
            {meta.label}
          </span>
        </div>

        {app.status === 'rejected' && (
          <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm">
            <strong>Reason:</strong> {app.rejection_reason || 'Not provided.'}
          </div>
        )}
        {app.status === 'suspended' && (
          <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm">
            Your institution has been suspended. Contact FaceTrack support.
          </div>
        )}
        {app.status === 'expired' && (
          <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm">
            Your trial has expired. Contact FaceTrack support to upgrade.
          </div>
        )}

        <ol className="space-y-3 pt-2">
          {STEPS.map((label, idx) => {
            const done = meta.step > idx;
            const current = meta.step === idx;
            return (
              <li key={label} className="flex items-center gap-3">
                {done ? (
                  <CheckCircleIcon className="w-5 h-5 text-green-400 shrink-0" />
                ) : current ? (
                  <ClockIcon className="w-5 h-5 text-amber-400 shrink-0" />
                ) : (
                  <span className="w-5 h-5 rounded-full border border-slate-700 shrink-0" />
                )}
                <span className={`text-sm ${
                  done ? 'text-slate-300' : current ? 'text-white font-medium' : 'text-slate-500'}`}>
                  {label}
                </span>
              </li>
            );
          })}
        </ol>

        {app.status === 'proof_verified' && (
          <p className="text-xs text-slate-400">
            Your institution has been verified and is waiting for a platform administrator
            to approve it.
          </p>
        )}
        {app.status === 'approved' && (
          <p className="text-xs text-slate-400">
            Approved! A platform administrator will activate your trial shortly.
          </p>
        )}
      </div>

      <p className="text-center text-xs text-slate-500">
        Need help? Contact <a href="mailto:support@facetrack.app" className="text-primary-400 hover:underline">support@facetrack.app</a>
        {' · '}
        <Link to="/login" className="hover:text-slate-300">Sign in with another account</Link>
      </p>
    </div>
  );
}
