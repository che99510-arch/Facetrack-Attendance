import React, { useState } from 'react';
import { Link, useParams, useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import { EyeIcon, EyeSlashIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';

/**
 * /reset-password/:token — choose a new password using an emailed link.
 *
 * The raw token lives only in the URL; the backend stores a SHA-256 hash.
 * On success the token is single-use invalidated and all previous tokens for
 * the account are revoked.
 */
function firstError(data, fallback) {
  if (!data) return fallback;
  if (typeof data === 'string') return data;
  const fieldKeys = ['new_password', 'password', 'token', 'non_field_errors'];
  for (const key of fieldKeys) {
    if (Array.isArray(data[key]) && data[key].length) return data[key][0];
    if (typeof data[key] === 'string') return data[key];
  }
  return data?.error?.message || data?.detail || fallback;
}

export default function ResetPasswordPage() {
  const { token } = useParams();
  const navigate = useNavigate();
  const [form, setForm] = useState({ new_password: '', confirm_password: '' });
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);

  const handleChange = (e) => {
    setError(null);
    setForm(f => ({ ...f, [e.target.name]: e.target.value }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (form.new_password !== form.confirm_password) {
      setError('The two passwords do not match.');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await api.post('/auth/password-reset/confirm/', {
        token,
        new_password: form.new_password,
        confirm_password: form.confirm_password,
      });
      setDone(true);
      toast.success('Password updated — you can now sign in');
      setTimeout(() => navigate('/login', { replace: true }), 2500);
    } catch (err) {
      const data = err?.response?.data;
      if (err?.response?.status === 429) {
        setError('Too many attempts. Please wait a few minutes and try again.');
      } else if (data?.error?.details) {
        setError(firstError(data.error.details, data.error?.message || 'Reset failed'));
      } else {
        setError(firstError(data, data?.error?.message ||
          'This reset link is invalid or has expired. Please request a new one.'));
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (done) {
    return (
      <div className="card space-y-4">
        <h2 className="text-xl font-semibold text-white">Password updated</h2>
        <div className="p-3 bg-green-900/30 border border-green-700 rounded-lg text-green-300 text-sm"
          role="status">
          Your password has been changed. Redirecting you to sign in…
        </div>
        <Link to="/login" className="btn-primary w-full block text-center">Sign in now</Link>
      </div>
    );
  }

  return (
    <div className="card">
      <h2 className="text-xl font-semibold text-white mb-2">Choose a new password</h2>
      <p className="text-sm text-slate-400 mb-6">
        Pick a strong password you don’t use anywhere else. Minimum 8 characters.
      </p>

      {error && (
        <div className="mb-4 p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm"
          role="alert">
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="label" htmlFor="new_password">New password</label>
          <div className="relative">
            <input
              id="new_password"
              name="new_password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              required
              minLength={8}
              className="input pr-10"
              value={form.new_password}
              onChange={handleChange}
            />
            <button
              type="button"
              onClick={() => setShowPassword(!showPassword)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
              aria-label={showPassword ? 'Hide password' : 'Show password'}
            >
              {showPassword
                ? <EyeSlashIcon className="w-5 h-5" />
                : <EyeIcon className="w-5 h-5" />}
            </button>
          </div>
        </div>

        <div>
          <label className="label" htmlFor="confirm_password">Confirm new password</label>
          <input
            id="confirm_password"
            name="confirm_password"
            type={showPassword ? 'text' : 'password'}
            autoComplete="new-password"
            required
            minLength={8}
            className="input"
            value={form.confirm_password}
            onChange={handleChange}
          />
        </div>

        <button type="submit" disabled={submitting}
          className="btn-primary w-full flex items-center justify-center gap-2">
          {submitting && (
            <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
          )}
          {submitting ? 'Updating…' : 'Update password'}
        </button>
      </form>

      <p className="text-center text-sm text-slate-500 mt-5">
        Link expired?{' '}
        <Link to="/forgot-password" className="text-primary-400 hover:underline">
          Request a new one
        </Link>
      </p>
    </div>
  );
}
