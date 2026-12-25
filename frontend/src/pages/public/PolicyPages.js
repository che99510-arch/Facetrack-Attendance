import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import Logo from '../../components/common/Logo';

/**
 * Public policy pages (Phase C7-E) — no authentication required.
 *
 *   /privacy         — Privacy Policy (consent policy versions + DPA summary)
 *   /terms           — Terms of Service
 *   /biometric-consent — Biometric Consent Policy (version history)
 *
 * Content for the biometric consent policy and DPA is fetched from the
 * public API so the wording shown here always matches what the backend
 * actually records as evidence.
 */

const TERMS_SECTIONS = [
  {
    title: '1. Acceptance of Terms',
    body: 'By accessing or using FaceTrack you agree to these Terms of Service. '
      + 'If you use FaceTrack on behalf of an institution, you confirm that you are '
      + 'authorised to bind that institution to these terms.',
  },
  {
    title: '2. The Service',
    body: 'FaceTrack provides facial-recognition attendance recording for educational '
      + 'institutions. Face templates are mathematical representations derived from '
      + 'photographs; they are encrypted at rest and used only for attendance recognition.',
  },
  {
    title: '3. Institutional Responsibilities',
    body: 'Each institution is the data controller for its students’ biometric data. '
      + 'It is responsible for obtaining valid consent, configuring retention periods, '
      + 'and responding to data-subject requests. FaceTrack acts as a data processor.',
  },
  {
    title: '4. Acceptable Use',
    body: 'You must not use FaceTrack to identify individuals without their consent, to '
      + 'share templates across institutions, or for any purpose other than attendance '
      + 'recognition. Misuse may result in suspension of access.',
  },
  {
    title: '5. Data Protection',
    body: 'Biometric templates are encrypted and never returned by the API. Students may '
      + 'withdraw consent at any time (which deletes their template and issues a deletion '
      + 'receipt) and may export a copy of their personal data.',
  },
  {
    title: '6. Limitation of Liability',
    body: 'FaceTrack is provided on an “as available” basis. To the extent permitted by '
      + 'law, FaceTrack is not liable for indirect or consequential loss arising from use of '
      + 'the service. Recognition is probabilistic and may require manual verification.',
  },
  {
    title: '7. Changes',
    body: 'We may update these terms. Material changes will be communicated to institution '
      + 'administrators. Continued use after a change constitutes acceptance.',
  },
];

function PolicyShell({ title, subtitle, children }) {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-300">
      <header className="border-b border-slate-800">
        <div className="max-w-3xl mx-auto px-4 py-4 flex items-center justify-between">
          <Logo to="/" />
          <nav className="flex items-center gap-4 text-sm">
            <Link to="/" className="hover:text-white">Home</Link>
            <Link to="/privacy" className="hover:text-white">Privacy</Link>
            <Link to="/terms" className="hover:text-white">Terms</Link>
            <Link to="/biometric-consent" className="hover:text-white">Biometric Consent</Link>
          </nav>
        </div>
      </header>
      <main className="max-w-3xl mx-auto px-4 py-10">
        <h1 className="text-3xl font-bold text-white">{title}</h1>
        {subtitle && <p className="text-slate-400 mt-2">{subtitle}</p>}
        <div className="mt-8 space-y-6">{children}</div>
      </main>
      <footer className="border-t border-slate-800 py-6 text-center text-xs text-slate-500">
        FaceTrack Attendance · Policy documents are versioned and recorded as consent evidence.
      </footer>
    </div>
  );
}

export function PrivacyPolicyPage() {
  const [dpa, setDpa] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get('/public/dpa/')
      .then(r => setDpa(r.data.data))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  return (
    <PolicyShell
      title="Privacy Policy"
      subtitle="How FaceTrack handles biometric and personal data."
    >
      <section className="card space-y-2">
        <h2 className="text-lg font-semibold text-white">What we collect</h2>
        <p className="text-sm leading-relaxed">
          To record attendance, FaceTrack stores an encrypted mathematical representation
          (face template) of a student’s face photograph — not the photograph itself.
          We also store the student’s profile, attendance history, and consent records.
        </p>
      </section>
      <section className="card space-y-2">
        <h2 className="text-lg font-semibold text-white">How it is used</h2>
        <p className="text-sm leading-relaxed">
          Templates are used only to recognise students at attendance sessions. They are
          encrypted at rest, scoped to the institution that collected them, and never
          shared across institutions or sold.
        </p>
      </section>
      <section className="card space-y-2">
        <h2 className="text-lg font-semibold text-white">Your rights</h2>
        <ul className="text-sm leading-relaxed list-disc pl-5 space-y-1">
          <li>Withdraw consent at any time — this deletes your face template and issues a deletion receipt.</li>
          <li>Export a copy of your personal data from the student portal (JSON).</li>
          <li>Request deletion of your data; a signed receipt records what was erased.</li>
        </ul>
      </section>
      <section className="card space-y-2">
        <h2 className="text-lg font-semibold text-white">Retention</h2>
        <p className="text-sm leading-relaxed">
          Each institution configures its own retention periods for attendance records and
          inactive student data. Enrollment photos are deleted once a template is generated.
        </p>
      </section>
      {!loading && dpa && (
        <section className="card space-y-2">
          <h2 className="text-lg font-semibold text-white">
            Data Processing Agreement (v{dpa.version})
          </h2>
          <p className="text-sm leading-relaxed">{dpa.summary}</p>
          <ul className="text-sm leading-relaxed list-disc pl-5 space-y-1">
            {(dpa.clauses || []).map((c, i) => <li key={i}>{c}</li>)}
          </ul>
        </section>
      )}
      {loading && <LoadingSpinner className="h-24" />}
    </PolicyShell>
  );
}

export function TermsOfServicePage() {
  return (
    <PolicyShell
      title="Terms of Service"
      subtitle="The agreement governing use of FaceTrack."
    >
      {TERMS_SECTIONS.map((s, i) => (
        <section key={i} className="card space-y-2">
          <h2 className="text-lg font-semibold text-white">{s.title}</h2>
          <p className="text-sm leading-relaxed">{s.body}</p>
        </section>
      ))}
    </PolicyShell>
  );
}

export function BiometricConsentPolicyPage() {
  const { version } = useParams();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    const url = version
      ? `/public/consent-policy/?version=${encodeURIComponent(version)}`
      : '/public/consent-policy/';
    api.get(url)
      .then(r => setData(r.data.data))
      .catch(err => setError(
      err.response?.data?.error?.message
      || err.response?.data?.error?.details?.detail
      || err.response?.data?.detail
      || 'Policy not found.'
    ))
      .finally(() => setLoading(false));
  }, [version]);

  if (loading) {
    return (
      <PolicyShell title="Biometric Consent Policy">
        <LoadingSpinner className="h-24" />
      </PolicyShell>
    );
  }

  if (error) {
    return (
      <PolicyShell title="Biometric Consent Policy">
        <div className="card text-red-400 text-sm">{error}</div>
      </PolicyShell>
    );
  }

  // Single-version response (when ?version= given) vs list response.
  const versions = data?.versions
    ? data.versions
    : data
      ? [data]
      : [];

  return (
    <PolicyShell
      title="Biometric Consent Policy"
      subtitle={data?.current_version
        ? `Current version: ${data.current_version}`
        : undefined}
    >
      {versions.map((v) => (
        <section key={v.version} className="card space-y-3">
          <div className="flex items-center gap-2">
            <h2 className="text-lg font-semibold text-white">Version {v.version}</h2>
            {v.is_current && (
              <span className="text-xs px-2 py-0.5 rounded bg-green-500/20 text-green-400">
                Current
              </span>
            )}
            <span className="ml-auto text-xs text-slate-500">
              Effective {v.effective_date}
            </span>
          </div>
          <p className="text-sm text-slate-400 italic">{v.summary}</p>
          <p className="text-sm leading-relaxed whitespace-pre-line">{v.text}</p>
        </section>
      ))}
    </PolicyShell>
  );
}

export default PrivacyPolicyPage;
