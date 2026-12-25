import React from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useSelector } from 'react-redux';
import { WorkspaceHeader, WorkspaceTabs } from '../../components/common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';
import ConsentAndErasurePanel from '../../components/compliance/ConsentAndErasurePanel';
import ComplianceReportsPanel from '../../components/compliance/ComplianceReportsPanel';
import AuditAndReceiptsPanel from '../../components/compliance/AuditAndReceiptsPanel';
import SystemHealthPanel from '../../components/compliance/SystemHealthPanel';

/**
 * /compliance and /app/compliance — Phase 6 Compliance Workspace.
 *
 * Tabs:
 *   consent        — Consent & Evidence (embeddings/consent/<id>/), two-step biometric erasure
 *                    with deletion receipts preserving anonymized historical totals, DPA & retention
 *   reports        — Recharts analytics & student/department/course eligibility drill-down drawers
 *                    (strictly gated on can_view_reports — technical_operator excluded)
 *   audit-receipts — System Audit Logs + HMAC/Ed25519 Session Receipts (canonical JSON hash +
 *                    supersedes_receipt_id lineage + authenticated blob exports)
 *   system-health  — Service health (SQLite/PostgreSQL parity), queues, recognition & dead-letter monitor
 */
const TAB_ALIASES = {
  'data-protection': 'consent',
  'audit-logs': 'audit-receipts',
};

export default function ComplianceWorkspace() {
  const { user } = useSelector(s => s.auth);
  const { tab: tabParam } = useParams();
  const navigate = useNavigate();
  const location = useLocation();

  const canCompliance = hasPermission(user, 'can_manage_compliance');
  const canReports = hasPermission(user, 'can_view_reports');

  const basePath = location.pathname.startsWith('/compliance') ? '/compliance' : '/app/compliance';

  const tabs = [
    ...(canCompliance ? [
      { key: 'consent', label: 'Consent & Erasure' },
      { key: 'audit-receipts', label: 'Audit Logs & Receipts' },
    ] : []),
    ...(canReports ? [
      { key: 'reports', label: 'Reports & Eligibility' },
    ] : []),
    { key: 'system-health', label: 'System Health' },
  ];

  const requested = TAB_ALIASES[tabParam] || tabParam;
  const defaultTab = canCompliance ? 'consent' : (canReports ? 'reports' : 'system-health');
  const valid = tabs.some(t => t.key === requested);
  const activeTab = valid ? requested : defaultTab;

  const changeTab = (key) => {
    if (key === defaultTab && key === 'system-health') {
      navigate(basePath, { replace: true });
    } else if (key === defaultTab && key === 'consent') {
      navigate(basePath, { replace: true });
    } else {
      navigate(`${basePath}/${key}`, { replace: true });
    }
  };

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        title="Compliance"
        description="Consent evidence, two-step biometric erasure, eligibility reports, audit trail, and HMAC/Ed25519 receipts."
      />
      <WorkspaceTabs tabs={tabs} active={activeTab} onChange={changeTab} />
      {activeTab === 'consent' && <ConsentAndErasurePanel />}
      {activeTab === 'reports' && <ComplianceReportsPanel />}
      {activeTab === 'audit-receipts' && <AuditAndReceiptsPanel />}
      {activeTab === 'system-health' && <SystemHealthPanel />}
    </div>
  );
}
