import React, { useCallback, useEffect, useState } from 'react';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import {
  MagnifyingGlassIcon, CpuChipIcon, TrashIcon, XMarkIcon,
  ArrowUpTrayIcon, PhotoIcon, AcademicCapIcon, UserGroupIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceEmpty, WorkspaceError } from '../common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';

/**
 * Phase 3 — Consolidated Roster (Students & Courses), Read-Only OrgNode Filter,
 * and Bulk CSV + Photo ZIP Enrollment Drawer inside /academics.
 */
export default function RosterBulkPanel({ orgFilter = {}, onDataChanged, initialSubView = 'students' }) {
  const { user } = useSelector((s) => s.auth);
  const canTrain = hasPermission(user, 'can_manage_compliance');
  const canManage = hasPermission(user, 'can_manage_staff');

  const [subView, setSubView] = useState(initialSubView === 'courses' ? 'courses' : 'students');

  // Read-only OrgNode filters
  const [departments, setDepartments] = useState([]);
  const [levels, setLevels] = useState([]);
  const [selectedDept, setSelectedDept] = useState(orgFilter.department_id || '');
  const [selectedLevel, setSelectedLevel] = useState(orgFilter.level_id || '');

  // Students state
  const [students, setStudents] = useState([]);
  const [loadingStudents, setLoadingStudents] = useState(true);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [training, setTraining] = useState({});
  const [error, setError] = useState(null);
  const [showStudentForm, setShowStudentForm] = useState(false);
  const [savingStudent, setSavingStudent] = useState(false);
  const [creatingLogin, setCreatingLogin] = useState(null);
  const [credential, setCredential] = useState(null);
  const [studentForm, setStudentForm] = useState({
    student_id: '', first_name: '', last_name: '', email: '', phone: '', department: '', level: '',
  });
  const [editTarget, setEditTarget] = useState(null);
  const [editForm, setEditForm] = useState({
    student_id: '', first_name: '', last_name: '', email: '', phone: '', department: '', level: '',
  });
  const [savingEdit, setSavingEdit] = useState(false);

  // Erase modal
  const [eraseTarget, setEraseTarget] = useState(null);
  const [eraseStep, setEraseStep] = useState(1);
  const [eraseReason, setEraseReason] = useState('');
  const [eraseAck, setEraseAck] = useState(false);
  const [erasing, setErasing] = useState(false);
  const [eraseResult, setEraseResult] = useState(null);

  // Courses state
  const [courses, setCourses] = useState([]);
  const [loadingCourses, setLoadingCourses] = useState(false);
  const [showCourseForm, setShowCourseForm] = useState(false);
  const [savingCourse, setSavingCourse] = useState(false);
  const [courseForm, setCourseForm] = useState({
    course_code: '', course_title: '', credits: 3, department: '', level: '',
  });

  // Bulk ZIP drawer state
  const [showBulkDrawer, setShowBulkDrawer] = useState(false);
  const [bulkCsv, setBulkCsv] = useState(null);
  const [bulkZip, setBulkZip] = useState(null);
  const [uploadingBulk, setUploadingBulk] = useState(false);
  const [bulkJobs, setBulkJobs] = useState([]);
  const [loadingBulkJobs, setLoadingBulkJobs] = useState(false);

  // Per-course student registration drawer state
  const [registerTarget, setRegisterTarget] = useState(null);
  const [registerStudents, setRegisterStudents] = useState([]);
  const [loadingRegisterStudents, setLoadingRegisterStudents] = useState(false);
  const [registerSelected, setRegisterSelected] = useState([]);
  const [registering, setRegistering] = useState(false);
  const [registerSemester, setRegisterSemester] = useState('First');
  const [registerYear, setRegisterYear] = useState(() => {
    const y = new Date().getFullYear();
    return `${y}/${y + 1}`;
  });

  // Individual enrollment drawer state (photos + consent + train)
  const [enrollTarget, setEnrollTarget] = useState(null);
  const [enrollDetail, setEnrollDetail] = useState(null);
  const [enrollConsent, setEnrollConsent] = useState(null);
  const [loadingEnroll, setLoadingEnroll] = useState(false);
  const [enrollFiles, setEnrollFiles] = useState([]);
  const [uploadingPhotos, setUploadingPhotos] = useState(false);
  const [consentBusy, setConsentBusy] = useState(false);

  useEffect(() => {
    setSelectedDept(orgFilter.department_id || '');
    setSelectedLevel(orgFilter.level_id || '');
  }, [orgFilter.department_id, orgFilter.level_id]);

  useEffect(() => {
    Promise.all([
      api.get('/institutions/departments/').catch(() => ({ data: { data: { results: [] } } })),
      api.get('/institutions/levels/').catch(() => ({ data: { data: { results: [] } } })),
    ]).then(([dRes, lRes]) => {
      setDepartments(dRes.data?.data?.results || dRes.data?.results || []);
      setLevels(lRes.data?.data?.results || lRes.data?.results || []);
    });
  }, []);

  const fetchStudents = useCallback((q = '', p = 1, dept = selectedDept, lvl = selectedLevel) => {
    setLoadingStudents(true);
    const params = { search: q, page: p };
    if (dept) params.department = dept;
    if (lvl) params.level = lvl;
    api.get('/students/', { params })
      .then((r) => {
        const d = r.data?.data || r.data || {};
        setStudents(d.results || []);
        setTotalPages(d.total_pages || 1);
        setError(null);
      })
      .catch((err) => setError(extractApiErrorSync(err, 'Failed to load students')))
      .finally(() => setLoadingStudents(false));
  }, [selectedDept, selectedLevel]);

  const fetchCourses = useCallback((dept = selectedDept, lvl = selectedLevel) => {
    setLoadingCourses(true);
    const params = {};
    if (dept) params.department = dept;
    if (lvl) params.level = lvl;
    api.get('/courses/', { params })
      .then((r) => setCourses(r.data?.data?.results || r.data?.results || []))
      .catch((err) => setError(extractApiErrorSync(err, 'Failed to load courses')))
      .finally(() => setLoadingCourses(false));
  }, [selectedDept, selectedLevel]);

  const fetchBulkJobs = useCallback(() => {
    setLoadingBulkJobs(true);
    api.get('/embeddings/bulk-enroll/jobs/')
      .then((r) => setBulkJobs(r.data?.data?.results || (Array.isArray(r.data?.data) ? r.data.data : [])))
      .catch(() => {})
      .finally(() => setLoadingBulkJobs(false));
  }, []);

  useEffect(() => {
    if (subView === 'students') fetchStudents(search, page, selectedDept, selectedLevel);
    else fetchCourses(selectedDept, selectedLevel);
  }, [subView, search, page, selectedDept, selectedLevel, fetchStudents, fetchCourses]);

  const openRegisterDrawer = (course) => {
    setRegisterTarget(course);
    setRegisterSelected([]);
    setLoadingRegisterStudents(true);
    // Unfiltered roster (first 100) so no student hides behind list filters.
    api.get('/students/', { params: { page_size: 100 } })
      .then((r) => setRegisterStudents(r.data?.data?.results || r.data?.results || []))
      .catch((err) => toast.error(extractApiErrorSync(err, 'Failed to load students')))
      .finally(() => setLoadingRegisterStudents(false));
  };

  const toggleRegisterStudent = (id) => {
    setRegisterSelected((prev) => (prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id]));
  };

  const handleRegisterStudents = async () => {
    if (!registerTarget || registerSelected.length === 0) {
      toast.error('Select at least one student.');
      return;
    }
    setRegistering(true);
    try {
      const r = await api.post(`/courses/${registerTarget.id}/register/`, {
        student_ids: registerSelected,
        semester: registerSemester.trim() || 'First',
        academic_year: registerYear.trim(),
      });
      const d = r.data?.data || r.data || {};
      const created = d.created?.length ?? registerSelected.length;
      toast.success(`Registered ${created} student(s) to ${registerTarget.course_code}.`);
      setRegisterTarget(null);
      fetchCourses(selectedDept, selectedLevel);
      if (onDataChanged) onDataChanged();
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not register students'));
    } finally {
      setRegistering(false);
    }
  };

  const refreshEnrollDrawer = async (studentId) => {
    try {
      const [detailRes, consentRes] = await Promise.all([
        api.get(`/students/${studentId}/`),
        api.get(`/embeddings/consent/${studentId}/`).catch(() => null),
      ]);
      setEnrollDetail(detailRes.data?.data || detailRes.data || null);
      setEnrollConsent(consentRes ? (consentRes.data?.data || consentRes.data || null) : null);
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Failed to load enrollment state'));
    }
  };

  const openEnrollDrawer = async (student) => {
    setEnrollTarget(student);
    setEnrollDetail(null);
    setEnrollConsent(null);
    setEnrollFiles([]);
    setLoadingEnroll(true);
    await refreshEnrollDrawer(student.id);
    setLoadingEnroll(false);
  };

  const handleConsentAction = async (action) => {
    if (!enrollTarget) return;
    setConsentBusy(true);
    try {
      await api.post(`/embeddings/consent/${enrollTarget.id}/`, { action });
      toast.success(action === 'grant' ? 'Biometric consent granted.' : 'Biometric consent withdrawn.');
      await refreshEnrollDrawer(enrollTarget.id);
      fetchStudents(search, page);
      onDataChanged?.();
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Could not update consent'));
    } finally {
      setConsentBusy(false);
    }
  };

  const handlePhotoUpload = async () => {
    if (!enrollTarget || enrollFiles.length === 0) {
      toast.error('Choose at least one photo.');
      return;
    }
    setUploadingPhotos(true);
    try {
      const fd = new FormData();
      enrollFiles.forEach((f) => fd.append('photos', f));
      fd.append('photo_source', 'manual_upload');
      await api.post(`/students/${enrollTarget.id}/photos/`, fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      toast.success(`Uploaded ${enrollFiles.length} photo(s). Training started.`);
      setEnrollFiles([]);
      await refreshEnrollDrawer(enrollTarget.id);
      fetchStudents(search, page);
      onDataChanged?.();
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Photo upload failed'));
    } finally {
      setUploadingPhotos(false);
    }
  };

  const handleCreateStudent = async (e) => {
    e.preventDefault();
    setSavingStudent(true);
    try {
      const payload = {
        student_id: studentForm.student_id.trim(),
        first_name: studentForm.first_name.trim(),
        last_name: studentForm.last_name.trim(),
        email: studentForm.email.trim(),
        phone: studentForm.phone.trim(),
      };
      if (studentForm.department) payload.department = studentForm.department;
      if (studentForm.level) payload.level = studentForm.level;
      await api.post('/students/', payload);
      toast.success(`Student ${payload.student_id} created`);
      setStudentForm({ student_id: '', first_name: '', last_name: '', email: '', phone: '', department: '', level: '' });
      setShowStudentForm(false);
      setPage(1);
      fetchStudents(search, 1);
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not create student'));
    } finally {
      setSavingStudent(false);
    }
  };

  const openEditStudent = async (s) => {
    // The list serializer omits names/phone, so load the full record first.
    try {
      const r = await api.get(`/students/${s.id}/`);
      const d = r.data?.data || s;
      setEditTarget(d.id ? d : s);
      setEditForm({
        student_id: d.student_id || '',
        first_name: d.first_name || '',
        last_name: d.last_name || '',
        email: d.email || '',
        phone: d.phone || '',
        department: d.department || '',
        level: d.level || '',
      });
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not load student'));
    }
  };

  const handleUpdateStudent = async (e) => {
    e.preventDefault();
    if (!editTarget) return;
    setSavingEdit(true);
    try {
      const payload = {
        student_id: editForm.student_id.trim(),
        first_name: editForm.first_name.trim(),
        last_name: editForm.last_name.trim(),
        email: editForm.email.trim(),
        phone: editForm.phone.trim(),
      };
      if (editForm.department) payload.department = editForm.department;
      if (editForm.level) payload.level = editForm.level;
      await api.patch(`/students/${editTarget.id}/`, payload);
      toast.success(`Student ${payload.student_id} updated`);
      setEditTarget(null);
      fetchStudents(search, page);
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not update student'));
    } finally {
      setSavingEdit(false);
    }
  };

  const handleCreateCourse = async (e) => {
    e.preventDefault();
    setSavingCourse(true);
    try {
      const payload = {
        course_code: courseForm.course_code.trim().toUpperCase(),
        course_title: courseForm.course_title.trim(),
        credits: Number(courseForm.credits) || 3,
      };
      if (courseForm.department) payload.department = courseForm.department;
      if (courseForm.level) payload.level = courseForm.level;
      await api.post('/courses/', payload);
      toast.success(`Course ${payload.course_code} created`);
      setCourseForm({ course_code: '', course_title: '', credits: 3, department: '', level: '' });
      setShowCourseForm(false);
      fetchCourses();
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not create course'));
    } finally {
      setSavingCourse(false);
    }
  };

  const handleCreateLogin = async (s) => {
    setCreatingLogin(s.id);
    try {
      const r = await api.post(`/students/${s.id}/create-account/`);
      const d = r.data?.data || {};
      setCredential({ name: s.full_name, email: d.email, password: d.temporary_password, created: d.created });
      toast.success(d.created ? `Login created for ${s.full_name}` : `Password reset for ${s.full_name}`);
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not create login'));
    } finally {
      setCreatingLogin(null);
    }
  };

  const handleTrainEmbedding = async (studentId, name) => {
    setTraining((prev) => ({ ...prev, [studentId]: true }));
    try {
      await api.post(`/embeddings/train/${studentId}/`);
      toast.success(`Embedding training queued for ${name}`);
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Failed to queue training'));
    } finally {
      setTraining((prev) => ({ ...prev, [studentId]: false }));
    }
  };

  const handleTrainAll = async () => {
    try {
      await api.post('/embeddings/train/');
      toast.success('Training queued for all consenting students');
      fetchStudents(search, page);
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Failed to queue training'));
    }
  };

  const handleBulkUpload = async (e) => {
    e.preventDefault();
    if (!bulkCsv || !bulkZip) {
      toast.error('Select both a students CSV and a photos ZIP archive');
      return;
    }
    setUploadingBulk(true);
    try {
      const fd = new FormData();
      fd.append('students_csv', bulkCsv);
      fd.append('photos_zip', bulkZip);
      const r = await api.post('/embeddings/bulk-enroll/', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      const d = r.data?.data || r.data || {};
      toast.success(`Bulk ZIP enrollment queued (${d.students_in_csv || 0} students)`);
      setBulkCsv(null);
      setBulkZip(null);
      fetchBulkJobs();
      fetchStudents(search, page);
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Bulk ZIP upload failed'));
    } finally {
      setUploadingBulk(false);
    }
  };

  const handleErase = async () => {
    if (!eraseTarget) return;
    setErasing(true);
    try {
      const r = await api.post(`/embeddings/students/${eraseTarget.id}/erase/`, { reason: eraseReason.trim() });
      setEraseResult(r.data?.data || {});
      toast.success('Biometric data erased');
      fetchStudents(search, page);
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not erase biometric data'));
    } finally {
      setErasing(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="roster-bulk-panel">
      {/* Toolbar: sub-views, read-only OrgNode filters, Bulk ZIP drawer */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setSubView('students')}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium flex items-center gap-1.5 ${
              subView === 'students' ? 'bg-primary-600 text-white' : 'bg-slate-800 text-slate-300 hover:text-white'
            }`}
          >
            <UserGroupIcon className="w-4 h-4" /> Students
          </button>
          <button
            type="button"
            onClick={() => setSubView('courses')}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium flex items-center gap-1.5 ${
              subView === 'courses' ? 'bg-primary-600 text-white' : 'bg-slate-800 text-slate-300 hover:text-white'
            }`}
          >
            <AcademicCapIcon className="w-4 h-4" /> Courses
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by department"
            className="input text-xs py-1.5 w-40"
            value={selectedDept}
            onChange={(e) => { setSelectedDept(e.target.value); setPage(1); }}
          >
            <option value="">All departments (OrgNode)</option>
            {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
          <select
            aria-label="Filter by academic level"
            className="input text-xs py-1.5 w-36"
            value={selectedLevel}
            onChange={(e) => { setSelectedLevel(e.target.value); setPage(1); }}
          >
            <option value="">All levels</option>
            {levels.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
          {canManage && (
            <button
              type="button"
              onClick={() => {
                setShowBulkDrawer(true);
                fetchBulkJobs();
              }}
              className="btn-secondary text-sm flex items-center gap-1.5"
              data-testid="open-bulk-zip-drawer-btn"
            >
              <ArrowUpTrayIcon className="w-4 h-4" /> Bulk ZIP Upload
            </button>
          )}
          {canManage && (
            <button
              type="button"
              onClick={() => subView === 'students' ? setShowStudentForm((v) => !v) : setShowCourseForm((v) => !v)}
              className="btn-primary text-sm"
            >
              {subView === 'students'
                ? (showStudentForm ? 'Cancel' : '+ New Student')
                : (showCourseForm ? 'Cancel' : '+ New Course')}
            </button>
          )}
        </div>
      </div>

      <WorkspaceError message={error} />

      {credential && (
        <div className="card border border-primary-500/40 space-y-2">
          <div className="flex items-start justify-between gap-3">
            <h3 className="font-semibold text-white">
              Student login {credential.created ? 'created' : 'password reset'} — {credential.name}
            </h3>
            <button type="button" onClick={() => setCredential(null)} className="text-xs text-slate-400 hover:text-white">
              Dismiss
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
            <div><span className="block text-xs text-slate-500">Email</span><span className="font-mono text-white">{credential.email}</span></div>
            <div><span className="block text-xs text-slate-500">Temporary password</span><span className="font-mono text-primary-300">{credential.password || '(supplied manually)'}</span></div>
          </div>
        </div>
      )}

      {/* Students View */}
      {subView === 'students' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[220px]">
              <MagnifyingGlassIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-slate-400" />
              <input
                className="input pl-10"
                placeholder="Search by name, ID, or email..."
                value={search}
                onChange={(e) => { setSearch(e.target.value); setPage(1); }}
              />
            </div>
            {canTrain && (
              <button type="button" onClick={handleTrainAll} className="btn-secondary flex items-center gap-2 text-sm">
                <CpuChipIcon className="w-4 h-4" /> Train All Embeddings
              </button>
            )}
          </div>

          {showStudentForm && canManage && (
            <form onSubmit={handleCreateStudent} className="card space-y-4">
              <h3 className="font-semibold text-white">Add a student (Person)</h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {[
                  { key: 'student_id', label: 'Student ID / Matric', required: true },
                  { key: 'first_name', label: 'First name', required: true },
                  { key: 'last_name', label: 'Last name', required: true },
                  { key: 'email', label: 'Email', type: 'email' },
                  { key: 'phone', label: 'Phone', type: 'tel' },
                ].map(({ key, label, required, type }) => (
                  <div key={key}>
                    <label className="block text-xs text-slate-400 mb-1" htmlFor={`stu-${key}`}>{label}</label>
                    <input
                      id={`stu-${key}`}
                      type={type || 'text'}
                      required={!!required}
                      value={studentForm[key]}
                      onChange={(e) => setStudentForm((prev) => ({ ...prev, [key]: e.target.value }))}
                      className="input text-sm"
                    />
                  </div>
                ))}
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="stu-dept">Department</label>
                  <select
                    id="stu-dept"
                    className="input text-sm"
                    value={studentForm.department}
                    onChange={(e) => setStudentForm((prev) => ({ ...prev, department: e.target.value }))}
                  >
                    <option value="">— None —</option>
                    {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select>
                </div>
              </div>
              <div className="flex gap-3">
                <button type="submit" disabled={savingStudent} className="btn-primary text-sm">
                  {savingStudent ? 'Creating...' : 'Create student'}
                </button>
                <button type="button" onClick={() => setShowStudentForm(false)} className="btn-secondary text-sm">Cancel</button>
              </div>
            </form>
          )}

          {editTarget && canManage && (
            <form onSubmit={handleUpdateStudent} className="card space-y-4" data-testid="edit-student-form">
              <h3 className="font-semibold text-white">
                Edit student — {editTarget.full_name || editTarget.student_id}
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {[
                  { key: 'student_id', label: 'Student ID / Matric', required: true },
                  { key: 'first_name', label: 'First name', required: true },
                  { key: 'last_name', label: 'Last name', required: true },
                  { key: 'email', label: 'Email', type: 'email' },
                  { key: 'phone', label: 'Phone', type: 'tel' },
                ].map(({ key, label, required, type }) => (
                  <div key={key}>
                    <label className="block text-xs text-slate-400 mb-1" htmlFor={`edit-${key}`}>{label}</label>
                    <input
                      id={`edit-${key}`}
                      type={type || 'text'}
                      required={!!required}
                      value={editForm[key]}
                      onChange={(e) => setEditForm((prev) => ({ ...prev, [key]: e.target.value }))}
                      className="input text-sm"
                    />
                  </div>
                ))}
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="edit-dept">Department</label>
                  <select
                    id="edit-dept"
                    className="input text-sm"
                    value={editForm.department}
                    onChange={(e) => setEditForm((prev) => ({ ...prev, department: e.target.value }))}
                  >
                    <option value="">— None —</option>
                    {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="edit-level">Level</label>
                  <select
                    id="edit-level"
                    className="input text-sm"
                    value={editForm.level}
                    onChange={(e) => setEditForm((prev) => ({ ...prev, level: e.target.value }))}
                  >
                    <option value="">— None —</option>
                    {levels.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
                  </select>
                </div>
              </div>
              <div className="flex gap-3">
                <button type="submit" disabled={savingEdit} className="btn-primary text-sm">
                  {savingEdit ? 'Saving...' : 'Save changes'}
                </button>
                <button type="button" onClick={() => setEditTarget(null)} className="btn-secondary text-sm">Cancel</button>
              </div>
            </form>
          )}

          <div className="card p-0 overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-800">
                    {['Student ID', 'Name', 'Email', 'Department', 'Year', 'Embedding', 'Actions'].map((h) => (
                      <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {loadingStudents ? (
                    <tr><td colSpan={7} className="py-12"><LoadingSpinner /></td></tr>
                  ) : students.length === 0 ? (
                    <tr><td colSpan={7} className="text-center py-10 text-slate-500">No students found</td></tr>
                  ) : students.map((s) => (
                    <tr key={s.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                      <td className="px-4 py-3 font-mono text-slate-300">{s.student_id}</td>
                      <td className="px-4 py-3 text-white font-medium">{s.full_name}</td>
                      <td className="px-4 py-3 text-slate-400">
                        {s.email || (
                          <span className="text-amber-400/80" title="Add an email (Edit) to enable student login">
                            — no email —
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-slate-400">{s.department_name || s.department || '—'}</td>
                      <td className="px-4 py-3 text-slate-400">{s.level_name || s.level || '—'}</td>
                      <td className="px-4 py-3">
                        {s.embedding_trained ? <span className="badge-success">Trained</span> : <span className="badge-danger">Not trained</span>}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-3">
                          {canTrain && (
                            <button
                              type="button"
                              onClick={() => openEnrollDrawer(s)}
                              className="text-xs text-primary-400 hover:text-primary-300 font-semibold"
                              data-testid={`enroll-student-${s.id}`}
                            >
                              Enroll
                            </button>
                          )}
                          {canTrain && (
                            <button
                              type="button"
                              onClick={() => handleTrainEmbedding(s.id, s.full_name)}
                              disabled={training[s.id]}
                              className="text-xs text-primary-400 hover:text-primary-300 disabled:opacity-50"
                            >
                              {training[s.id] ? 'Queuing...' : 'Retrain'}
                            </button>
                          )}
                          {canManage && (
                            <button
                              type="button"
                              onClick={() => openEditStudent(s)}
                              className="text-xs text-primary-400 hover:text-primary-300 font-semibold"
                              data-testid={`edit-student-${s.id}`}
                            >
                              Edit
                            </button>
                          )}
                          {canManage && (
                            <button
                              type="button"
                              onClick={() => handleCreateLogin(s)}
                              disabled={creatingLogin === s.id}
                              className="text-xs text-primary-400 hover:text-primary-300 disabled:opacity-50"
                            >
                              {creatingLogin === s.id ? 'Creating...' : 'Create login'}
                            </button>
                          )}
                          {canTrain && (
                            <button
                              type="button"
                              onClick={() => { setEraseTarget(s); setEraseStep(1); setEraseReason(''); setEraseAck(false); setEraseResult(null); }}
                              className="text-xs text-red-400 hover:text-red-300 flex items-center gap-1"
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
                <button disabled={page === 1} onClick={() => setPage((p) => p - 1)} className="btn-secondary text-xs disabled:opacity-40">Previous</button>
                <span className="text-slate-400 text-sm">Page {page} of {totalPages}</span>
                <button disabled={page === totalPages} onClick={() => setPage((p) => p + 1)} className="btn-secondary text-xs disabled:opacity-40">Next</button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Courses View */}
      {subView === 'courses' && (
        <div className="space-y-4">
          {showCourseForm && canManage && (
            <form onSubmit={handleCreateCourse} className="card space-y-4">
              <h3 className="font-semibold text-white">Add a course</h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="crs-code">Course code</label>
                  <input id="crs-code" required className="input text-sm" placeholder="CS101"
                    value={courseForm.course_code}
                    onChange={(e) => setCourseForm((p) => ({ ...p, course_code: e.target.value }))} />
                </div>
                <div className="lg:col-span-2">
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="crs-title">Title</label>
                  <input id="crs-title" required className="input text-sm" placeholder="Introduction to Computing"
                    value={courseForm.course_title}
                    onChange={(e) => setCourseForm((p) => ({ ...p, course_title: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="crs-credits">Credits</label>
                  <input id="crs-credits" type="number" min="1" max="12" className="input text-sm"
                    value={courseForm.credits}
                    onChange={(e) => setCourseForm((p) => ({ ...p, credits: Number(e.target.value) || 3 }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="crs-dept">Department</label>
                  <select id="crs-dept" className="input text-sm" value={courseForm.department}
                    onChange={(e) => setCourseForm((p) => ({ ...p, department: e.target.value }))}>
                    <option value="">— None —</option>
                    {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select>
                </div>
              </div>
              <div className="flex gap-3">
                <button type="submit" disabled={savingCourse} className="btn-primary text-sm">
                  {savingCourse ? 'Creating...' : 'Create course'}
                </button>
                <button type="button" onClick={() => setShowCourseForm(false)} className="btn-secondary text-sm">Cancel</button>
              </div>
            </form>
          )}

          {loadingCourses ? (
            <LoadingSpinner className="h-40" />
          ) : courses.length === 0 ? (
            <WorkspaceEmpty title="No courses found" />
          ) : (
            <div className="card p-0 overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-slate-800">
                      {['Code', 'Title', 'Department', 'Credits', 'Registered', 'Status', 'Actions'].map((h) => (
                        <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {courses.map((c) => (
                      <tr key={c.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                        <td className="px-4 py-3 font-mono text-white">{c.course_code}</td>
                        <td className="px-4 py-3 text-slate-300">{c.course_title}</td>
                        <td className="px-4 py-3 text-slate-400">{c.department_name || c.department || '—'}</td>
                        <td className="px-4 py-3 text-slate-400">{c.credits}</td>
                        <td className="px-4 py-3 text-slate-300">{c.registered_count ?? 0}</td>
                        <td className="px-4 py-3">
                          {c.is_active ? <span className="badge-success">Active</span> : <span className="badge-danger">Inactive</span>}
                        </td>
                        <td className="px-4 py-3">
                          {canManage && (
                            <button
                              type="button"
                              onClick={() => openRegisterDrawer(c)}
                              className="btn-secondary text-xs"
                              data-testid={`register-course-${c.id}`}
                            >
                              Register
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Individual enrollment drawer (photos + consent + train) */}
      {enrollTarget && (
        <div
          className="fixed inset-0 z-[60] flex justify-end bg-black/60"
          onClick={() => setEnrollTarget(null)}
          role="dialog"
          aria-modal="true"
          aria-labelledby="enroll-drawer-title"
        >
          <div
            className="w-full max-w-xl bg-slate-900 border-l border-slate-700 h-full overflow-y-auto p-6 space-y-5"
            onClick={(e) => e.stopPropagation()}
            data-testid="enroll-drawer"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 id="enroll-drawer-title" className="text-lg font-semibold text-white flex items-center gap-2">
                  <PhotoIcon className="w-5 h-5 text-primary-400" />
                  Enroll {enrollTarget.full_name || enrollTarget.student_id}
                </h3>
                <p className="text-xs text-slate-400 mt-1">
                  1) Grant consent · 2) Upload face photos (training starts automatically) · 3) Verify Trained badge.
                </p>
              </div>
              <button type="button" onClick={() => setEnrollTarget(null)} className="text-slate-400 hover:text-white" aria-label="Close enrollment drawer">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            {loadingEnroll ? (
              <LoadingSpinner className="h-24" />
            ) : (
              <>
                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 space-y-2.5">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <p className="text-sm font-medium text-white">Step 1 — Biometric consent</p>
                    {String(enrollConsent?.consent_state || '').toLowerCase() === 'granted' ? (
                      <span className="badge-success" data-testid="enroll-consent-badge">Granted</span>
                    ) : (
                      <span className="badge-warning" data-testid="enroll-consent-badge">
                        {enrollConsent?.consent_state || 'Not granted'}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleConsentAction('grant')}
                      disabled={consentBusy}
                      className="btn-primary text-sm"
                      data-testid="enroll-grant-consent-btn"
                    >
                      {consentBusy ? 'Saving...' : 'Grant consent'}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleConsentAction('withdraw')}
                      disabled={consentBusy}
                      className="btn-secondary text-sm"
                      data-testid="enroll-withdraw-consent-btn"
                    >
                      Withdraw
                    </button>
                  </div>
                </div>

                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 space-y-2.5">
                  <p className="text-sm font-medium text-white">Step 2 — Face photos</p>
                  {(enrollDetail?.photos || []).length > 0 ? (
                    <ul className="text-xs text-slate-300 space-y-1">
                      {(enrollDetail.photos || []).map((p) => (
                        <li key={p.id} className="flex items-center justify-between gap-2 px-2 py-1 rounded bg-slate-900">
                          <span className="font-mono">{String(p.photo || '').split('/').pop() || p.id}</span>
                          <span className="text-slate-500">
                            {p.photo_source || 'upload'}
                            {p.quality_score != null ? ` · quality ${Number(p.quality_score).toFixed(2)}` : ''}
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-slate-500">No photos yet. Upload 1–3 clear front-facing photos (JPG/PNG).</p>
                  )}
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/jpg"
                    multiple
                    onChange={(e) => setEnrollFiles(Array.from(e.target.files || []))}
                    className="input text-xs"
                    data-testid="enroll-photo-input"
                  />
                  <button
                    type="button"
                    onClick={handlePhotoUpload}
                    disabled={uploadingPhotos || enrollFiles.length === 0}
                    className="btn-primary text-sm"
                    data-testid="enroll-upload-btn"
                  >
                    {uploadingPhotos ? 'Uploading & training...' : `Upload ${enrollFiles.length} photo(s)`}
                  </button>
                  <p className="text-xs text-slate-500">
                    First upload also downloads the recognition model — allow several minutes, then check the badge below.
                  </p>
                </div>

                <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 flex items-center justify-between gap-2 flex-wrap">
                  <div>
                    <p className="text-sm font-medium text-white">Step 3 — Face template</p>
                    <p className="text-xs text-slate-500 mt-0.5">
                      {enrollDetail?.embedding_trained
                        ? 'Template ready — this student can be recognized.'
                        : 'No template yet — upload photos (auto-trains) or retrain.'}
                    </p>
                  </div>
                  {enrollDetail?.embedding_trained ? (
                    <span className="badge-success" data-testid="enroll-trained-badge">Trained</span>
                  ) : (
                    <button
                      type="button"
                      onClick={async () => {
                        await handleTrainEmbedding(enrollTarget.id, enrollTarget.full_name || enrollTarget.student_id);
                        refreshEnrollDrawer(enrollTarget.id);
                      }}
                      disabled={training[enrollTarget.id]}
                      className="btn-secondary text-sm"
                      data-testid="enroll-train-btn"
                    >
                      {training[enrollTarget.id] ? 'Queuing...' : 'Train now'}
                    </button>
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {/* Per-course student registration drawer */}
      {registerTarget && (
        <div
          className="fixed inset-0 z-[60] flex justify-end bg-black/60"
          onClick={() => setRegisterTarget(null)}
          role="dialog"
          aria-modal="true"
          aria-labelledby="register-drawer-title"
        >
          <div
            className="w-full max-w-xl bg-slate-900 border-l border-slate-700 h-full overflow-y-auto p-6 space-y-5"
            onClick={(e) => e.stopPropagation()}
            data-testid="register-drawer"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 id="register-drawer-title" className="text-lg font-semibold text-white flex items-center gap-2">
                  <UserGroupIcon className="w-5 h-5 text-primary-400" />
                  Register students to {registerTarget.course_code}
                </h3>
                <p className="text-xs text-slate-400 mt-1">{registerTarget.course_title}</p>
              </div>
              <button type="button" onClick={() => setRegisterTarget(null)} className="text-slate-400 hover:text-white" aria-label="Close registration drawer">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1" htmlFor="register-semester">Semester</label>
                <input
                  id="register-semester"
                  value={registerSemester}
                  onChange={(e) => setRegisterSemester(e.target.value)}
                  className="input text-sm w-full"
                  data-testid="register-semester"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1" htmlFor="register-year">Academic year</label>
                <input
                  id="register-year"
                  value={registerYear}
                  onChange={(e) => setRegisterYear(e.target.value)}
                  className="input text-sm w-full"
                  data-testid="register-year"
                />
              </div>
            </div>

            {loadingRegisterStudents ? (
              <LoadingSpinner className="h-24" />
            ) : registerStudents.length === 0 ? (
              <p className="text-sm text-slate-500 py-4 text-center">No students found. Create students first.</p>
            ) : (
              <div className="space-y-1.5 max-h-96 overflow-y-auto rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                {registerStudents.map((s) => (
                  <label
                    key={s.id}
                    className="flex items-center gap-3 px-2 py-1.5 rounded hover:bg-slate-900 cursor-pointer"
                  >
                    <input
                      type="checkbox"
                      checked={registerSelected.includes(s.id)}
                      onChange={() => toggleRegisterStudent(s.id)}
                      className="w-4 h-4"
                      data-testid={`register-student-${s.id}`}
                    />
                    <span className="text-sm text-white font-mono">{s.student_id}</span>
                    <span className="text-sm text-slate-300">
                      {s.full_name || `${s.first_name || ''} ${s.last_name || ''}`.trim()}
                    </span>
                  </label>
                ))}
              </div>
            )}

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleRegisterStudents}
                disabled={registering || registerSelected.length === 0}
                className="btn-primary text-sm"
                data-testid="register-submit-btn"
              >
                {registering ? 'Registering...' : `Register ${registerSelected.length} student(s)`}
              </button>
              <button type="button" onClick={() => setRegisterTarget(null)} className="btn-secondary text-sm">Cancel</button>
            </div>
          </div>
        </div>
      )}

      {/* Bulk CSV + Photo ZIP Drawer */}
      {showBulkDrawer && (
        <div
          className="fixed inset-0 z-[60] flex justify-end bg-black/60"
          onClick={() => setShowBulkDrawer(false)}
          role="dialog"
          aria-modal="true"
          aria-labelledby="bulk-zip-drawer-title"
        >
          <div
            className="w-full max-w-xl bg-slate-900 border-l border-slate-700 h-full overflow-y-auto p-6 space-y-5"
            onClick={(e) => e.stopPropagation()}
            data-testid="bulk-zip-drawer"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 id="bulk-zip-drawer-title" className="text-lg font-semibold text-white flex items-center gap-2">
                  <PhotoIcon className="w-5 h-5 text-primary-400" /> Bulk Roster CSV &amp; Photo ZIP
                </h3>
                <p className="text-xs text-slate-400 mt-1">
                  Upload a student roster CSV alongside a ZIP archive of face photos keyed by student ID.
                </p>
              </div>
              <button type="button" onClick={() => setShowBulkDrawer(false)} className="text-slate-400 hover:text-white" aria-label="Close Bulk ZIP drawer">
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleBulkUpload} className="space-y-4 rounded-lg border border-slate-800 bg-slate-950/60 p-4">
              <div>
                <label className="block text-xs text-slate-400 mb-1" htmlFor="bulk-csv-input">Students CSV file</label>
                <input
                  id="bulk-csv-input"
                  type="file"
                  accept=".csv,text/csv"
                  onChange={(e) => setBulkCsv(e.target.files?.[0] || null)}
                  className="input text-xs"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1" htmlFor="bulk-zip-input">Face photos ZIP archive</label>
                <input
                  id="bulk-zip-input"
                  type="file"
                  accept=".zip,application/zip"
                  onChange={(e) => setBulkZip(e.target.files?.[0] || null)}
                  className="input text-xs"
                />
              </div>
              <button type="submit" disabled={uploadingBulk} className="btn-primary text-sm flex items-center gap-2">
                <ArrowUpTrayIcon className="w-4 h-4" />
                {uploadingBulk ? 'Uploading & Queuing...' : 'Start Bulk ZIP Enrollment'}
              </button>
            </form>

            <div className="space-y-3">
              <h4 className="text-sm font-semibold text-white">Recent Bulk Enrollment Jobs</h4>
              {loadingBulkJobs ? (
                <LoadingSpinner className="h-24" />
              ) : bulkJobs.length === 0 ? (
                <p className="text-xs text-slate-500">No bulk enrollment jobs recorded yet.</p>
              ) : (
                <div className="space-y-2">
                  {bulkJobs.map((job) => (
                    <div key={job.id} className="rounded-lg border border-slate-800 bg-slate-950/50 p-3 text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-white truncate">{job.csv_filename}</span>
                        <span className={job.status === 'completed' ? 'badge-success' : job.status === 'failed' ? 'badge-danger' : 'badge-warning'}>
                          {job.status}
                        </span>
                      </div>
                      <p className="text-slate-400">
                        Students: {job.students_total} · Created: {job.students_created} · Photos matched: {job.photos_matched} · Trained: {job.embeddings_trained} · Failed: {job.failures_count}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Two-step biometric erasure modal */}
      {eraseTarget && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4"
          onClick={() => { if (!erasing) setEraseTarget(null); }}
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-xl p-6 space-y-4" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-lg font-semibold text-white flex items-center gap-2">
              <TrashIcon className="w-5 h-5 text-red-400" /> Erase biometric data
            </h3>
            {eraseResult ? (
              <div className="space-y-3 text-sm">
                <p className="text-white">Biometric data erased for {eraseTarget.full_name}.</p>
                <p className="text-xs font-mono text-primary-300">Receipt: {eraseResult.receipt_number || '—'}</p>
                <button type="button" onClick={() => setEraseTarget(null)} className="btn-primary text-sm">Done</button>
              </div>
            ) : eraseStep === 1 ? (
              <div className="space-y-3 text-sm">
                <p className="text-slate-300">Permanently erase templates &amp; enrollment photos for <strong className="text-white">{eraseTarget.full_name}</strong>?</p>
                <div className="flex justify-end gap-2">
                  <button type="button" onClick={() => setEraseTarget(null)} className="btn-secondary text-sm">Cancel</button>
                  <button type="button" onClick={() => setEraseStep(2)} className="btn-danger text-sm">Continue</button>
                </div>
              </div>
            ) : (
              <div className="space-y-3 text-sm">
                <textarea
                  className="input text-sm min-h-[70px]"
                  placeholder="Reason (stored on deletion receipt)"
                  value={eraseReason}
                  onChange={(e) => setEraseReason(e.target.value)}
                />
                <label className="flex items-start gap-2 text-xs text-slate-300">
                  <input type="checkbox" checked={eraseAck} onChange={(e) => setEraseAck(e.target.checked)} className="mt-0.5" />
                  <span>I understand this permanently deletes biometric templates and photos.</span>
                </label>
                <div className="flex justify-end gap-2">
                  <button type="button" onClick={() => setEraseStep(1)} disabled={erasing} className="btn-secondary text-sm">Back</button>
                  <button type="button" onClick={handleErase} disabled={!eraseAck || erasing} className="btn-danger text-sm">
                    {erasing ? 'Erasing...' : 'Erase permanently'}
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
