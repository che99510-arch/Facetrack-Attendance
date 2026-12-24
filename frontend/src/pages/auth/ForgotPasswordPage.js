import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';

/**
 * /forgot-password — request a password reset link by email.
 *
 * The backend always answers 200 with the same message whether or not the
 * email exists (no account enumeration). We therefore always show the same
 * confirmation on success.
 */
export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await api.post('/auth/password-reset/', { email: email.trim() });
      setSent(true);
    } catch (err) {
      const data = err?.response?.data;
      if (err?.response?.status === 429) {
        setError('Too many requests. Please wait a few minutes and try again.');
      } else {
        setError(data?.error?.message || 'Something went wrong. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card">
      <h2 className="text-xl font-semibold text-white mb-2">Forgot your password?</h2>
      <p className="text-sm text-slate-400 mb-6">
        Enter the email address linked to your FaceTrack account and we’ll send
        you a secure link to choose a new password.
      </p>

      {sent ? (
        <div className="space-y-4">
          <div className="p-3 bg-green-900/30 border border-green-700 rounded-lg text-green-300 text-sm"
            role="status">
            If an account exists for <span className="font-medium">{email}</span>,
            a reset link is on its way. The link is valid for one hour and can
            only be used once.
          </div>
          <Link to="/login" className="btn-secondary w-full block text-center">
            Back to sign in
          </Link>
        </div>
      ) : (
        <>
          {error && (
            <div className="mb-4 p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm"
              role="alert">
              {error}
            </div>
          )}
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="label" htmlFor="reset-email">Email address</label>
              <input
                id="reset-email"
                name="email"
                type="email"
                autoComplete="email"
                required
                className="input"
                placeholder="you@university.edu"
                value={email}
                onChange={e => setEmail(e.target.value)}
              />
            </div>
            <button type="submit" disabled={submitting}
              className="btn-primary w-full flex items-center justify-center gap-2">
              {submitting && (
                <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
              )}
              {submitting ? 'Sending…' : 'Send reset link'}
            </button>
          </form>
          <p className="text-center text-sm text-slate-500 mt-5">
            Remembered it?{' '}
            <Link to="/login" className="text-primary-400 hover:underline">Sign in</Link>
          </p>
        </>
      )}
    </div>
  );
}
