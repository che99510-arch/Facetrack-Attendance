import React, { useCallback, useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import { CheckCircleIcon, ChevronRightIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import { WorkspaceHeader, WorkspaceTabs, WorkspaceEmpty } from '../../components/common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';
import SetupAndOrgPanel from '../../components/academics/SetupAndOrgPanel';
import ConnectorsSyncPanel from '../../components/academics/ConnectorsSyncPanel';
import RosterBulkPanel from '../../components/academics/RosterBulkPanel';
import TimetablesRoomsPanel from '../../components/academics/TimetablesRoomsPanel';
import PoliciesPreviewPanel from '../../components/academics/PoliciesPreviewPanel';

/**
 * /academics (and backward-compatible /app/academic) — Academic & Canonical Sync Hub.
 *
 * Consolidates:
 *  - Setup Wizard (5 DB-verified steps) + Read-Only OrgNode Tree (Faculty -> Dept -> Level)
 *  - SMS Connectors + Canonical 5-DTO JSON Mapping Config + Dry-Run Diff & Hold Guards
 *  - Roster (Students & Courses) + Bulk CSV/Photo ZIP Drawer
 *  - Timetables & Rooms (Flat SectionSlots for cross-listed/shared classes + Classrooms CRUD)
 *  - Attendance Policies + Live Sample-Session Policy Preview
 *  - Staff & Invitations (permission-gated)
 *
 * Zero extra top-level routes outside the consolidated workspace.
 */

const TABS = [
  { key: 'setup', label: 'Setup & Org Tree' },
  { key: 'connectors', label: 'SMS & Sync' },
  { key: 'roster', label: 'Roster & Bulk ZIP' },
  { key: 'timetables', label: 'Timetables & Rooms' },
  { key: 'policies', label: 'Policies' },
  { key: 'staff', label: 'Staff & Invitations', perm: 'can_manage_staff' },
];

const TAB_ALIASES = {
  wizard: 'setup',
  integrations: 'connectors',
  sync: 'connectors',
  students: 'roster',
  courses: 'roster',
  bulk: 'roster',
};

const INVITE_ROLES = [
  { value: 'school_admin', label: 'School admin' },
  { value: 'department_admin', label: 'Department admin' },
  { value: 'lecturer', label: 'Lecturer' },
  { value: 'attendance_officer', label: 'Attendance officer' },
  { value: 'technical_operator', label: 'Technical operator' },
];

export default function AcademicWorkspace() {
  const { user } = useSelector((s) => s.auth);
  const { tab: tabParam } = useParams();
  const { pathname } = useLocation();
  const navigate = useNavigate();

  const basePath = pathname.startsWith('/app/academic') ? '/app/academic' : '/academics';
  const normalizedParam = TAB_ALIASES[tabParam] || tabParam;
  const valid = TABS.some((t) => t.key === normalizedParam);
  const canManageStaff = hasPermission(user, 'can_manage_staff');
  const canManageIntegrations = hasPermission(user, 'can_manage_integrations');
  const visibleTabs = TABS.filter((t) => {
    if (t.key === 'staff') return canManageStaff;
    if (t.key === 'connectors') return canManageIntegrations || canManageStaff;
    return true;
  });

  const defaultTab = visibleTabs.some((t) => t.key === 'roster') ? 'roster' : (visibleTabs[0]?.key || 'roster');
  const tab = valid && visibleTabs.some((t) => t.key === normalizedParam) ? normalizedParam : defaultTab;

  const [setupSummary, setSetupSummary] = useState(null);
  const [refreshSignal, setRefreshSignal] = useState(0);
  const [orgFilter, setOrgFilter] = useState({});

  const refreshSetupSummary = useCallback(() => {
    api.get('/academics/setup-status/')
      .then((r) => setSetupSummary(r.data?.data || r.data))
      .catch(() => {});
  }, []);

  useEffect(() => {
    refreshSetupSummary();
  }, [refreshSetupSummary, refreshSignal]);

  const triggerDataRefresh = useCallback(() => {
    setRefreshSignal((n) => n + 1);
  }, []);

  const changeTab = (key) => {
    navigate(`${basePath}/${key}`, { replace: true });
  };

  const handleOrgFilterSelect = (filterObj) => {
    setOrgFilter(filterObj);
    changeTab('roster');
  };

  const initialRosterSubView = tabParam === 'courses' ? 'courses' : 'students';
  const verifiedCount = setupSummary?.verified_count ?? 0;
  const totalSteps = setupSummary?.total_steps ?? 5;

  return (
    <div className="space-y-6" data-testid="academics-workspace">
      <WorkspaceHeader
        title="Academic & Canonical Sync Hub"
        description="5 DB-verified setup steps, SMS connectors, canonical 5-DTO sync with dry-run guards, roster & Bulk ZIP, flat section slots & rooms, and live policy preview."
      />

      {/* Compact 5 DB-verified Setup Readiness Strip */}
      {setupSummary && !setupSummary.verified_complete && (
        <div
          className="rounded-xl border border-primary-500/30 bg-primary-500/5 px-4 py-3 flex flex-wrap items-center justify-between gap-3"
          data-testid="setup-readiness-strip"
        >
          <div className="flex items-center gap-3">
            <span className="badge-info">{verifiedCount} / {totalSteps} DB-verified steps</span>
            <span className="text-sm text-slate-200">
              Complete your institution's academic setup directly from live database records.
            </span>
          </div>
          <button
            type="button"
            onClick={() => changeTab('setup')}
            className="btn-secondary text-xs flex items-center gap-1"
          >
            Open Setup Wizard <ChevronRightIcon className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {setupSummary?.verified_complete && (
        <div
          className="rounded-xl border border-green-500/30 bg-green-500/5 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-green-300"
          data-testid="setup-ready-banner"
        >
          <span className="inline-flex items-center gap-1.5">
            <CheckCircleIcon className="w-4 h-4" /> All 5 academic setup steps verified in the database.
          </span>
          <button type="button" onClick={() => changeTab('setup')} className="text-green-200 underline hover:text-white">
            Inspect setup &amp; OrgNode tree
          </button>
        </div>
      )}

      <WorkspaceTabs tabs={visibleTabs} active={tab} onChange={changeTab} />

      {tab === 'setup' && (
        <SetupAndOrgPanel
          onNavigateTab={changeTab}
          onOrgFilterSelect={handleOrgFilterSelect}
          refreshSignal={refreshSignal}
        />
      )}
      {tab === 'connectors' && (
        <ConnectorsSyncPanel onDataChanged={triggerDataRefresh} />
      )}
      {tab === 'roster' && (
        <RosterBulkPanel
          orgFilter={orgFilter}
          onDataChanged={triggerDataRefresh}
          initialSubView={initialRosterSubView}
        />
      )}
      {tab === 'timetables' && (
        <TimetablesRoomsPanel onDataChanged={triggerDataRefresh} />
      )}
      {tab === 'policies' && (
        <PoliciesPreviewPanel onDataChanged={triggerDataRefresh} />
      )}
      {tab === 'staff' && canManageStaff && <StaffTab />}
    </div>
  );
}

/* ── Staff & invitations (Track B) ──────────────────────────────── */

function StaffTab() {
  const { user } = useSelector((s) => s.auth);
  const [invitations, setInvitations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(null);
  const [form, setForm] = useState({ email: '', role: 'lecturer', expires_hours: 72 });
  const [acceptUrl, setAcceptUrl] = useState('');

  const load = () => {
    setLoading(true);
    api.get('/register/invitations/')
      .then((r) => setInvitations(r.data.data?.results || r.data.results || []))
      .catch(() => toast.error('Failed to load invitations'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreating(true);
    try {
      const r = await api.post('/register/invitations/', form);
      const data = r.data.data || r.data;
      setAcceptUrl(data.accept_url || '');
      setForm({ email: '', role: 'lecturer', expires_hours: 72 });
      load();
      toast.success('Invitation created');
    } catch (err) {
      toast.error(err.response?.data?.error?.message || err.response?.data?.detail || 'Could not create invitation');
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
      toast.error(err.response?.data?.error?.message || 'Could not revoke invitation');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="card space-y-4">
        <div>
          <h3 className="font-semibold text-white">Invite a staff member</h3>
          <p className="text-slate-400 text-sm mt-1">
            Send an invitation link. The person sets a password and joins this institution with the role you choose.
          </p>
        </div>
        <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <div className="sm:col-span-2">
            <label className="block text-xs text-slate-400 mb-1" htmlFor="inv-email">Email</label>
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
            <label className="block text-xs text-slate-400 mb-1" htmlFor="inv-role">Role</label>
            <select
              id="inv-role"
              value={form.role}
              onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))}
              className="input text-sm"
            >
              {INVITE_ROLES
                .filter((r) => user?.role === 'super_admin' || r.value !== 'school_admin')
                .map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1" htmlFor="inv-hours">Expires in (hours)</label>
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
            <button type="submit" disabled={creating} className="btn-primary text-sm">
              {creating ? 'Sending...' : 'Create invitation'}
            </button>
          </div>
        </form>

        {acceptUrl && (
          <div className="rounded-lg border border-green-500/40 bg-green-500/5 p-4 space-y-2">
            <p className="text-sm text-green-400 font-medium">
              Invitation created — share this link if the email does not arrive.
            </p>
            <div className="flex items-center gap-2 flex-wrap">
              <code className="px-3 py-2 rounded bg-slate-950 border border-slate-700 text-green-300 text-xs font-mono break-all">
                {acceptUrl}
              </code>
              <button
                type="button"
                onClick={() => { navigator.clipboard?.writeText(acceptUrl); toast.success('Link copied'); }}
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
        <WorkspaceEmpty
          title="No invitations yet"
          description="Invite a lecturer, attendance officer, or technical operator above."
        />
      ) : (
        <div className="space-y-2">
          {invitations.map((inv) => (
            <div key={inv.id} className="card flex flex-wrap items-center gap-4 py-4">
              <div className="flex-1 min-w-0">
                <p className="font-medium text-white text-sm">
                  {inv.email}
                  <span className="text-slate-400 font-normal"> · {String(inv.role || '').replace(/_/g, ' ')}</span>
                </p>
                <p className="text-xs text-slate-400 mt-0.5">
                  Expires {inv.expires_at ? new Date(inv.expires_at).toLocaleString() : '—'}
                  {inv.accepted_at && <> · accepted {new Date(inv.accepted_at).toLocaleString()}</>}
                </p>
              </div>
              <span className={inv.status === 'accepted' ? 'badge-success' : inv.status === 'pending' ? 'badge-warning' : 'badge-danger'}>
                {String(inv.status || '').replace(/_/g, ' ')}
              </span>
              {inv.status === 'pending' && (
                <button
                  type="button"
                  disabled={busy === inv.id}
                  onClick={() => handleRevoke(inv)}
                  className="btn-secondary text-sm text-red-400 border border-red-500/30"
                >
                  {busy === inv.id ? 'Revoking...' : 'Revoke'}
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
