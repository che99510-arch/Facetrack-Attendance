import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  EnvelopeIcon, XMarkIcon, ClipboardDocumentIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceSection, WorkspaceError } from '../common/WorkspaceHeader';

/**
 * Staff invitation management (Track B).
 * Lists pending/accepted/revoked invitations, creates new ones, revokes,
 * and copies the single-use invite link shown once at creation.
 */

const INVITABLE_ROLES = [
  { value: 'department_admin', label: 'Department Admin' },
  { value: 'lecturer', label: 'Lecturer' },
  { value: 'attendance_officer', label: 'Attendance Officer' },
  { value: 'technical_operator', label: 'Technical Operator' },
  { value: 'school_admin', label: 'School Admin (platform only)' },
];

const statusBadge = (status) => {
  switch (status) {
    case 'accepted': return 'badge-success';
    case 'revoked': return 'badge-danger';
    case 'expired': return 'badge-warning';
    default: return 'badge-info';
  }
};

export default function InvitationPanel() {
  const [invitations, setInvitations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('lecturer');
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState({});
  const [inviteLink, setInviteLink] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await api.get('/register/invitations/');
      const payload = r.data?.data ?? r.data;
      setInvitations(payload?.results || []);
    } catch (err) {
      setError(extractApiErrorSync(err, 'Failed to load invitations'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleCreate = async (e) => {
    e.preventDefault();
    if (!email.trim() || creating) return;
    setCreating(true);
    setInviteLink(null);
    try {
      const r = await api.post('/register/invitations/', {
        email: email.trim(), role,
      });
      const payload = r.data?.data ?? r.data;
      setInviteLink(payload?.invite_url || payload?.accept_url || null);
      setEmail('');
      toast.success(`Invitation sent to ${payload?.email || email.trim()}`);
      load();
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not create invitation'));
    } finally {
      setCreating(false);
    }
  };

  const handleRevoke = async (id) => {
    if (revoking[id]) return;
    setRevoking(prev => ({ ...prev, [id]: true }));
    try {
      await api.post(`/register/invitations/${id}/revoke/`);
      toast.success('Invitation revoked');
      load();
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not revoke invitation'));
    } finally {
      setRevoking(prev => ({ ...prev, [id]: false }));
    }
  };

  const copyLink = async () => {
    if (!inviteLink) return;
    try {
      await navigator.clipboard.writeText(inviteLink);
      toast.success('Invite link copied');
    } catch {
      toast.error('Copy failed — select the link manually');
    }
  };

  return (
    <WorkspaceSection>
      <div className="flex items-center gap-4 mb-4">
        <EnvelopeIcon className="w-5 h-5 text-primary-400" />
        <h3 className="font-semibold text-white flex-1">Staff Invitations</h3>
      </div>

      <WorkspaceError message={error} />

      <form onSubmit={handleCreate} className="flex flex-wrap items-end gap-3 mb-4">
        <div>
          <label className="block text-xs text-slate-400 mb-1" htmlFor="invite-email">
            Staff email
          </label>
          <input
            id="invite-email"
            type="email"
            required
            value={email}
            onChange={e => setEmail(e.target.value)}
            placeholder="lecturer@school.edu"
            className="input w-64"
            data-testid="invite-email"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-400 mb-1" htmlFor="invite-role">
            Role
          </label>
          <select
            id="invite-role"
            value={role}
            onChange={e => setRole(e.target.value)}
            className="input"
            data-testid="invite-role"
          >
            {INVITABLE_ROLES.map(r => (
              <option key={r.value} value={r.value}>{r.label}</option>
            ))}
          </select>
        </div>
        <button
          type="submit"
          disabled={creating || !email.trim()}
          className="btn-primary text-sm disabled:opacity-50"
          data-testid="invite-create-btn"
        >
          {creating ? 'Sending…' : 'Send Invitation'}
        </button>
      </form>

      {inviteLink && (
        <div className="mb-4 rounded-lg border border-primary-800 bg-primary-900/20 px-4 py-3 text-sm">
          <p className="text-slate-300 mb-1">
            Share this single-use link (expires in 72h). It is shown only once:
          </p>
          <div className="flex items-center gap-2">
            <code className="flex-1 truncate text-primary-300 text-xs" data-testid="invite-link">
              {inviteLink}
            </code>
            <button
              type="button"
              onClick={copyLink}
              className="btn-secondary text-xs flex items-center gap-1"
            >
              <ClipboardDocumentIcon className="w-3 h-3" /> Copy
            </button>
          </div>
        </div>
      )}

      {loading ? <LoadingSpinner className="h-24" /> : invitations.length === 0 ? (
        <p className="text-sm text-slate-500">No invitations yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-slate-400 text-left border-b border-slate-800">
                <th className="pb-2 pr-4">Email</th>
                <th className="pb-2 pr-4">Role</th>
                <th className="pb-2 pr-4">Status</th>
                <th className="pb-2 pr-4">Expires</th>
                <th className="pb-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {invitations.map(inv => (
                <tr key={inv.id} className="border-b border-slate-800/50">
                  <td className="py-2 pr-4 text-white">{inv.email}</td>
                  <td className="py-2 pr-4 text-slate-400">
                    {inv.role?.replace(/_/g, ' ')}
                  </td>
                  <td className="py-2 pr-4">
                    <span className={statusBadge(inv.status)}>{inv.status}</span>
                  </td>
                  <td className="py-2 pr-4 text-slate-400 text-xs">
                    {inv.expires_at ? new Date(inv.expires_at).toLocaleString() : '—'}
                  </td>
                  <td className="py-2 text-right">
                    {inv.status === 'pending' && (
                      <button
                        type="button"
                        onClick={() => handleRevoke(inv.id)}
                        disabled={revoking[inv.id]}
                        className="btn-secondary text-xs inline-flex items-center gap-1 disabled:opacity-50"
                      >
                        <XMarkIcon className="w-3 h-3" />
                        {revoking[inv.id] ? 'Revoking…' : 'Revoke'}
                      </button>
                    )}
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
