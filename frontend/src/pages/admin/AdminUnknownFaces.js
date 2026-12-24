import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  ExclamationTriangleIcon, CheckCircleIcon, XCircleIcon, UserPlusIcon,
  ArrowPathIcon, MagnifyingGlassIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

const FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'unreviewed', label: 'Unreviewed' },
  { key: 'confirmed', label: 'Confirmed unknown' },
  { key: 'matched', label: 'Matched' },
  { key: 'rejected', label: 'Rejected' },
];

const ACTION_BADGE = {
  confirmed: { label: 'Confirmed unknown', cls: 'badge-danger' },
  matched: { label: 'Matched', cls: 'badge-info' },
  rejected: { label: 'Rejected', cls: 'badge-warning' },
};

function errorMessage(err, fallback) {
  const data = err?.response?.data;
  if (data?.error?.message) return data.error.message;
  if (data?.student_id?.[0]) return data.student_id[0];
  if (data?.detail) return data.detail;
  return fallback;
}

export default function AdminUnknownFaces() {
  const [faces, setFaces] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [filter, setFilter] = useState('all');

  // Selected detection being reviewed
  const [selected, setSelected] = useState(null);
  const [action, setAction] = useState('confirmed');
  const [notes, setNotes] = useState('');
  const [studentQuery, setStudentQuery] = useState('');
  const [studentResults, setStudentResults] = useState([]);
  const [student, setStudent] = useState(null);
  const [searching, setSearching] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadFaces = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const params = {};
      if (filter === 'unreviewed') params.reviewed = 'false';
      else if (filter !== 'all') params.review_action = filter;
      const r = await api.get('/recognition/unknown-faces/', { params });
      setFaces(r.data.data?.results || []);
    } catch (err) {
      setLoadError(errorMessage(err, 'Failed to load unknown face reports'));
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => { loadFaces(); }, [loadFaces]);

  // Student search (debounced) for the "match to student" flow
  useEffect(() => {
    if (!selected || action !== 'matched') return undefined;
    const q = studentQuery.trim();
    if (q.length < 2) { setStudentResults([]); return undefined; }
    const timer = setTimeout(async () => {
      setSearching(true);
      try {
        const r = await api.get('/students/', { params: { search: q, page_size: 8 } });
        setStudentResults(r.data.data?.results || []);
      } catch (_) {
        setStudentResults([]);
      } finally {
        setSearching(false);
      }
    }, 300);
    return () => clearTimeout(timer);
  }, [selected, action, studentQuery]);

  const openReview = (face) => {
    setSelected(face);
    setAction(face.reviewed && face.review_action ? face.review_action : 'confirmed');
    setNotes(face.notes || '');
    setStudentQuery('');
    setStudentResults([]);
    setStudent(face.matched_student_detail || null);
  };

  const closeReview = () => {
    if (saving) return;
    setSelected(null);
  };

  const submitReview = async () => {
    if (!selected || saving) return;
    if (action === 'matched' && !student) {
      toast.error('Select a student to match this detection to');
      return;
    }
    setSaving(true);
    try {
      const payload = { action, notes };
      if (action === 'matched') payload.student_id = student.id;
      const r = await api.post(`/recognition/unknown-faces/${selected.id}/review/`, payload);
      const updated = r.data.data;
      setFaces(prev => prev.map(f => (f.id === updated.id ? updated : f)));
      toast.success(
        action === 'matched' ? `Matched to ${student.full_name || student.student_id}`
          : action === 'rejected' ? 'Marked as false positive'
            : 'Confirmed as unknown face');
      setSelected(null);
    } catch (err) {
      toast.error(errorMessage(err, 'Could not save review'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <ExclamationTriangleIcon className="w-7 h-7 text-red-400" />
            Unknown Face Reports
          </h1>
          <p className="text-slate-400 text-sm mt-1">
            Review detections that did not match a registered student. Nothing is
            assigned automatically — matching requires an explicit choice.
          </p>
        </div>
        <button onClick={loadFaces} className="btn-secondary text-sm flex items-center gap-2">
          <ArrowPathIcon className="w-4 h-4" /> Refresh
        </button>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-2">
        {FILTERS.map(f => (
          <button
            key={f.key}
            type="button"
            onClick={() => setFilter(f.key)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors
              ${filter === f.key
                ? 'bg-primary-600 text-white'
                : 'bg-slate-800 text-slate-400 hover:text-white'}`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {loadError && (
        <div className="card border border-red-500/40 text-red-300" role="alert">
          {loadError}
        </div>
      )}

      {loading ? <LoadingSpinner className="h-48" /> : faces.length === 0 ? (
        <div className="card text-center py-12 text-slate-500">No unknown face reports</div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {faces.map(face => {
            const badge = ACTION_BADGE[face.review_action];
            return (
              <div key={face.id} className="card border-red-900/30 flex flex-col">
                <div className="flex items-start justify-between mb-3">
                  {face.reviewed ? (
                    <span className={badge?.cls || 'badge-success'}>
                      {badge?.label || 'Reviewed'}
                    </span>
                  ) : (
                    <span className="badge-danger">Unreviewed</span>
                  )}
                  <span className="text-xs text-slate-400">
                    {Math.round((face.confidence_score || 0) * 100)}% conf.
                  </span>
                </div>

                {face.snapshot_url && (
                  <img
                    src={face.snapshot_url}
                    alt="Unknown face snapshot"
                    className="w-full h-36 object-cover rounded-lg bg-slate-800 mb-3"
                    onError={e => { e.target.style.display = 'none'; }}
                  />
                )}

                <p className="text-sm text-white">
                  {face.session_course || 'Session recording'}
                </p>
                <p className="text-xs text-slate-400 mt-0.5">
                  {face.session_date || ''} {new Date(face.detected_at).toLocaleString()}
                </p>

                {face.matched_student_detail && (
                  <p className="text-xs text-primary-300 mt-2">
                    Matched to: {face.matched_student_detail.full_name}{' '}
                    ({face.matched_student_detail.student_id})
                  </p>
                )}
                {face.notes && (
                  <p className="text-xs text-slate-500 mt-2 italic">{face.notes}</p>
                )}
                {face.reviewed && face.reviewed_by_name && (
                  <p className="text-xs text-slate-500 mt-1">
                    Reviewed by {face.reviewed_by_name}
                  </p>
                )}

                <div className="mt-auto pt-4">
                  <button
                    type="button"
                    onClick={() => openReview(face)}
                    className="btn-secondary text-xs w-full"
                  >
                    {face.reviewed ? 'Update review' : 'Review detection'}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Review drawer */}
      {selected && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60"
          role="dialog" aria-modal="true" aria-label="Review unknown face">
          <div className="w-full max-w-md bg-slate-900 border-l border-slate-800 h-full overflow-y-auto p-6 space-y-5">
            <div className="flex items-start justify-between">
              <div>
                <h2 className="text-lg font-semibold text-white">Review detection</h2>
                <p className="text-xs text-slate-400 mt-1">
                  {selected.session_course || 'Session recording'} ·{' '}
                  {new Date(selected.detected_at).toLocaleString()}
                </p>
              </div>
              <button type="button" onClick={closeReview}
                className="text-slate-400 hover:text-white text-sm">Close</button>
            </div>

            {selected.snapshot_url && (
              <img src={selected.snapshot_url} alt="Detection snapshot"
                className="w-full rounded-lg bg-slate-800 object-cover max-h-56" />
            )}

            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="bg-slate-800/60 rounded-lg p-3">
                <p className="text-xs text-slate-500">Confidence</p>
                <p className="text-white font-medium">
                  {Math.round((selected.confidence_score || 0) * 100)}%
                </p>
              </div>
              <div className="bg-slate-800/60 rounded-lg p-3">
                <p className="text-xs text-slate-500">Status</p>
                <p className="text-white font-medium">
                  {selected.reviewed
                    ? (ACTION_BADGE[selected.review_action]?.label || 'Reviewed')
                    : 'Unreviewed'}
                </p>
              </div>
            </div>

            <div>
              <p className="label">Outcome</p>
              <div className="space-y-2">
                {[
                  { value: 'confirmed', label: 'Confirm unknown', desc: 'Genuinely not a registered student', Icon: CheckCircleIcon },
                  { value: 'rejected', label: 'Reject (false positive)', desc: 'Ignore this detection', Icon: XCircleIcon },
                  { value: 'matched', label: 'Match to a student', desc: 'Explicitly link to a registered student', Icon: UserPlusIcon },
                ].map(opt => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setAction(opt.value)}
                    className={`w-full flex items-start gap-3 rounded-lg px-3 py-2.5 text-left border transition-colors
                      ${action === opt.value
                        ? 'border-primary-500 bg-primary-600/10'
                        : 'border-slate-700 hover:border-slate-600'}`}
                  >
                    <opt.Icon className="w-5 h-5 mt-0.5 text-primary-400 flex-shrink-0" />
                    <span>
                      <span className="block text-sm font-medium text-white">{opt.label}</span>
                      <span className="block text-xs text-slate-400">{opt.desc}</span>
                    </span>
                  </button>
                ))}
              </div>
            </div>

            {action === 'matched' && (
              <div className="space-y-2">
                <label className="label" htmlFor="student-search">Student</label>
                {student ? (
                  <div className="flex items-center justify-between bg-slate-800 rounded-lg px-3 py-2">
                    <div>
                      <p className="text-sm text-white">{student.full_name}</p>
                      <p className="text-xs text-slate-400">{student.student_id}</p>
                    </div>
                    <button type="button" onClick={() => { setStudent(null); setStudentQuery(''); }}
                      className="text-xs text-slate-400 hover:text-white">Change</button>
                  </div>
                ) : (
                  <>
                    <div className="relative">
                      <MagnifyingGlassIcon className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        id="student-search"
                        type="text"
                        value={studentQuery}
                        onChange={e => setStudentQuery(e.target.value)}
                        placeholder="Search by name or student ID…"
                        className="input pl-9"
                      />
                    </div>
                    {searching && <p className="text-xs text-slate-500">Searching…</p>}
                    {!searching && studentQuery.trim().length >= 2 && studentResults.length === 0 && (
                      <p className="text-xs text-slate-500">No students found in this institution.</p>
                    )}
                    {studentResults.length > 0 && (
                      <div className="border border-slate-700 rounded-lg divide-y divide-slate-800 max-h-48 overflow-y-auto">
                        {studentResults.map(s => (
                          <button
                            key={s.id}
                            type="button"
                            onClick={() => { setStudent(s); setStudentResults([]); }}
                            className="w-full text-left px-3 py-2 hover:bg-slate-800 transition-colors"
                          >
                            <p className="text-sm text-white">{s.full_name}</p>
                            <p className="text-xs text-slate-400">{s.student_id}</p>
                          </button>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            <div>
              <label className="label" htmlFor="review-notes">Notes (optional)</label>
              <textarea
                id="review-notes"
                rows={3}
                maxLength={2000}
                value={notes}
                onChange={e => setNotes(e.target.value)}
                className="input"
                placeholder="e.g. confirmed with the course lecturer"
              />
            </div>

            <div className="flex gap-3">
              <button type="button" onClick={closeReview} disabled={saving}
                className="btn-secondary flex-1">Cancel</button>
              <button type="button" onClick={submitReview} disabled={saving}
                className="btn-primary flex-1 flex items-center justify-center gap-2">
                {saving && (
                  <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                )}
                {saving ? 'Saving…' : 'Save review'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
