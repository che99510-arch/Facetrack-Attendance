import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

/**
 * /register/invitation/:token — staff accept an invitation-only membership.
 * The invitation is single-use, expiring and institution-scoped (server-side).
 */
export default function AcceptInvitationPage() {
  const { token } = useParams();
  const navigate = useNavigate();
  const [state, setState] = useState('loading'); // loading | form | error | done
  const [invite, setInvite] = useState(null);
  const [error, setError] = useState('');
  const [form, setForm] = useState({ first_name: '', last_name: '', password: '', confirm_password: '' });
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    api.get(`/register/invitations/${token}/`)
      .then((r) => { setInvite(r.data.data || r.data); setState('form'); })
      .catch((err) => {
        setError(err.response?.data?.error?.message || err.response?.data?.detail
          || 'This invitation is invalid or has expired.');
        setState('error');
      });
  }, [token]);

  const set = (field) => (e) => setForm((f) => ({ ...f, [field]: e.target.value }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (form.password !== form.confirm_password) {
      setError('Passwords do not match.');
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      await api.post(`/register/invitations/${token}/accept/`, {
        first_name: form.first_name,
        last_name: form.last_name,
        password: form.password,
      });
      setState('done');
    } catch (err) {
      const details = err.response?.data?.error?.details;
      const msg = (details && Object.values(details).flat()[0])
        || err.response?.data?.error?.message || 'Could not accept the invitation.';
      setError(String(msg));
    } finally {
      setSubmitting(false);
    }
  };

  if (state === 'loading') return <LoadingSpinner className="h-48" />;

  if (state === 'error') {
    return (
      <div className="text-center space-y-4">
        <h2 className="text-xl font-bold text-white">Invitation unavailable</h2>
        <p className="text-slate-400 text-sm max-w-sm mx-auto">{error}</p>
        <Link to="/login" className="text-primary-400 text-sm hover:underline">
          Back to login
        </Link>
      </div>
    );
  }

  if (state === 'done') {
    return (
      <div className="text-center space-y-4">
        <div className="w-16 h-16 bg-green-900/40 border border-green-500 rounded-full
                        flex items-center justify-center mx-auto">
          <svg className="w-8 h-8 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
          </svg>
        </div>
        <h2 className="text-xl font-bold text-white">You're in!</h2>
        <p className="text-slate-400 text-sm">
          Your account has been created. Sign in to get started.
        </p>
        <button type="button" onClick={() => navigate('/login')}
          className="btn-primary inline-block mt-4">
          Go to Login
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-5 w-full max-w-md">
      <div>
        <h1 className="text-2xl font-bold text-white">Accept your invitation</h1>
        <p className="text-slate-400 text-sm mt-1">
          You have been invited to join <strong className="text-white">{invite.institution_name}</strong>{' '}
          as a <strong className="text-white">{invite.role.replace(/_/g, ' ')}</strong>.
        </p>
      </div>

      {error && (
        <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm">
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="card space-y-4">
        <div>
          <label className="label">Email</label>
          <input className="input opacity-70" value={invite.email} readOnly />
        </div>
        {!invite.already_registered && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="label">First Name</label>
                <input className="input" value={form.first_name} onChange={set('first_name')} />
              </div>
              <div>
                <label className="label">Last Name</label>
                <input className="input" value={form.last_name} onChange={set('last_name')} />
              </div>
            </div>
            <div>
              <label className="label">Password</label>
              <input className="input" type="password" minLength={8} required
                     value={form.password} onChange={set('password')} />
            </div>
            <div>
              <label className="label">Confirm Password</label>
              <input className="input" type="password" required
                     value={form.confirm_password} onChange={set('confirm_password')} />
            </div>
          </>
        )}
        {invite.already_registered && (
          <p className="text-xs text-slate-400">
            An account already exists for this email — accepting will link it to{' '}
            {invite.institution_name}.
          </p>
        )}
        <button type="submit" disabled={submitting} className="btn-primary w-full">
          {submitting ? 'Accepting…' : 'Accept Invitation'}
        </button>
      </form>
    </div>
  );
}
