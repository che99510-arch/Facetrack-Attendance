import React, { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import { MagnifyingGlassIcon, CpuChipIcon, TrashIcon, XMarkIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import {
  WorkspaceHeader, WorkspaceTabs, WorkspaceEmpty, WorkspaceError,
} from '../../components/common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';

/**
 * /app/academic — Workspace 3 of 5 (Stage 5 consolidation).
 *
 * Four tabs: students, courses, timetables, policies.
 * The active tab is mirrored in the URL (/app/academic/courses etc.) so
 * tabs can be deep-linked and the browser back button works.
 */

const TABS = [
  { key: 'students', label: 'Students' },
  { key: 'courses', label: 'Courses' },
  { key: 'timetables', label: 'Timetables' },
  { key: 'policies', label: 'Attendance Policies' },
  { key: 'staff', label: 'Staff & Invitations' },
];

export default function AcademicWorkspace() {
  const { user } = useSelector(s => s.auth);
  const { tab: tabParam } = useParams();
  const navigate = useNavigate();
  const valid = TABS.some(t => t.key === tabParam);
  // Derived from the URL — no local mirror, so deep links and the
  // browser back button always agree with the active tab.
  const tab = valid ? tabParam : 'students';
  const canManageStaff = hasPermission(user, 'can_manage_staff');
  const visibleTabs = TABS.filter(t => t.key !== 'staff' || canManageStaff);

  const changeTab = (key) => {
    navigate(key === 'students' ? '/app/academic' : `/app/academic/${key}`, { replace: true });
  };

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        title="Academic"
        description="Students, courses, timetables and the attendance policies that drive recognition."
      />

      <WorkspaceTabs tabs={visibleTabs} active={tab} onChange={changeTab} />

      {tab === 'students' && <StudentsTab />}
      {tab === 'courses' && <CoursesTab />}
      {tab === 'timetables' && <TimetablesTab />}
      {tab === 'policies' && <PoliciesTab />}
      {tab === 'staff' && canManageStaff && <StaffTab />}
    </div>
  );
}

/* ── Staff & invitations (Track B) ──────────────────────────────── */

const INVITE_ROLES = [
  { value: 'school_admin', label: 'School admin' },
  { value: 'department_admin', label: 'Department admin' },
  { value: 'lecturer', label: 'Lecturer' },
  { value: 'attendance_officer', label: 'Attendance officer' },
  { value: 'technical_operator', label: 'Technical operator' },
];

function StaffTab() {
  const { user } = useSelector(s => s.auth);
  const [invitations, setInvitations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(null);
  const [form, setForm] = useState({ email: '', role: 'lecturer', expires_hours: 72 });
  const [acceptUrl, setAcceptUrl] = useState('');

  const load = () => {
    setLoading(true);
    api.get('/register/invitations/')
      .then(r => setInvitations(r.data.data?.results || r.data.results || []))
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
      toast.error(err.response?.data?.error?.message
        || err.response?.data?.detail
        || 'Could not create invitation');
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
            Send an invitation link. The person sets a password and joins this
            institution with the role you choose.
          </p>
        </div>
        <form onSubmit={handleCreate}
          className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <div className="sm:col-span-2">
            <label className="block text-xs text-slate-400 mb-1" htmlFor="inv-email">
              Email
            </label>
            <input
              id="inv-email"
              type="email"
              required
              value={form.email}
              onChange={e => setForm(p => ({ ...p, email: e.target.value }))}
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
              onChange={e => setForm(p => ({ ...p, role: e.target.value }))}
              className="input text-sm"
            >
              {INVITE_ROLES
                .filter(r => user?.role === 'super_admin' || r.value !== 'school_admin')
                .map(r => (
                  <option key={r.value} value={r.value}>{r.label}</option>
                ))}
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
              onChange={e => setForm(p => ({
                ...p, expires_hours: Number(e.target.value) || 72,
              }))}
              className="input text-sm"
            />
          </div>
          <div className="sm:col-span-4">
            <button type="submit" disabled={creating} className="btn-primary text-sm">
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
        <WorkspaceEmpty
          title="No invitations yet"
          description="Invite a lecturer, attendance officer or technical operator above."
        />
      ) : (
        <div className="space-y-2">
          {invitations.map(inv => (
            <div key={inv.id} className="card flex flex-wrap items-center gap-4 py-4">
              <div className="flex-1 min-w-0">
                <p className="font-medium text-white text-sm">
                  {inv.email}
                  <span className="text-slate-400 font-normal">
                    {' '}· {String(inv.role || '').replace(/_/g, ' ')}
                  </span>
                </p>
                <p className="text-xs text-slate-400 mt-0.5">
                  Expires {inv.expires_at
                    ? new Date(inv.expires_at).toLocaleString()
                    : '—'}
                  {inv.accepted_at && (
                    <> · accepted {new Date(inv.accepted_at).toLocaleString()}</>
                  )}
                </p>
              </div>
              <span className={inv.status === 'accepted'
                ? 'badge-success'
                : inv.status === 'pending' ? 'badge-warning' : 'badge-danger'}>
                {String(inv.status || '').replace(/_/g, ' ')}
              </span>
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

/* ── Students ───────────────────────────────────────────────────── */

function StudentsTab() {
  const { user } = useSelector(s => s.auth);
  const canTrain = hasPermission(user, 'can_manage_compliance');
  const canManage = hasPermission(user, 'can_manage_staff');
  const [students, setStudents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [training, setTraining] = useState({});
  const [error, setError] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [creatingLogin, setCreatingLogin] = useState(null);
  const [credential, setCredential] = useState(null);
  const [eraseTarget, setEraseTarget] = useState(null);
  const [eraseStep, setEraseStep] = useState(1);
  const [eraseReason, setEraseReason] = useState('');
  const [eraseAck, setEraseAck] = useState(false);
  const [erasing, setErasing] = useState(false);
  const [eraseResult, setEraseResult] = useState(null);
  const [form, setForm] = useState({
    student_id: '', first_name: '', last_name: '', email: '', phone: '',
  });

  const fetchStudents = (q = '', p = 1) => {
    setLoading(true);
    api.get('/students/', { params: { search: q, page: p } })
      .then(r => {
        setStudents(r.data.data.results);
        setTotalPages(r.data.data.total_pages);
        setError(null);
      })
      .catch(() => setError('Failed to load students'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { fetchStudents(search, page); }, [search, page]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.post('/students/', form);
      toast.success(`Student ${form.student_id} created`);
      setForm({ student_id: '', first_name: '', last_name: '', email: '', phone: '' });
      setShowForm(false);
      setPage(1);
      fetchStudents(search, 1);
    } catch (err) {
      const d = err?.response?.data?.error?.details;
      const first = d ? Object.values(d).flat()[0] : null;
      toast.error(first || err?.response?.data?.error?.message || 'Could not create student');
    } finally {
      setSaving(false);
    }
  };

  const handleCreateLogin = async (s) => {
    setCreatingLogin(s.id);
    try {
      const r = await api.post(`/students/${s.id}/create-account/`);
      const d = r.data.data || {};
      setCredential({
        name: s.full_name,
        email: d.email,
        password: d.temporary_password,
        created: d.created,
      });
      toast.success(d.created
        ? `Login created for ${s.full_name}`
        : `Password reset for ${s.full_name}`);
    } catch (err) {
      toast.error(err?.response?.data?.error?.message || 'Could not create login');
    } finally {
      setCreatingLogin(null);
    }
  };

  const handleTrainEmbedding = async (studentId, name) => {
    setTraining(prev => ({ ...prev, [studentId]: true }));
    try {
      await api.post(`/embeddings/train/${studentId}/`);
      toast.success(`Embedding training queued for ${name}`);
    } catch {
      toast.error('Failed to queue training');
    } finally {
      setTraining(prev => ({ ...prev, [studentId]: false }));
    }
  };

  const trainAll = async () => {
    try {
      await api.post('/embeddings/train/');
      toast.success('Training queued for all students');
      fetchStudents(search, page);
    } catch {
      toast.error('Failed to queue training');
    }
  };

  const openErase = (s) => {
    setEraseTarget(s);
    setEraseStep(1);
    setEraseReason('');
    setEraseAck(false);
    setEraseResult(null);
  };

  const closeErase = () => {
    if (erasing) return;
    setEraseTarget(null);
    setEraseResult(null);
  };

  const handleErase = async () => {
    if (!eraseTarget) return;
    setErasing(true);
    try {
      const r = await api.post(`/embeddings/students/${eraseTarget.id}/erase/`, {
        reason: eraseReason.trim(),
      });
      const d = r.data.data || {};
      setEraseResult(d);
      toast.success(`Biometric data erased — receipt ${d.receipt_number || ''}`);
      fetchStudents(search, page);
    } catch (err) {
      const body = err?.response?.data;
      toast.error(body?.error?.details?.detail || body?.detail
        || body?.error?.message || 'Could not erase biometric data');
    } finally {
      setErasing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[240px]">
          <MagnifyingGlassIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-slate-400" />
          <input
            className="input pl-10"
            placeholder="Search by name, ID, or email..."
            value={search}
            onChange={e => { setSearch(e.target.value); setPage(1); }}
          />
        </div>
        {canTrain && (
          <button onClick={trainAll} className="btn-primary flex items-center gap-2 text-sm">
            <CpuChipIcon className="w-4 h-4" /> Train All Embeddings
          </button>
        )}
        {canManage && (
          <button onClick={() => setShowForm(v => !v)} className="btn-secondary text-sm">
            {showForm ? 'Cancel' : '+ New Student'}
          </button>
        )}
      </div>

      {showForm && canManage && (
        <form onSubmit={handleCreate} className="card space-y-4">
          <h3 className="font-semibold text-white">Add a student</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {[
              { key: 'student_id', label: 'Student ID / Matric', required: true },
              { key: 'first_name', label: 'First name', required: true },
              { key: 'last_name', label: 'Last name', required: true },
              { key: 'email', label: 'Email', type: 'email' },
              { key: 'phone', label: 'Phone', type: 'tel' },
            ].map(({ key, label, required, type }) => (
              <div key={key}>
                <label className="block text-xs text-slate-400 mb-1" htmlFor={`stu-${key}`}>
                  {label}
                </label>
                <input
                  id={`stu-${key}`}
                  type={type || 'text'}
                  required={!!required}
                  value={form[key]}
                  onChange={e => setForm(prev => ({ ...prev, [key]: e.target.value }))}
                  className="input text-sm"
                />
              </div>
            ))}
          </div>
          <div className="flex gap-3">
            <button type="submit" disabled={saving} className="btn-primary text-sm">
              {saving ? 'Creating…' : 'Create student'}
            </button>
            <button type="button" onClick={() => setShowForm(false)} className="btn-secondary text-sm">
              Cancel
            </button>
          </div>
        </form>
      )}

      <WorkspaceError message={error} />

      {credential && (
        <div className="card border border-primary-500/40 space-y-2">
          <div className="flex items-start justify-between gap-3">
            <h3 className="font-semibold text-white">
              Student login {credential.created ? 'created' : 'password reset'} — {credential.name}
            </h3>
            <button
              type="button"
              onClick={() => setCredential(null)}
              className="text-xs text-slate-400 hover:text-white"
            >
              Dismiss
            </button>
          </div>
          <p className="text-sm text-slate-400">
            Share these credentials with the student. The temporary password is shown once.
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
            <div>
              <span className="block text-xs text-slate-500">Email</span>
              <span className="font-mono text-white">{credential.email}</span>
            </div>
            <div>
              <span className="block text-xs text-slate-500">Temporary password</span>
              <span className="font-mono text-primary-300">{credential.password || '(unchanged — you supplied it)'}</span>
            </div>
          </div>
        </div>
      )}

      <div className="card p-0 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800">
                {['Student ID', 'Name', 'Department', 'Year', 'Embedding', 'Actions'].map(h => (
                  <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={6} className="py-12"><LoadingSpinner /></td></tr>
              ) : students.length === 0 ? (
                <tr><td colSpan={6} className="text-center py-12 text-slate-500">No students found</td></tr>
              ) : students.map(s => (
                <tr key={s.id} className="border-b border-slate-800/50 hover:bg-slate-800/30 transition-colors">
                  <td className="px-4 py-3 font-mono text-slate-300">{s.student_id}</td>
                  <td className="px-4 py-3 text-white font-medium">{s.full_name}</td>
                  <td className="px-4 py-3 text-slate-400">{s.department_name || s.department || '—'}</td>
                  <td className="px-4 py-3 text-slate-400">{s.level_name || s.level || '—'}</td>
                  <td className="px-4 py-3">
                    {s.embedding_trained
                      ? <span className="badge-success">Trained</span>
                      : <span className="badge-danger">Not trained</span>}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-3">
                      {canTrain && (
                        <button
                          onClick={() => handleTrainEmbedding(s.id, s.full_name)}
                          disabled={training[s.id]}
                          className="text-xs text-primary-400 hover:text-primary-300 transition-colors disabled:opacity-50"
                        >
                          {training[s.id] ? 'Queuing…' : 'Retrain'}
                        </button>
                      )}
                      {canManage && (
                        <button
                          onClick={() => handleCreateLogin(s)}
                          disabled={creatingLogin === s.id}
                          className="text-xs text-primary-400 hover:text-primary-300 transition-colors disabled:opacity-50"
                        >
                          {creatingLogin === s.id ? 'Creating…' : 'Create login'}
                        </button>
                      )}
                      {canTrain && (
                        <button
                          onClick={() => openErase(s)}
                          className="text-xs text-red-400 hover:text-red-300 transition-colors flex items-center gap-1"
                          title="Erase biometric data"
                        >
                          <TrashIcon className="w-3.5 h-3.5" /> Erase
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {totalPages > 1 && (
          <div className="flex items-center justify-between px-4 py-3 border-t border-slate-800">
            <button disabled={page === 1} onClick={() => setPage(p => p - 1)}
              className="btn-secondary text-xs disabled:opacity-40">Previous</button>
            <span className="text-slate-400 text-sm">Page {page} of {totalPages}</span>
            <button disabled={page === totalPages} onClick={() => setPage(p => p + 1)}
              className="btn-secondary text-xs disabled:opacity-40">Next</button>
          </div>
        )}
      </div>

      {/* Two-step biometric erasure confirmation */}
      {eraseTarget && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4"
          onClick={closeErase} role="dialog" aria-modal="true" aria-labelledby="stu-erase-title">
          <div className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-xl shadow-2xl p-6"
            onClick={e => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-3 mb-4">
              <h2 id="stu-erase-title" className="text-lg font-semibold text-white flex items-center gap-2">
                <TrashIcon className="w-5 h-5 text-red-400" /> Erase biometric data
              </h2>
              <button type="button" onClick={closeErase} disabled={erasing}
                className="text-slate-400 hover:text-white disabled:opacity-50" aria-label="Close">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            {eraseResult ? (
              <div className="space-y-4">
                <div className="text-sm">
                  <p className="font-medium text-white">Biometric data erased</p>
                  <p className="text-slate-400 mt-1">
                    {eraseTarget.full_name} ({eraseTarget.student_id})
                  </p>
                </div>
                <dl className="text-sm bg-slate-800/60 rounded-lg p-3 space-y-1.5">
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-400">Receipt number</dt>
                    <dd className="font-mono text-xs text-primary-300">{eraseResult.receipt_number || '—'}</dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-400">Templates erased</dt>
                    <dd className="text-white">{eraseResult.deleted_embeddings}</dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-400">Photos erased</dt>
                    <dd className="text-white">{eraseResult.deleted_photos}</dd>
                  </div>
                </dl>
                <div className="flex justify-end">
                  <button type="button" onClick={closeErase} className="btn-primary text-sm">Done</button>
                </div>
              </div>
            ) : eraseStep === 1 ? (
              <div className="space-y-4">
                <p className="text-sm text-slate-300">
                  You are about to permanently erase the biometric templates and enrollment
                  photos for <span className="font-medium text-white">{eraseTarget.full_name}</span>
                  {' '}(<span className="font-mono text-xs">{eraseTarget.student_id}</span>).
                </p>
                <p className="text-sm text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">
                  This cannot be undone. A deletion receipt will be recorded.
                </p>
                <div className="flex justify-end gap-3">
                  <button type="button" onClick={closeErase} className="btn-secondary text-sm">Cancel</button>
                  <button type="button" onClick={() => setEraseStep(2)} className="btn-danger text-sm">
                    Continue
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <label className="block text-xs text-slate-400" htmlFor="stu-erase-reason">
                  Reason (stored on the deletion receipt)
                </label>
                <textarea
                  id="stu-erase-reason"
                  className="input text-sm min-h-[72px]"
                  placeholder="e.g. Student requested erasure under data-protection policy"
                  value={eraseReason}
                  onChange={e => setEraseReason(e.target.value)}
                  maxLength={500}
                />
                <label className="flex items-start gap-2 text-sm text-slate-300 cursor-pointer">
                  <input type="checkbox" checked={eraseAck}
                    onChange={e => setEraseAck(e.target.checked)} className="mt-1" />
                  <span>
                    I understand this permanently deletes {eraseTarget.full_name}'s biometric
                    templates and photos and cannot be undone.
                  </span>
                </label>
                <div className="flex justify-end gap-3">
                  <button type="button" onClick={() => setEraseStep(1)} disabled={erasing}
                    className="btn-secondary text-sm">Back</button>
                  <button type="button" onClick={handleErase}
                    disabled={!eraseAck || erasing}
                    className="btn-danger text-sm disabled:opacity-50">
                    {erasing ? 'Erasing…' : 'Erase permanently'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/* ── Courses ────────────────────────────────────────────────────── */

function CoursesTab() {
  const { user } = useSelector(s => s.auth);
  const canManage = hasPermission(user, 'can_manage_staff');
  const [courses, setCourses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [departments, setDepartments] = useState([]);
  const [form, setForm] = useState({
    course_code: '', course_title: '', credits: 3, department: '', level: '',
  });

  const load = () => {
    setLoading(true);
    api.get('/courses/')
      .then(r => { setCourses(r.data.data?.results || []); setError(null); })
      .catch(() => setError('Failed to load courses'))
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  useEffect(() => {
    if (!showForm) return;
    api.get('/institutions/departments/')
      .then(r => setDepartments(r.data.data?.results || []))
      .catch(() => {});
  }, [showForm]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        course_code: form.course_code.trim().toUpperCase(),
        course_title: form.course_title.trim(),
        credits: Number(form.credits) || 3,
      };
      if (form.department) payload.department = form.department;
      if (form.level) payload.level = form.level;
      await api.post('/courses/', payload);
      toast.success(`Course ${payload.course_code} created`);
      setForm({ course_code: '', course_title: '', credits: 3, department: '', level: '' });
      setShowForm(false);
      load();
    } catch (err) {
      const d = err?.response?.data?.error?.details;
      const first = d ? Object.values(d).flat()[0] : null;
      toast.error(first || err?.response?.data?.error?.message || 'Could not create course');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} />;

  return (
    <div className="space-y-4">
      {canManage && (
        <div className="flex justify-end">
          <button onClick={() => setShowForm(v => !v)} className="btn-secondary text-sm">
            {showForm ? 'Cancel' : '+ New Course'}
          </button>
        </div>
      )}

      {showForm && canManage && (
        <form onSubmit={handleCreate} className="card space-y-4">
          <h3 className="font-semibold text-white">Add a course</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="crs-code">Course code</label>
              <input id="crs-code" required className="input text-sm"
                placeholder="CS101"
                value={form.course_code}
                onChange={e => setForm(p => ({ ...p, course_code: e.target.value }))} />
            </div>
            <div className="lg:col-span-2">
              <label className="block text-xs text-slate-400 mb-1" htmlFor="crs-title">Title</label>
              <input id="crs-title" required className="input text-sm"
                placeholder="Introduction to Computing"
                value={form.course_title}
                onChange={e => setForm(p => ({ ...p, course_title: e.target.value }))} />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="crs-credits">Credits</label>
              <input id="crs-credits" type="number" min="1" max="12" className="input text-sm"
                value={form.credits}
                onChange={e => setForm(p => ({ ...p, credits: Number(e.target.value) || 3 }))} />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="crs-dept">Department (optional)</label>
              <select id="crs-dept" className="input text-sm"
                value={form.department}
                onChange={e => setForm(p => ({ ...p, department: e.target.value }))}>
                <option value="">— None —</option>
                {departments.map(d => (
                  <option key={d.id} value={d.id}>{d.name}</option>
                ))}
              </select>
            </div>
          </div>
          <div className="flex gap-3">
            <button type="submit" disabled={saving} className="btn-primary text-sm">
              {saving ? 'Creating…' : 'Create course'}
            </button>
            <button type="button" onClick={() => setShowForm(false)} className="btn-secondary text-sm">
              Cancel
            </button>
          </div>
        </form>
      )}

      {courses.length === 0 ? (
        <WorkspaceEmpty title="No courses found" />
      ) : (
        <div className="card p-0 overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-800">
                  {['Code', 'Title', 'Department', 'Credits', 'Registered', 'Status'].map(h => (
                    <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {courses.map(c => (
                  <tr key={c.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                    <td className="px-4 py-3 font-mono text-white">{c.course_code}</td>
                    <td className="px-4 py-3 text-slate-300">{c.course_title}</td>
                    <td className="px-4 py-3 text-slate-400">{c.department_name || c.department || '—'}</td>
                    <td className="px-4 py-3 text-slate-400">{c.credits}</td>
                    <td className="px-4 py-3 text-slate-300">{c.registered_count}</td>
                    <td className="px-4 py-3">
                      {c.is_active
                        ? <span className="badge-success">Active</span>
                        : <span className="badge-danger">Inactive</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

/* ── Timetables ─────────────────────────────────────────────────── */

function TimetablesTab() {
  const { user } = useSelector(s => s.auth);
  const canManage = hasPermission(user, 'can_manage_staff');
  const [timetables, setTimetables] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [courses, setCourses] = useState([]);
  const [classrooms, setClassrooms] = useState([]);
  const [form, setForm] = useState({
    course: '', lecturer: '', classroom: '', day_of_week: 'monday',
    start_time: '09:00', end_time: '10:00', semester: '2026-S1', academic_year: '2026/2027',
  });

  const load = () => {
    setLoading(true);
    api.get('/timetables/')
      .then(r => { setTimetables(r.data.data?.results || []); setError(null); })
      .catch(() => setError('Failed to load timetables'))
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  useEffect(() => {
    if (!showForm) return;
    api.get('/courses/').then(r => setCourses(r.data.data?.results || [])).catch(() => {});
    api.get('/sessions/classrooms/').then(r => setClassrooms(r.data.data?.results || [])).catch(() => {});
  }, [showForm]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = { ...form, start_time: form.start_time.slice(0, 5), end_time: form.end_time.slice(0, 5) };
      if (!payload.classroom) delete payload.classroom;
      if (!payload.lecturer) delete payload.lecturer;
      await api.post('/timetables/', payload);
      toast.success('Timetable entry created');
      setShowForm(false);
      load();
    } catch (err) {
      const d = err?.response?.data?.error?.details;
      const first = d ? Object.values(d).flat()[0] : null;
      toast.error(first || err?.response?.data?.error?.message || 'Could not create timetable entry');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} />;

  return (
    <div className="space-y-4">
      {canManage && (
        <div className="flex justify-end">
          <button onClick={() => setShowForm(v => !v)} className="btn-secondary text-sm">
            {showForm ? 'Cancel' : '+ New Timetable Entry'}
          </button>
        </div>
      )}

      {showForm && canManage && (
        <form onSubmit={handleCreate} className="card space-y-4">
          <h3 className="font-semibold text-white">Add a timetable entry</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="lg:col-span-2">
              <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-course">Course</label>
              <select id="tt-course" required className="input text-sm"
                value={form.course}
                onChange={e => setForm(p => ({ ...p, course: e.target.value }))}>
                <option value="" disabled>Select course…</option>
                {courses.map(c => (
                  <option key={c.id} value={c.id}>{c.course_code} — {c.course_title}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-day">Day</label>
              <select id="tt-day" className="input text-sm"
                value={form.day_of_week}
                onChange={e => setForm(p => ({ ...p, day_of_week: e.target.value }))}>
                {['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'].map(d => (
                  <option key={d} value={d}>{d[0].toUpperCase() + d.slice(1)}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-room">Classroom</label>
              <select id="tt-room" className="input text-sm"
                value={form.classroom}
                onChange={e => setForm(p => ({ ...p, classroom: e.target.value }))}>
                <option value="">— None —</option>
                {classrooms.map(c => (
                  <option key={c.id} value={c.id}>{c.code} — {c.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-start">Start</label>
              <input id="tt-start" type="time" className="input text-sm"
                value={form.start_time}
                onChange={e => setForm(p => ({ ...p, start_time: e.target.value }))} />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-end">End</label>
              <input id="tt-end" type="time" className="input text-sm"
                value={form.end_time}
                onChange={e => setForm(p => ({ ...p, end_time: e.target.value }))} />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-sem">Semester</label>
              <input id="tt-sem" className="input text-sm"
                value={form.semester}
                onChange={e => setForm(p => ({ ...p, semester: e.target.value }))} />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-year">Academic year</label>
              <input id="tt-year" className="input text-sm"
                value={form.academic_year}
                onChange={e => setForm(p => ({ ...p, academic_year: e.target.value }))} />
            </div>
          </div>
          <div className="flex gap-3">
            <button type="submit" disabled={saving} className="btn-primary text-sm">
              {saving ? 'Creating…' : 'Create timetable entry'}
            </button>
            <button type="button" onClick={() => setShowForm(false)} className="btn-secondary text-sm">
              Cancel
            </button>
          </div>
        </form>
      )}

      {timetables.length === 0 ? (
        <WorkspaceEmpty title="No timetable entries" />
      ) : (
        <div className="card p-0 overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-800">
                  {['Course', 'Lecturer', 'Classroom', 'Day', 'Start', 'End', 'Status'].map(h => (
                    <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {timetables.map(t => (
                  <tr key={t.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                    <td className="px-4 py-3 font-medium text-white">{t.course_detail?.course_code}</td>
                    <td className="px-4 py-3 text-slate-400">{t.lecturer_detail?.full_name}</td>
                    <td className="px-4 py-3 text-slate-400">{t.classroom}</td>
                    <td className="px-4 py-3 text-slate-300 capitalize">{t.day_of_week}</td>
                    <td className="px-4 py-3 text-slate-300">{t.start_time}</td>
                    <td className="px-4 py-3 text-slate-300">{t.end_time}</td>
                    <td className="px-4 py-3">
                      {t.is_currently_active
                        ? <span className="badge-success">Active Now</span>
                        : t.is_active
                          ? <span className="badge-info">Scheduled</span>
                          : <span className="badge-danger">Inactive</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

/* ── Attendance Policies ────────────────────────────────────────── */

const FIELD_HELP = {
  grace_period_minutes: 'Students arriving within this window are still marked PRESENT.',
  late_threshold_minutes: 'Students arriving after this many minutes are marked LATE.',
  early_departure_minutes: 'Students who leave this many minutes before the end are marked LEFT EARLY.',
  absence_gap_seconds: 'Seconds of non-detection that closes a presence interval.',
  min_presence_ratio: 'Minimum fraction of session time (0–1) to count as present. e.g. 0.75 = 75%',
  min_eligibility_percent: 'Cumulative attendance percentage required for exam eligibility.',
  high_confidence_threshold: 'Recognition confidence ≥ this → auto-accepted (0–1).',
  low_confidence_threshold: 'Recognition confidence between this and high → pending verification.',
};

const POLICY_NUMBERS = [
  { label: 'Grace period (minutes)', field: 'grace_period_minutes', step: 1 },
  { label: 'Late threshold (minutes)', field: 'late_threshold_minutes', step: 1 },
  { label: 'Early departure (minutes)', field: 'early_departure_minutes', step: 1 },
  { label: 'Absence gap (seconds)', field: 'absence_gap_seconds', step: 1 },
  { label: 'Min presence ratio (0–1)', field: 'min_presence_ratio', step: 0.05 },
  { label: 'Min eligibility %', field: 'min_eligibility_percent', step: 1 },
  { label: 'High confidence threshold', field: 'high_confidence_threshold', step: 0.01 },
  { label: 'Low confidence threshold', field: 'low_confidence_threshold', step: 0.01 },
];

function PoliciesTab() {
  const [policies, setPolicies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);

  const load = () => {
    setLoading(true);
    api.get('/attendance/policies/')
      .then(r => { setPolicies(r.data.data?.results || []); setError(null); })
      .catch(() => setError('Failed to load attendance policies'))
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  const save = async () => {
    if (!editing) return;
    setSaving(true);
    try {
      const r = editing.id
        ? await api.patch(`/attendance/policies/${editing.id}/`, editing)
        : await api.post('/attendance/policies/', editing);
      const saved = r.data.data;
      setPolicies(prev => editing.id
        ? prev.map(p => (p.id === editing.id ? saved : p))
        : [...prev, saved]);
      toast.success('Policy saved');
      setEditing(null);
    } catch (e) {
      toast.error(e?.response?.data?.error?.message || 'Save failed');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} />;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-400">
          Configure institution-wide rules. All thresholds are enforced server-side.
        </p>
        <button onClick={() => setEditing({})} className="btn-primary text-sm">
          + New Policy
        </button>
      </div>

      {policies.length === 0 && !editing && (
        <WorkspaceEmpty title="No attendance policies configured."
          action={(
            <button onClick={() => setEditing({})} className="btn-primary text-sm">
              Create Default Policy
            </button>
          )} />
      )}

      <div className="space-y-3">
        {policies.map(p => (
          <div key={p.id} className="card flex items-center justify-between gap-4">
            <div>
              <p className="font-medium text-white">
                {p.name}
                {p.course
                  ? <span className="text-xs text-primary-400 ml-2">(Course override)</span>
                  : ''}
              </p>
              <p className="text-xs text-slate-400 mt-0.5">
                Grace {p.grace_period_minutes}m · Late {p.late_threshold_minutes}m ·
                Min presence {Math.round((p.min_presence_ratio || 0) * 100)}% ·
                Eligibility {p.min_eligibility_percent}%
              </p>
            </div>
            <button onClick={() => setEditing({ ...p })} className="btn-secondary text-xs">
              Edit
            </button>
          </div>
        ))}
      </div>

      {editing && (
        <div className="card border border-primary-700 space-y-4">
          <h3 className="font-semibold text-white">
            {editing.id ? 'Edit Policy' : 'New Policy'}
          </h3>
          <div>
            <label className="block text-sm text-slate-300 mb-1" htmlFor="policy-name">Name</label>
            <input id="policy-name" type="text" className="input w-64"
              value={editing.name ?? ''}
              onChange={e => setEditing(prev => ({ ...prev, name: e.target.value }))} />
          </div>
          {POLICY_NUMBERS.map(f => (
            <div key={f.field}>
              <label className="block text-sm text-slate-300 mb-1" htmlFor={`policy-${f.field}`}>
                {f.label}
              </label>
              <input
                id={`policy-${f.field}`}
                type="number"
                step={f.step}
                className="input w-48"
                value={editing[f.field] ?? ''}
                onChange={e => setEditing(prev => ({
                  ...prev,
                  [f.field]: e.target.value === '' ? '' : parseFloat(e.target.value),
                }))}
              />
              {FIELD_HELP[f.field] && (
                <p className="text-xs text-slate-500 mt-1">{FIELD_HELP[f.field]}</p>
              )}
            </div>
          ))}
          <div className="flex gap-3">
            <button onClick={save} disabled={saving} className="btn-primary text-sm">
              {saving ? 'Saving…' : 'Save'}
            </button>
            <button onClick={() => setEditing(null)} className="btn-secondary text-sm">
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
