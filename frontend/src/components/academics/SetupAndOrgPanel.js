import React, { useCallback, useEffect, useState } from 'react';
import {
  CheckCircleIcon, ExclamationCircleIcon, ArrowPathIcon,
  LockClosedIcon, ChevronRightIcon, BuildingOffice2Icon,
} from '@heroicons/react/24/outline';
import toast from 'react-hot-toast';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceError } from '../common/WorkspaceHeader';

/**
 * Phase 3 — Setup Wizard (5 DB-verified steps) + Read-Only OrgNode Hierarchy Tree
 * (Faculty -> Department -> AcademicLevel).
 */
export default function SetupAndOrgPanel({ onNavigateTab, onOrgFilterSelect, refreshSignal = 0 }) {
  const [setup, setSetup] = useState(null);
  const [orgData, setOrgData] = useState({ results: [], tree: [], count: 0 });
  const [loading, setLoading] = useState(true);
  const [verifying, setVerifying] = useState(false);
  const [nodeTypeFilter, setNodeTypeFilter] = useState('');
  const [search, setSearch] = useState('');
  const [error, setError] = useState(null);
  // Manual org setup (no SMS connector required).
  const [faculties, setFaculties] = useState([]);
  const [facultyForm, setFacultyForm] = useState({ name: '', code: '' });
  const [deptForm, setDeptForm] = useState({ name: '', code: '', faculty: '' });
  const [levelForm, setLevelForm] = useState({ name: '', order: '1' });
  const [savingOrg, setSavingOrg] = useState(null);

  const loadAll = useCallback(() => {
    setLoading(true);
    setError(null);
    Promise.all([
      api.get('/academics/setup-status/'),
      api.get('/institutions/org-nodes/', {
        params: { tree: 1, ...(nodeTypeFilter ? { node_type: nodeTypeFilter } : {}), ...(search ? { search } : {}) },
      }),
      api.get('/institutions/faculties/').catch(() => ({ data: { data: { results: [] } } })),
    ])
      .then(([setupRes, orgRes, facRes]) => {
        setSetup(setupRes.data?.data || setupRes.data || null);
        setOrgData(orgRes.data?.data || orgRes.data || { results: [], tree: [], count: 0 });
        setFaculties(facRes.data?.data?.results || facRes.data?.results || []);
      })
      .catch((err) => setError(extractApiErrorSync(err, 'Failed to load setup status and org hierarchy')))
      .finally(() => setLoading(false));
  }, [nodeTypeFilter, search]);

  useEffect(() => { loadAll(); }, [loadAll, refreshSignal]);

  const handleVerifyDb = async () => {
    setVerifying(true);
    try {
      const r = await api.post('/academics/setup-status/verify/', {});
      const updated = r.data?.data || r.data;
      setSetup(updated);
      toast.success(
        updated?.verified_complete
          ? 'All 5 setup steps verified in the database!'
          : `DB check complete: ${updated?.verified_count || 0} of 5 steps verified.`
      );
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not verify setup status'));
    } finally {
      setVerifying(false);
    }
  };

  const handleCreateOrgNode = async (kind) => {
    const forms = {
      faculty: { state: facultyForm, url: '/institutions/faculties/', label: 'Faculty',
        build: (f) => ({ name: f.name.trim(), code: f.code.trim() }),
        valid: (f) => f.name.trim() && f.code.trim(),
        reset: () => setFacultyForm({ name: '', code: '' }) },
      department: { state: deptForm, url: '/institutions/departments/', label: 'Department',
        build: (f) => ({ name: f.name.trim(), code: f.code.trim(), faculty: f.faculty }),
        valid: (f) => f.name.trim() && f.code.trim() && f.faculty,
        reset: () => setDeptForm({ name: '', code: '', faculty: '' }) },
      level: { state: levelForm, url: '/institutions/levels/', label: 'Level',
        build: (f) => ({ name: f.name.trim(), order: parseInt(f.order, 10) || 1 }),
        valid: (f) => f.name.trim(),
        reset: () => setLevelForm({ name: '', order: '1' }) },
    };
    const form = forms[kind];
    if (!form.valid(form.state)) {
      toast.error(`Enter a name${kind === 'department' ? ', code, and faculty' : ' and code'}.`);
      return;
    }
    setSavingOrg(kind);
    try {
      await api.post(form.url, form.build(form.state));
      toast.success(`${form.label} created.`);
      form.reset();
      await loadAll();
      handleVerifyDb();
    } catch (err) {
      toast.error(extractApiErrorSync(err, `Could not create ${form.label.toLowerCase()}`));
    } finally {
      setSavingOrg(null);
    }
  };

  if (loading && !setup) return <LoadingSpinner className="h-48" />;
  if (error && !setup) return <WorkspaceError message={error} onRetry={loadAll} />;

  const steps = setup?.verified_steps || [];
  const verifiedCount = setup?.verified_count ?? steps.filter((s) => s.verified).length;
  const pct = Math.round((verifiedCount / Math.max(steps.length, 1)) * 100);
  const treeNodes = orgData.tree || orgData.results || [];

  return (
    <div className="space-y-6" data-testid="setup-org-panel">
      {/* 5 DB-verified Setup Wizard */}
      <div className="card space-y-4" data-testid="db-verified-setup-wizard">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-lg font-semibold text-white">Setup Wizard (5 DB-Verified Steps)</h2>
              <span className={setup?.verified_complete ? 'badge-success' : 'badge-warning'}>
                {verifiedCount} / {steps.length || 5} verified in DB
              </span>
              {setup?.is_trial && setup?.trial_ends_at && (
                <span className="badge-info">
                  Trial ends {new Date(setup.trial_ends_at).toLocaleDateString()}
                </span>
              )}
            </div>
            <p className="text-sm text-slate-400 mt-1">
              Every step below is verified directly against live records in{' '}
              <strong className="text-white">{setup?.institution_name || 'your institution'}</strong> — never a manual click-through.
            </p>
          </div>
          <button
            type="button"
            onClick={handleVerifyDb}
            disabled={verifying}
            className="btn-secondary text-sm flex items-center gap-2"
            data-testid="verify-db-setup-btn"
          >
            <ArrowPathIcon className={`w-4 h-4 ${verifying ? 'animate-spin' : ''}`} />
            {verifying ? 'Checking DB...' : 'Re-verify in DB'}
          </button>
        </div>

        {/* Progress bar */}
        <div className="w-full h-2 bg-slate-800 rounded-full overflow-hidden">
          <div
            className={`h-full transition-all duration-300 ${setup?.verified_complete ? 'bg-green-500' : 'bg-primary-500'}`}
            style={{ width: `${pct}%` }}
          />
        </div>

        {/* 5 DB-verified step cards */}
        <div className="space-y-2.5">
          {steps.map((step) => (
            <div
              key={step.key}
              data-testid={`setup-step-${step.key}`}
              data-verified={step.verified ? 'true' : 'false'}
              className={`rounded-lg border p-4 flex flex-wrap items-center justify-between gap-3 ${
                step.verified
                  ? 'border-green-500/30 bg-green-500/5'
                  : 'border-slate-700 bg-slate-900/50'
              }`}
            >
              <div className="flex items-start gap-3 min-w-0 flex-1">
                {step.verified ? (
                  <CheckCircleIcon className="w-5 h-5 text-green-400 flex-shrink-0 mt-0.5" />
                ) : (
                  <ExclamationCircleIcon className="w-5 h-5 text-amber-400 flex-shrink-0 mt-0.5" />
                )}
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs font-mono text-slate-500">Step {step.order}</span>
                    <p className="font-medium text-white text-sm">{step.title}</p>
                    <span className={step.verified ? 'badge-success' : 'badge-warning'}>
                      {step.verified ? 'Verified in DB' : 'Action required'}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-0.5">{step.description}</p>
                  <p className="text-xs font-mono text-slate-300 mt-1">{step.db_metric}</p>
                </div>
              </div>

              {onNavigateTab && step.action_tab && (
                <button
                  type="button"
                  onClick={() => onNavigateTab(step.action_tab)}
                  className="btn-secondary text-xs flex items-center gap-1.5 flex-shrink-0"
                >
                  <span>{step.verified ? 'Review' : 'Configure'}</span>
                  <ChevronRightIcon className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Manual org setup — no SMS connector required */}
      <div className="card space-y-4" data-testid="manual-org-setup">
        <div>
          <h3 className="text-base font-semibold text-white">Define Organization Manually</h3>
          <p className="text-xs text-slate-400 mt-1">
            No school system to sync? Create your faculties, departments, and levels directly.
            Steps verify against the database as you go.
          </p>
        </div>
        <div className="grid gap-4 md:grid-cols-3">
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3.5 space-y-2.5">
            <p className="text-sm font-medium text-white">Add Faculty</p>
            <input
              aria-label="Faculty name"
              placeholder="e.g. Science"
              value={facultyForm.name}
              onChange={(e) => setFacultyForm({ ...facultyForm, name: e.target.value })}
              className="input text-sm w-full"
              data-testid="add-faculty-name"
            />
            <input
              aria-label="Faculty code"
              placeholder="Code, e.g. SCI"
              value={facultyForm.code}
              onChange={(e) => setFacultyForm({ ...facultyForm, code: e.target.value })}
              className="input text-sm w-full"
              data-testid="add-faculty-code"
            />
            <button
              type="button"
              onClick={() => handleCreateOrgNode('faculty')}
              disabled={savingOrg === 'faculty'}
              className="btn-primary text-sm w-full"
              data-testid="add-faculty-btn"
            >
              {savingOrg === 'faculty' ? 'Saving...' : 'Add Faculty'}
            </button>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3.5 space-y-2.5">
            <p className="text-sm font-medium text-white">Add Department</p>
            <select
              aria-label="Department faculty"
              value={deptForm.faculty}
              onChange={(e) => setDeptForm({ ...deptForm, faculty: e.target.value })}
              className="input text-sm w-full"
              data-testid="add-department-faculty"
            >
              <option value="">Select faculty…</option>
              {faculties.map((f) => (
                <option key={f.id} value={f.id}>{f.name}{f.code ? ` (${f.code})` : ''}</option>
              ))}
            </select>
            <input
              aria-label="Department name"
              placeholder="e.g. Computer Science"
              value={deptForm.name}
              onChange={(e) => setDeptForm({ ...deptForm, name: e.target.value })}
              className="input text-sm w-full"
              data-testid="add-department-name"
            />
            <input
              aria-label="Department code"
              placeholder="Code, e.g. CS"
              value={deptForm.code}
              onChange={(e) => setDeptForm({ ...deptForm, code: e.target.value })}
              className="input text-sm w-full"
              data-testid="add-department-code"
            />
            <button
              type="button"
              onClick={() => handleCreateOrgNode('department')}
              disabled={savingOrg === 'department' || faculties.length === 0}
              className="btn-primary text-sm w-full"
              data-testid="add-department-btn"
            >
              {savingOrg === 'department' ? 'Saving...' : 'Add Department'}
            </button>
            {faculties.length === 0 && (
              <p className="text-xs text-slate-500">Create a faculty first.</p>
            )}
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3.5 space-y-2.5">
            <p className="text-sm font-medium text-white">Add Level</p>
            <input
              aria-label="Level name"
              placeholder="e.g. Level 200"
              value={levelForm.name}
              onChange={(e) => setLevelForm({ ...levelForm, name: e.target.value })}
              className="input text-sm w-full"
              data-testid="add-level-name"
            />
            <input
              aria-label="Level order"
              placeholder="Order, e.g. 2"
              type="number"
              min="1"
              value={levelForm.order}
              onChange={(e) => setLevelForm({ ...levelForm, order: e.target.value })}
              className="input text-sm w-full"
              data-testid="add-level-order"
            />
            <button
              type="button"
              onClick={() => handleCreateOrgNode('level')}
              disabled={savingOrg === 'level'}
              className="btn-primary text-sm w-full"
              data-testid="add-level-btn"
            >
              {savingOrg === 'level' ? 'Saving...' : 'Add Level'}
            </button>
          </div>
        </div>
      </div>

      {/* Read-Only OrgNode Hierarchy / Filter Tree (Faculty -> Dept -> Level) */}
      <div className="card space-y-4" data-testid="readonly-org-tree">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <BuildingOffice2Icon className="w-5 h-5 text-primary-400" />
              <h3 className="text-base font-semibold text-white">Organization Hierarchy Tree (OrgNode)</h3>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs bg-slate-800 text-slate-300 border border-slate-700">
                <LockClosedIcon className="w-3.5 h-3.5 text-slate-400" /> Read-only
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Canonical filter hierarchy: Faculty -&gt; Department -&gt; Academic Level. External SMS syncs read and match this hierarchy without overwriting it.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter org node type"
              value={nodeTypeFilter}
              onChange={(e) => setNodeTypeFilter(e.target.value)}
              className="input text-xs py-1.5 w-36"
            >
              <option value="">All node types</option>
              <option value="faculty">Faculties</option>
              <option value="department">Departments</option>
              <option value="level">Academic Levels</option>
            </select>
            <input
              type="search"
              aria-label="Search organization tree"
              placeholder="Filter tree..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="input text-xs py-1.5 w-44"
            />
          </div>
        </div>

        {loading ? (
          <LoadingSpinner className="h-24" />
        ) : treeNodes.length === 0 ? (
          <p className="text-sm text-slate-500 py-6 text-center">
            No faculties, departments, or academic levels defined yet. Add departments &amp; levels or sync from your SMS.
          </p>
        ) : (
          <div className="space-y-3">
            {treeNodes.map((node) => (
              <div
                key={node.id}
                className="rounded-lg border border-slate-800 bg-slate-950/60 p-3.5 space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="badge-info uppercase text-[10px]">
                      {node.node_type === 'level_group' ? 'Levels' : node.node_type}
                    </span>
                    <span className="font-medium text-white text-sm">{node.name}</span>
                    {node.code && (
                      <span className="text-xs font-mono text-slate-400">({node.code})</span>
                    )}
                  </div>
                  <div className="flex items-center gap-2 text-xs text-slate-400">
                    <span>{node.student_count || 0} students</span>
                    <span>·</span>
                    <span>{node.course_count || 0} courses</span>
                    {node.node_type === 'department' && onOrgFilterSelect && (
                      <button
                        type="button"
                        onClick={() => onOrgFilterSelect({ department_id: node.department_id })}
                        className="text-primary-400 hover:text-primary-300 ml-1"
                      >
                        Filter roster
                      </button>
                    )}
                  </div>
                </div>

                {Array.isArray(node.children) && node.children.length > 0 && (
                  <div className="pl-5 border-l border-slate-800 space-y-1.5 pt-1">
                    {node.children.map((child) => (
                      <div
                        key={child.id}
                        className="flex flex-wrap items-center justify-between gap-2 py-1 px-2 rounded hover:bg-slate-900"
                      >
                        <div className="flex items-center gap-2">
                          <span className="text-[10px] uppercase px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                            {child.node_type}
                          </span>
                          <span className="text-sm text-slate-200">{child.name}</span>
                          {child.code && <span className="text-xs font-mono text-slate-500">{child.code}</span>}
                        </div>
                        <div className="flex items-center gap-2 text-xs text-slate-400">
                          <span>{child.student_count || 0} students · {child.course_count || 0} courses</span>
                          {child.node_type === 'department' && onOrgFilterSelect && child.department_id && (
                            <button
                              type="button"
                              onClick={() => onOrgFilterSelect({ department_id: child.department_id })}
                              className="text-primary-400 hover:text-primary-300"
                            >
                              Filter
                            </button>
                          )}
                          {child.node_type === 'level' && onOrgFilterSelect && child.level_id && (
                            <button
                              type="button"
                              onClick={() => onOrgFilterSelect({ level_id: child.level_id })}
                              className="text-primary-400 hover:text-primary-300"
                            >
                              Filter
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
