import React, { useEffect, useRef, useState } from 'react';
import { useSelector } from 'react-redux';
import {
  CheckCircleIcon, ExclamationTriangleIcon, CameraIcon,
  ArrowPathIcon, ShieldCheckIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

/**
 * Student self-enrollment portal (Phase C5.4).
 *
 * Three steps, enforced server-side as well:
 *   1. Review the biometric consent policy and accept it.
 *   2. Upload a face photo (validated for sharpness / exactly one face).
 *   3. Template is generated and stored encrypted — the photo is discarded.
 */
export default function StudentEnrollment() {
  const { user } = useSelector(s => s.auth);
  const [state, setState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [photo, setPhoto] = useState(null);
  const [preview, setPreview] = useState(null);
  const [result, setResult] = useState(null);
  const [failure, setFailure] = useState(null);
  const fileRef = useRef(null);

  const load = () => {
    setLoading(true);
    setError(null);
    api.get('/student/enrollment/')
      .then(res => setState(res.data.data))
      .catch(err => setError(err.response?.data?.error?.detail || 'Could not load enrollment status.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const handleConsent = async () => {
    if (!accepted) return;
    setBusy(true);
    setFailure(null);
    try {
      await api.post('/student/enrollment/consent/', {
        accept: true,
        policy_version: state?.consent_policy_version,
      });
      load();
    } catch (err) {
      setFailure(err.response?.data?.error?.detail || 'Could not record consent.');
    } finally {
      setBusy(false);
    }
  };

  const handleFile = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setPhoto(file);
    setPreview(URL.createObjectURL(file));
    setFailure(null);
    setResult(null);
  };

  const handleUpload = async () => {
    if (!photo) return;
    setBusy(true);
    setFailure(null);
    setResult(null);
    const form = new FormData();
    form.append('photo', photo);
    try {
      const res = await api.post('/student/enrollment/photo/', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setResult(res.data.data);
      setPhoto(null);
      setPreview(null);
      if (fileRef.current) fileRef.current.value = '';
      load();
    } catch (err) {
      const detail = err.response?.data?.error?.detail;
      setFailure(detail || 'Photo could not be enrolled. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  if (error) {
    return (
      <div className="card max-w-xl">
        <div className="flex items-start gap-3 text-red-400">
          <ExclamationTriangleIcon className="w-5 h-5 mt-0.5 shrink-0" />
          <div>
            <p className="font-medium">Enrollment unavailable</p>
            <p className="text-sm text-slate-400 mt-1">{error}</p>
          </div>
        </div>
      </div>
    );
  }

  const consentGranted = state?.consent_state === 'granted';

  return (
    <div className="space-y-6 max-w-2xl">
      <div>
        <h1 className="text-2xl font-bold text-white">Face Enrollment</h1>
        <p className="text-slate-400 text-sm mt-1">
          {state?.full_name || user?.first_name} · {state?.student_id} · {state?.institution}
        </p>
      </div>

      {/* Status banner */}
      <div className={`card flex items-center gap-3 ${
        state?.is_enrolled ? 'border-green-500/40' : 'border-slate-700'
      }`}>
        {state?.is_enrolled
          ? <CheckCircleIcon className="w-6 h-6 text-green-400 shrink-0" />
          : <ShieldCheckIcon className="w-6 h-6 text-slate-400 shrink-0" />}
        <div>
          <p className="font-medium text-white">
            {state?.is_enrolled ? 'Face template enrolled' : 'Not yet enrolled'}
          </p>
          <p className="text-sm text-slate-400">
            {state?.is_enrolled
              ? 'Your encrypted template is active and used for attendance recognition.'
              : 'Complete the consent step, then upload a clear photo of your face.'}
          </p>
        </div>
      </div>

      {/* Step 1 — Consent */}
      <div className="card space-y-4">
        <div className="flex items-center gap-2">
          <span className={`w-6 h-6 rounded-full text-xs font-bold flex items-center justify-center ${
            consentGranted ? 'bg-green-500/20 text-green-400' : 'bg-slate-700 text-slate-300'
          }`}>1</span>
          <h3 className="font-semibold text-white">Biometric consent</h3>
          {consentGranted && (
            <span className="ml-auto text-xs text-green-400 font-medium">Granted</span>
          )}
        </div>

        {/* Consent status & evidence metadata */}
        <dl className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
          <div className="bg-slate-800/60 rounded-lg px-3 py-2">
            <dt className="text-slate-500">Status</dt>
            <dd className="text-slate-200 mt-0.5">
              {consentGranted ? 'Granted' : (state?.consent_state || 'pending')}
            </dd>
          </div>
          <div className="bg-slate-800/60 rounded-lg px-3 py-2">
            <dt className="text-slate-500">Current policy version</dt>
            <dd className="text-slate-200 mt-0.5">{state?.consent_policy_version || '—'}</dd>
          </div>
          <div className="bg-slate-800/60 rounded-lg px-3 py-2">
            <dt className="text-slate-500">Recorded against</dt>
            <dd className="text-slate-200 mt-0.5">
              {state?.recorded_policy_version ? `v${state.recorded_policy_version}` : '—'}
            </dd>
          </div>
        </dl>

        {state?.needs_reconsent && (
          <div className="flex items-start gap-2 text-sm text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">
            <ExclamationTriangleIcon className="w-4 h-4 mt-0.5 shrink-0" />
            <span>
              The consent policy has been updated. Please review and accept
              version {state?.consent_policy_version} to keep your enrollment current.
            </span>
          </div>
        )}

        <div className="bg-slate-800/60 rounded-lg p-4 text-sm text-slate-300 leading-relaxed">
          {state?.consent_policy_text}
          <div className="mt-2">
            <a href="/biometric-consent" target="_blank" rel="noreferrer"
              className="text-xs text-primary-400 hover:underline">
              View full consent policy &amp; version history
            </a>
          </div>
        </div>

        {!consentGranted || state?.needs_reconsent ? (
          <>
            <label className="flex items-start gap-3 cursor-pointer">
              <input type="checkbox" checked={accepted}
                onChange={e => setAccepted(e.target.checked)}
                className="mt-1 rounded border-slate-600 bg-slate-800" />
              <span className="text-sm text-slate-300">
                I have read and accept the biometric consent policy
                (version {state?.consent_policy_version}).
              </span>
            </label>
            <button type="button" onClick={handleConsent}
              disabled={!accepted || busy}
              className="btn-primary disabled:opacity-40 disabled:cursor-not-allowed">
              {busy ? 'Recording consent…' : 'Accept and continue'}
            </button>
          </>
        ) : (
          <p className="text-sm text-slate-400">
            Consent recorded {state?.consent_granted_at
              ? `on ${new Date(state.consent_granted_at).toLocaleString()}` : ''}.
          </p>
        )}
      </div>

      {/* Step 2 — Photo upload */}
      <div className={`card space-y-4 ${!consentGranted ? 'opacity-50' : ''}`}>
        <div className="flex items-center gap-2">
          <span className={`w-6 h-6 rounded-full text-xs font-bold flex items-center justify-center ${
            state?.is_enrolled ? 'bg-green-500/20 text-green-400' : 'bg-slate-700 text-slate-300'
          }`}>2</span>
          <h3 className="font-semibold text-white">Upload a face photo</h3>
        </div>

        <div className="flex items-center gap-4">
          <div className="w-24 h-24 rounded-lg bg-slate-800 border border-slate-700
                          flex items-center justify-center overflow-hidden shrink-0">
            {preview
              ? <img src={preview} alt="preview" className="w-full h-full object-cover" />
              : <CameraIcon className="w-8 h-8 text-slate-600" />}
          </div>
          <div className="text-sm text-slate-400 space-y-1">
            <p>Use a recent, well-lit photo where your face is clearly visible.</p>
            <p>Exactly one face, JPG or PNG, under 10 MB.</p>
            <p>Your photo is used to generate a template and is then discarded.</p>
          </div>
        </div>

        <input ref={fileRef} type="file" accept="image/jpeg,image/png"
          onChange={handleFile} disabled={!consentGranted || busy}
          className="block w-full text-sm text-slate-300 file:mr-4 file:py-2 file:px-4
                     file:rounded-lg file:border-0 file:bg-primary-600
                     file:text-white file:cursor-pointer" />

        <button type="button" onClick={handleUpload}
          disabled={!consentGranted || !photo || busy}
          className="btn-primary disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-2">
          {busy
            ? <><ArrowPathIcon className="w-4 h-4 animate-spin" /> Enrolling…</>
            : 'Enroll my face'}
        </button>
      </div>

      {/* Feedback */}
      {failure && (
        <div className="card border-red-500/40 flex items-start gap-3 text-red-400">
          <ExclamationTriangleIcon className="w-5 h-5 mt-0.5 shrink-0" />
          <p className="text-sm">{failure}</p>
        </div>
      )}

      {result && (
        <div className="card border-green-500/40 flex items-start gap-3 text-green-400">
          <CheckCircleIcon className="w-5 h-5 mt-0.5 shrink-0" />
          <div className="text-sm">
            <p className="font-medium">Biometric enrollment complete</p>
            <p className="text-slate-400 mt-1">
              Template {result.embedding_id} enrolled
              {result.trained_at ? ` on ${new Date(result.trained_at).toLocaleString()}` : ''}.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
