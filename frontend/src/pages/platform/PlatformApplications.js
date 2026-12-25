import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import {
  ClipboardDocumentCheckIcon, CheckCircleIcon, XCircleIcon, PlayIcon,
  KeyIcon, EnvelopeIcon, ArrowPathIcon, ExclamationTriangleIcon,
  BuildingOfficeIcon, ClockIcon, ChevronDownIcon, ChevronRightIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

/* ── Display helpers ─────────────────────────────────────────────────── */

const STATUS_STYLES = {
  submitted: 'badge-warning',
  pending_approval: 'badge-warning',
  proof_verified: 'badge-info',
  approved: 'badge-info',
  trial_active: 'badge-success',
  rejected: 'badge-danger',
  suspended: 'badge-danger',
  expired: 'badge-danger',
  intake: 'badge-warning',
  pending: 'badge-warning',
  accepted: 'badge-success',
  revoked: 'badge-danger',
  active: 'badge-success',
  trial: 'badge-success',
};

function statusClass(status) {
  return STATUS_STYLES[status] || 'badge-warning';
}

function label(status) {
  return (status || '')
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatDate(value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString(undefined, {
    year: 'numeric', month: 'short', day: 'numeric',
    hour: '2-digit', minute: '2-digit',
  });
}

function errMessage(err, fallback) {
  return extractApiErrorSync(err, fallback);
}

/* ── Filter tabs ─────────────────────────────────────────────────────── */

const FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'submitted', label: 'Submitted' },
  { key: 'pending_approval', label: 'Pending approval' },
  { key: 'proof_verified', label: 'Proof verified' },
  { key: 'approved', label: 'Approved' },
  { key: 'trial_active', label: 'Trial active' },
  { key: 'rejected', label: 'Rejected' },
];

/* ── Application card ────────────────────────────────────────────────── */

function ApplicationCard({ app, busy, onApprove, onReject, onActivate }) {
  const [open, setOpen] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');
  const [trialDays, setTrialDays] = useState(30);

  const canApprove = ['submitted', 'pending_approval', 'proof_verified'].includes(app.status);
  const canReject = ['submitted', 'pending_approval', 'proof_verified', 'approved'].includes(app.status);
  const canActivate = app.status === 'approved';

  const submitReject = () => {
    if (reason.trim().length < 5) {
      toast.error('A rejection reason of at least 5 characters is required.');
      return;
    }
    onReject(app, reason.trim());
    setRejecting(false);
  };

  return (
    <div className="card space-y-3">
      {/* Header row */}
      <div className="flex flex-wrap items-start gap-3">
        <div className="w-10 h-10 rounded-lg bg-primary-900/50 flex items-center
                        justify-center flex-shrink-0">
          <BuildingOfficeIcon className="w-5 h-5 text-primary-400" />
        </div>

        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-semibold text-white truncate">{app.institution_name}</p>
            <span className="text-xs text-slate-500 font-mono">{app.institution_code}</span>
            <span className={statusClass(app.status)}>{label(app.status)}</span>
            {app.proof_method && (
              <span className="inline-flex items-center gap-1 text-xs text-slate-400">
                <KeyIcon className="w-3.5 h-3.5" />
                {app.proof_method === 'email_domain' ? 'Institutional domain' : 'Referral code'}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-400 mt-1">
            {app.applicant_name || 'Unnamed applicant'} · {app.applicant_email}
          </p>
          <p className="text-xs text-slate-500 mt-0.5">
            Submitted {formatDate(app.created_at)}
            {app.reviewed_by && (
              <> · reviewed by {app.reviewed_by} on {formatDate(app.reviewed_at)}</>
            )}
          </p>
        </div>

        {/* Actions */}
        <div className="flex flex-wrap items-center gap-2">
          {canApprove && (
            <button
              type="button"
              disabled={busy === app.id}
              onClick={() => onApprove(app)}
              className="btn-primary text-sm flex items-center gap-1.5"
            >
              <CheckCircleIcon className="w-4 h-4" />
              {busy === app.id ? 'Approving…' : 'Approve'}
            </button>
          )}
          {canActivate && (
            <div className="flex items-center gap-1.5">
              <label className="sr-only" htmlFor={`trial-${app.id}`}>Trial days</label>
              <input
                id={`trial-${app.id}`}
                type="number"
                min="1"
                max="365"
                value={trialDays}
                onChange={(e) => setTrialDays(Math.max(1, Number(e.target.value) || 1))}
                className="input w-20 py-1.5 text-sm"
                title="Trial length in days"
              />
              <button
                type="button"
                disabled={busy === app.id}
                onClick={() => onActivate(app, trialDays)}
                className="btn-primary text-sm flex items-center gap-1.5"
              >
                <PlayIcon className="w-4 h-4" />
                {busy === app.id ? 'Activating…' : 'Activate trial'}
              </button>
            </div>
          )}
          {canReject && (
            <button
              type="button"
              disabled={busy === app.id}
              onClick={() => setRejecting((v) => !v)}
              className="btn-secondary text-sm text-red-400 border border-red-500/30
                         flex items-center gap-1.5"
            >
              <XCircleIcon className="w-4 h-4" />
              Reject
            </button>
          )}
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="p-2 text-slate-400 hover:text-white"
            aria-label={open ? 'Hide details' : 'Show details'}
            aria-expanded={open}
          >
            {open ? <ChevronDownIcon className="w-5 h-5" /> : <ChevronRightIcon className="w-5 h-5" />}
          </button>
        </div>
      </div>

      {/* Reject confirmation */}
      {rejecting && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/5 p-4 space-y-2">
          <div className="flex items-start gap-2 text-red-400 text-sm">
            <ExclamationTriangleIcon className="w-5 h-5 mt-0.5 shrink-0" />
            <span>
              Rejecting locks this institution out of the platform. The reason is
              emailed to the applicant and stored on the application.
            </span>
          </div>
          <textarea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            rows={2}
            className="input text-sm"
            placeholder="Reason (min 5 characters)"
            aria-label="Rejection reason"
          />
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy === app.id}
              onClick={submitReject}
              className="btn-danger text-sm"
            >
              {busy === app.id ? 'Rejecting…' : 'Confirm rejection'}
            </button>
            <button
              type="button"
              onClick={() => { setRejecting(false); setReason(''); }}
              className="btn-secondary text-sm"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Detail panel */}
      {open && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2 pt-2
                        border-t border-slate-800 text-sm">
          <Detail label="Institution type" value={app.institution_type || '—'} />
          <Detail label="Country" value={app.country || '—'} />
          <Detail label="Email domain" value={app.email_domain || '—'} />
          <Detail
            label="Domain verified"
            value={app.email_domain_verified ? 'Yes' : 'No'}
          />
          <Detail label="Proof verified at" value={formatDate(app.proof_verified_at)} />
          <Detail label="Trial ends" value={formatDate(app.trial_ends_at)} />
          <Detail
            label="Referral code used"
            value={app.referral_code_used ? 'Yes' : '—'}
          />
          <Detail label="Application ID" value={app.id} mono />
          {app.rejection_reason && (
            <div className="sm:col-span-2">
              <Detail label="Rejection reason" value={app.rejection_reason} />
            </div>
          )}
          {app.notes && (
            <div className="sm:col-span-2">
              <Detail label="Applicant notes" value={app.notes} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function Detail({ label: name, value, mono }) {
  return (
    <div className="flex items-start justify-between gap-3 py-1 border-b border-slate-800/60">
      <span className="text-slate-500 text-xs">{name}</span>
      <span className={`text-slate-200 text-xs text-right break-words ${mono ? 'font-mono' : ''}`}>
        {value}
      </span>
    </div>
  );
}

/* ── Proof-code panel (Hashed Invite-Code Manager) ───────────────────── */

function ProofCodesPanel() {
  const [codes, setCodes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [revokingId, setRevokingId] = useState(null);
  const [form, setForm] = useState({
    label: '', institution_hint: '', expires_hours: 72, max_uses: 1,
  });
  const [fresh, setFresh] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    api.get('/register/proof-codes/')
      .then((r) => setCodes(r.data.data?.results || r.data.results || []))
      .catch(() => toast.error('Failed to load proof codes'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreating(true);
    try {
      const r = await api.post('/register/proof-codes/', form);
      const data = r.data.data || r.data;
      setFresh(data);
      setForm({ label: '', institution_hint: '', expires_hours: 72, max_uses: 1 });
      load();
      toast.success('Hashed invite code created — copy it now, raw code is never shown again.');
    } catch (err) {
      toast.error(errMessage(err, 'Could not create referral code'));
    } finally {
      setCreating(false);
    }
  };

  const handleRevokeCode = async (codeItem) => {
    setRevokingId(codeItem.id);
    try {
      await api.post(`/register/proof-codes/${codeItem.id}/revoke/`);
      toast.success('Hashed invite code revoked');
      load();
    } catch (err) {
      toast.error(errMessage(err, 'Could not revoke invite code'));
    } finally {
      setRevokingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white">Referral codes</h2>
        <p className="text-slate-400 text-sm mt-1">
          Single-use codes an applicant can present as proof of legitimacy when
          their email is not on an institutional domain. The raw code is shown
          once at creation.
        </p>
      </div>

      {/* Create */}
      <div className="card space-y-4">
        <h3 className="font-semibold text-white">Create a referral code</h3>
        <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2
                                                 lg:grid-cols-4 gap-3 items-end">
          <div>
            <label className="block text-xs text-slate-400 mb-1" htmlFor="pc-label">
              Label
            </label>
            <input
              id="pc-label"
              value={form.label}
              onChange={(e) => setForm((p) => ({ ...p, label: e.target.value }))}
              className="input text-sm"
              placeholder="e.g. Campus pilot"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1" htmlFor="pc-hint">
              Institution hint
            </label>
            <input
              id="pc-hint"
              value={form.institution_hint}
              onChange={(e) => setForm((p) => ({ ...p, institution_hint: e.target.value }))}
              className="input text-sm"
              placeholder="Optional"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1" htmlFor="pc-hours">
              Expires in (hours)
            </label>
            <input
              id="pc-hours"
              type="number"
              min="1"
              max="8760"
              value={form.expires_hours}
              onChange={(e) => setForm((p) => ({ ...p, expires_hours: Number(e.target.value) || 72 }))}
              className="input text-sm"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1" htmlFor="pc-uses">
              Max uses
            </label>
            <input
              id="pc-uses"
              type="number"
              min="1"
              max="50"
              value={form.max_uses}
              onChange={(e) => setForm((p) => ({ ...p, max_uses: Number(e.target.value) || 1 }))}
              className="input text-sm"
            />
          </div>
          <div className="sm:col-span-2 lg:col-span-4">
            <button type="submit" disabled={creating}
              className="btn-primary text-sm flex items-center gap-2">
              <KeyIcon className="w-4 h-4" />
              {creating ? 'Creating…' : 'Create referral code'}
            </button>
          </div>
        </form>

        {fresh && (
          <div className="rounded-lg border border-green-500/40 bg-green-500/5 p-4 space-y-2">
            <p className="text-sm text-green-400 font-medium">
              Referral code created — copy it now, it will not be shown again.
            </p>
            <div className="flex items-center gap-2 flex-wrap">
              <code className="px-3 py-2 rounded bg-slate-950 border border-slate-700
                               text-green-300 text-sm font-mono break-all">
                {fresh.code}
              </code>
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(fresh.code);
                  toast.success('Code copied');
                }}
                className="btn-secondary text-sm"
              >
                Copy
              </button>
            </div>
            <p className="text-xs text-slate-400">
              {fresh.label || 'Unlabelled'} · expires {formatDate(fresh.expires_at)} ·
              {' '}max {fresh.max_uses} use{fresh.max_uses === 1 ? '' : 's'}
            </p>
          </div>
        )}
      </div>

      {/* List */}
      {loading ? (
        <LoadingSpinner className="h-32" />
      ) : codes.length === 0 ? (
        <p className="text-slate-500 text-sm">No referral codes yet.</p>
      ) : (
        <div className="space-y-2">
          {codes.map((c) => (
            <div key={c.id} className="card flex flex-wrap items-center gap-4 py-4">
              <div className="flex-1 min-w-0">
                <p className="font-medium text-white text-sm">
                  {c.label || 'Unlabelled'}
                  {c.institution_hint && (
                    <span className="text-slate-400 font-normal">
                      {' '}· {c.institution_hint}
                    </span>
                  )}
                </p>
                <p className="text-xs text-slate-400 mt-0.5">
                  SHA-256 hashed · {c.uses}/{c.max_uses} uses · expires {formatDate(c.expires_at)} ·
                  {' '}created {formatDate(c.created_at)}
                </p>
              </div>
              <span className={c.is_valid ? 'badge-success' : 'badge-danger'}>
                {c.is_valid ? 'Valid' : c.revoked_at ? 'Revoked' : 'Expired'}
              </span>
              {c.is_valid && (
                <button
                  type="button"
                  disabled={revokingId === c.id}
                  onClick={() => handleRevokeCode(c)}
                  className="btn-secondary text-xs text-red-400 border border-red-500/30"
                >
                  {revokingId === c.id ? 'Revoking…' : 'Revoke code'}
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ── Invitations panel ───────────────────────────────────────────────── */

function InvitationsPanel() {
  const [invitations, setInvitations] = useState([]);
  const [institutions, setInstitutions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(null);
  const [form, setForm] = useState({
    email: '', role: 'lecturer', expires_hours: 72, institution_id: '',
  });
  const [acceptUrl, setAcceptUrl] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    api.get('/register/invitations/')
      .then((r) => setInvitations(r.data.data?.results || r.data.results || []))
      .catch(() => toast.error('Failed to load invitations'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
    api.get('/institutions/')
      .then((r) => {
        const rows = r.data.data?.results || r.data.results || r.data.data || [];
        setInstitutions(rows);
      })
      .catch(() => {});
  }, [load]);

  // Default the institution picker once the list arrives.
  useEffect(() => {
    if (institutions.length && !form.institution_id) {
      setForm((p) => ({ ...p, institution_id: institutions[0].id }));
    }
  }, [institutions, form.institution_id]);

  const handleCreate = async (e) => {
    e.preventDefault();
    if (!form.institution_id) {
      toast.error('Choose the institution this invitation belongs to.');
      return;
    }
    setCreating(true);
    try {
      const r = await api.post('/register/invitations/', form);
      const data = r.data.data || r.data;
      setAcceptUrl(data.accept_url || '');
      setForm((p) => ({ ...p, email: '', expires_hours: 72 }));
      load();
      toast.success('Invitation created');
    } catch (err) {
      toast.error(errMessage(err, 'Could not create invitation'));
    } finally {
      setCreating(false);
    }
  };

  const handleRevoke = async (inv) => {
    setBusy(inv.id);
    try {
      await api.post(`/register/invitations/${inv.id}/revoke/`);
      toast.success('Invitation revoked');
      load();
    } catch (err) {
      toast.error(errMessage(err, 'Could not revoke invitation'));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white">Staff invitations</h2>
        <p className="text-slate-400 text-sm mt-1">
          Invitation-only staff onboarding. The invited person receives a link to
          set a password and join the institution with the role you choose.
        </p>
      </div>

      <div className="card space-y-4">
        <h3 className="font-semibold text-white flex items-center gap-2">
          <EnvelopeIcon className="w-5 h-5" /> Invite a staff member
        </h3>
        <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <div className="sm:col-span-2">
            <label className="block text-xs text-slate-400 mb-1" htmlFor="inv-inst">
              Institution
            </label>
            <select
              id="inv-inst"
              value={form.institution_id}
              onChange={(e) => setForm((p) => ({ ...p, institution_id: e.target.value }))}
              className="input text-sm"
              required
            >
              <option value="" disabled>Select an institution…</option>
              {institutions.map((inst) => (
                <option key={inst.id} value={inst.id}>
                  {inst.name} ({inst.code})
                </option>
              ))}
            </select>
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs text-slate-400 mb-1" htmlFor="inv-email">
              Email
            </label>
            <input
              id="inv-email"
              type="email"
              required
              value={form.email}
              onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))}
              className="input text-sm"
              placeholder="person@institution.edu"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1" htmlFor="inv-role">
              Role
            </label>
            <select
              id="inv-role"
              value={form.role}
              onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))}
              className="input text-sm"
            >
              <option value="school_admin">School admin</option>
              <option value="department_admin">Department admin</option>
              <option value="lecturer">Lecturer</option>
              <option value="attendance_officer">Attendance officer</option>
              <option value="technical_operator">Technical operator</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1" htmlFor="inv-hours">
              Expires in (hours)
            </label>
            <input
              id="inv-hours"
              type="number"
              min="1"
              max="720"
              value={form.expires_hours}
              onChange={(e) => setForm((p) => ({ ...p, expires_hours: Number(e.target.value) || 72 }))}
              className="input text-sm"
            />
          </div>
          <div className="sm:col-span-4">
            <button type="submit" disabled={creating}
              className="btn-primary text-sm flex items-center gap-2">
              <EnvelopeIcon className="w-4 h-4" />
              {creating ? 'Sending…' : 'Create invitation'}
            </button>
          </div>
        </form>

        {acceptUrl && (
          <div className="rounded-lg border border-green-500/40 bg-green-500/5 p-4 space-y-2">
            <p className="text-sm text-green-400 font-medium">
              Invitation created — share this link if the email does not arrive.
            </p>
            <div className="flex items-center gap-2 flex-wrap">
              <code className="px-3 py-2 rounded bg-slate-950 border border-slate-700
                               text-green-300 text-xs font-mono break-all">
                {acceptUrl}
              </code>
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(acceptUrl);
                  toast.success('Link copied');
                }}
                className="btn-secondary text-sm"
              >
                Copy
              </button>
            </div>
          </div>
        )}
      </div>

      {loading ? (
        <LoadingSpinner className="h-32" />
      ) : invitations.length === 0 ? (
        <p className="text-slate-500 text-sm">No invitations yet.</p>
      ) : (
        <div className="space-y-2">
          {invitations.map((inv) => (
            <div key={inv.id} className="card flex flex-wrap items-center gap-4 py-4">
              <div className="flex-1 min-w-0">
                <p className="font-medium text-white text-sm">
                  {inv.email}
                  <span className="text-slate-400 font-normal">
                    {' '}· {label(inv.role)}
                    {inv.institution_name ? ` · ${inv.institution_name}` : ''}
                  </span>
                </p>
                <p className="text-xs text-slate-400 mt-0.5">
                  Expires {formatDate(inv.expires_at)}
                  {inv.accepted_at && <> · accepted {formatDate(inv.accepted_at)}</>}
                </p>
              </div>
              <span className={statusClass(inv.status)}>{label(inv.status)}</span>
              {inv.status === 'pending' && (
                <button
                  type="button"
                  disabled={busy === inv.id}
                  onClick={() => handleRevoke(inv)}
                  className="btn-secondary text-sm text-red-400 border border-red-500/30"
                >
                  {busy === inv.id ? 'Revoking…' : 'Revoke'}
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ── Main page ───────────────────────────────────────────────────────── */

export default function PlatformApplications({ initialTab = '' }) {
  const [searchParams] = useSearchParams();
  const queryTab = searchParams.get('tab') || initialTab;
  const validInitial = ['applications', 'codes', 'invitations'].includes(queryTab) ? queryTab : 'applications';
  const [tab, setTab] = useState(validInitial);

  useEffect(() => {
    if (['applications', 'codes', 'invitations'].includes(queryTab)) {
      setTab(queryTab);
    }
  }, [queryTab]);
  const [applications, setApplications] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(null);
  const [filter, setFilter] = useState('all');

  const load = useCallback(() => {
    setLoading(true);
    api.get('/register/applications/')
      .then((r) => setApplications(r.data.data?.results || r.data.results || []))
      .catch((err) => toast.error(errMessage(err, 'Failed to load applications')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  const patchRow = (updated) => {
    if (!updated) return;
    setApplications((prev) => prev.map((a) => (
      a.id === updated.id ? { ...a, ...updated } : a
    )));
  };

  const handleApprove = async (app) => {
    setBusy(app.id);
    try {
      const r = await api.post(`/register/applications/${app.id}/approve/`);
      const data = r.data.data || r.data;
      patchRow(data.application);
      toast.success(`${app.institution_name} approved — activate the trial next.`);
    } catch (err) {
      toast.error(errMessage(err, 'Approval failed'));
    } finally {
      setBusy(null);
    }
  };

  const handleReject = async (app, reason) => {
    setBusy(app.id);
    try {
      const r = await api.post(`/register/applications/${app.id}/reject/`, { reason });
      const data = r.data.data || r.data;
      patchRow(data.application);
      toast.success(`${app.institution_name} rejected.`);
    } catch (err) {
      toast.error(errMessage(err, 'Rejection failed'));
    } finally {
      setBusy(null);
    }
  };

  const handleActivate = async (app, days) => {
    setBusy(app.id);
    try {
      const r = await api.post(
        `/register/applications/${app.id}/activate-trial/`, { days });
      const data = r.data.data || r.data;
      patchRow(data.application);
      toast.success(`Trial activated for ${days} days.`);
    } catch (err) {
      toast.error(errMessage(err, 'Trial activation failed'));
    } finally {
      setBusy(null);
    }
  };

  const counts = applications.reduce((acc, a) => {
    acc[a.status] = (acc[a.status] || 0) + 1;
    return acc;
  }, {});
  const pendingCount = (counts.submitted || 0) + (counts.pending_approval || 0) +
    (counts.proof_verified || 0);

  const visible = filter === 'all'
    ? applications
    : applications.filter((a) => a.status === filter);

  const TABS = [
    { key: 'applications', label: 'Applications', count: pendingCount },
    { key: 'codes', label: 'Referral codes' },
    { key: 'invitations', label: 'Invitations' },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <ClipboardDocumentCheckIcon className="w-7 h-7 text-primary-400" />
            Registration Review
          </h1>
          <p className="text-slate-400 text-sm mt-1">
            Approve institutions that applied to join FaceTrack, activate their
            trial, and issue referral codes or staff invitations.
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          className="btn-secondary text-sm flex items-center gap-2"
        >
          <ArrowPathIcon className="w-4 h-4" /> Refresh
        </button>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-1" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={`px-4 py-2 text-sm font-medium rounded-t-lg transition-colors
              ${tab === t.key
                ? 'bg-slate-800 text-white'
                : 'text-slate-400 hover:text-white'}`}
          >
            {t.label}
            {t.count > 0 && (
              <span className="ml-2 inline-flex items-center justify-center px-1.5
                               rounded-full text-xs bg-primary-600 text-white">
                {t.count}
              </span>
            )}
          </button>
        ))}
      </div>

      {tab === 'codes' && <ProofCodesPanel />}
      {tab === 'invitations' && <InvitationsPanel />}

      {tab === 'applications' && (
        <>
          {/* Filter chips */}
          <div className="flex flex-wrap gap-2">
            {FILTERS.map((f) => (
              <button
                key={f.key}
                type="button"
                onClick={() => setFilter(f.key)}
                className={`px-3 py-1.5 rounded-full text-xs font-medium border transition-colors
                  ${filter === f.key
                    ? 'bg-primary-600 border-primary-500 text-white'
                    : 'bg-slate-900 border-slate-700 text-slate-400 hover:text-white'}`}
              >
                {f.label}
                {f.key !== 'all' && counts[f.key] ? ` (${counts[f.key]})` : ''}
              </button>
            ))}
          </div>

          {loading ? (
            <LoadingSpinner className="h-48" />
          ) : visible.length === 0 ? (
            <div className="card text-center py-12">
              <ClockIcon className="w-8 h-8 text-slate-600 mx-auto mb-3" />
              <p className="text-slate-400 text-sm">
                {applications.length === 0
                  ? 'No institution applications yet.'
                  : 'No applications match this filter.'}
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {visible.map((app) => (
                <ApplicationCard
                  key={app.id}
                  app={app}
                  busy={busy}
                  onApprove={handleApprove}
                  onReject={handleReject}
                  onActivate={handleActivate}
                />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
