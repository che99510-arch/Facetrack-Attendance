import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import {
  BuildingOfficeIcon, ClipboardDocumentCheckIcon, ArrowRightIcon,
  ShieldCheckIcon, KeyIcon, ServerIcon, NoSymbolIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import { WorkspaceHeader, WorkspaceTabs } from '../../components/common/WorkspaceHeader';
import PlatformApplications from './PlatformApplications';
import PlatformHealthAndWebhooksPanel from '../../components/platform/PlatformHealthAndWebhooksPanel';
import PlatformInstitutionsPanel from '../../components/platform/PlatformInstitutionsPanel';

const PENDING_STATUSES = ['submitted', 'pending_approval', 'proof_verified'];
const VALID_TABS = ['overview', 'approvals', 'invite-codes', 'health-webhooks'];

export default function PlatformDashboard() {
  const { tab: tabParam } = useParams();
  const navigate = useNavigate();
  const activeTab = VALID_TABS.includes(tabParam) ? tabParam : 'overview';

  const [institutions, setInstitutions] = useState([]);
  const [pendingApps, setPendingApps] = useState(0);
  const [loading, setLoading] = useState(true);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    try {
      const [instRes, appRes] = await Promise.allSettled([
        api.get('/institutions/'),
        api.get('/register/applications/'),
      ]);
      const insts = instRes.status === 'fulfilled'
        ? (instRes.value.data?.data?.results || instRes.value.data?.results || [])
        : [];
      const appData = appRes.status === 'fulfilled'
        ? (appRes.value.data?.data || appRes.value.data || {})
        : {};
      const rows = appData.results || [];
      const pending = appData.summary?.pending
        ?? rows.filter(a => PENDING_STATUSES.includes(a.status)).length;
      setInstitutions(insts);
      setPendingApps(pending);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab === 'overview') {
      loadOverview();
    }
  }, [activeTab, loadOverview]);

  const changeTab = (key) => {
    if (key === 'overview') {
      navigate('/platform', { replace: true });
    } else {
      navigate(`/platform/${key}`, { replace: true });
    }
  };

  const tabs = [
    { key: 'overview', label: 'Overview & Institutions' },
    { key: 'approvals', label: pendingApps > 0 ? `Approval Queue (${pendingApps})` : 'Approval Queue' },
    { key: 'invite-codes', label: 'Hashed Invite Codes' },
    { key: 'health-webhooks', label: 'Health & Dead-Letter Webhooks' },
  ];

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        title="Platform Super Admin Console"
        description="Institution approval queue, hashed invite-code manager, and global health & dead-letter webhook monitor (no silent impersonation)."
      />
      <WorkspaceTabs tabs={tabs} active={activeTab} onChange={changeTab} />

      {activeTab === 'approvals' && <PlatformApplications initialTab="applications" />}
      {activeTab === 'invite-codes' && <PlatformApplications initialTab="codes" />}
      {activeTab === 'health-webhooks' && <PlatformHealthAndWebhooksPanel />}

      {activeTab === 'overview' && (
        loading ? <LoadingSpinner className="h-64" /> : (
          <div className="space-y-6">
            {/* Security Policy Banner */}
            <div className="rounded-xl border border-primary-500/30 bg-primary-950/30 p-4 flex items-start gap-3">
              <NoSymbolIcon className="w-5 h-5 text-primary-400 mt-0.5 shrink-0" />
              <div className="text-sm">
                <p className="font-semibold text-white flex items-center gap-2">
                  Explicit Platform Governance — No Silent Impersonation
                  <span className="text-xs px-2 py-0.5 rounded bg-green-500/20 text-green-300">Policy Enforced</span>
                </p>
                <p className="text-xs text-slate-300 mt-1">
                  Super Admin actions are logged to the platform audit trail without assuming tenant user identities.
                </p>
              </div>
            </div>

            {/* Quick Console Shortcuts */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <button
                type="button"
                onClick={() => changeTab('approvals')}
                className="card text-left hover:border-primary-500 transition-colors flex items-start gap-3"
              >
                <div className="w-10 h-10 rounded-lg bg-primary-900/50 flex items-center justify-center shrink-0">
                  <ClipboardDocumentCheckIcon className="w-5 h-5 text-primary-400" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-white">Institution Approval Queue</p>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {pendingApps > 0
                      ? `${pendingApps} application${pendingApps === 1 ? '' : 's'} awaiting review`
                      : 'Review, approve, reject, and activate trials'}
                  </p>
                </div>
                <ArrowRightIcon className="w-4 h-4 text-primary-400 shrink-0 mt-1" />
              </button>

              <button
                type="button"
                onClick={() => changeTab('invite-codes')}
                className="card text-left hover:border-primary-500 transition-colors flex items-start gap-3"
              >
                <div className="w-10 h-10 rounded-lg bg-primary-900/50 flex items-center justify-center shrink-0">
                  <KeyIcon className="w-5 h-5 text-primary-400" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-white">Hashed Invite-Code Manager</p>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Issue single-use hashed referral codes &amp; revoke active codes
                  </p>
                </div>
                <ArrowRightIcon className="w-4 h-4 text-primary-400 shrink-0 mt-1" />
              </button>

              <button
                type="button"
                onClick={() => changeTab('health-webhooks')}
                className="card text-left hover:border-primary-500 transition-colors flex items-start gap-3"
              >
                <div className="w-10 h-10 rounded-lg bg-primary-900/50 flex items-center justify-center shrink-0">
                  <ServerIcon className="w-5 h-5 text-primary-400" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-white">Health &amp; Dead-Letter Webhooks</p>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Monitor DB/cache/queues and retry or resolve dead-letter deliveries
                  </p>
                </div>
                <ArrowRightIcon className="w-4 h-4 text-primary-400 shrink-0 mt-1" />
              </button>
            </div>

            {/* Institution Directory Cards */}
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-semibold text-white">Institutions ({institutions.length})</h2>
                <div className="flex items-center gap-2">
                  <Link to="/platform/institutions" className="btn-secondary text-xs">
                    Manage Institutions
                  </Link>
                  <Link to="/platform/audit-logs" className="btn-secondary text-xs flex items-center gap-1">
                    <ShieldCheckIcon className="w-3.5 h-3.5" /> Audit Trail
                  </Link>
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {institutions.map(inst => (
                  <div key={inst.id} className="card flex items-start gap-4">
                    <div className="w-10 h-10 bg-primary-900/50 rounded-lg flex items-center justify-center flex-shrink-0">
                      <BuildingOfficeIcon className="w-5 h-5 text-primary-400" />
                    </div>
                    <div className="min-w-0">
                      <p className="font-semibold text-white truncate">{inst.name}</p>
                      <p className="text-xs text-slate-400 mt-0.5">{inst.code}</p>
                      <span className={`inline-block mt-2 badge-${
                        ['active', 'trial_active', 'trial'].includes(inst.status) ? 'success' : 'warning'}`}>
                        {inst.status}
                      </span>
                    </div>
                  </div>
                ))}
                {institutions.length === 0 && (
                  <p className="text-slate-500 col-span-3 text-center py-10">
                    No institutions found. Create one below or run the bootstrap command.
                  </p>
                )}
              </div>
            </div>

            {/* Full Institution Creation & Lifecycle Controls */}
            <PlatformInstitutionsPanel />
          </div>
        )
      )}
    </div>
  );
}
