import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import toast from 'react-hot-toast';
import api from '../../services/api';

const INSTITUTION_TYPES = [
  'University', 'Polytechnic', 'College of Education', 'Secondary School',
  'Vocational / Training Institute', 'Other',
];

export default function RegisterPage() {
  const [form, setForm] = useState({
    institution_name: '',
    institution_code: '',
    institution_type: 'University',
    country: '',
    first_name: '',
    last_name: '',
    email: '',
    password: '',
    confirm_password: '',
    notes: '',
  });
  const [loading, setLoading] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  const set = (field) => (e) =>
    setForm((prev) => ({ ...prev, [field]: e.target.value }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (form.password !== form.confirm_password) {
      toast.error('Passwords do not match');
      return;
    }
    setLoading(true);
    try {
      await api.post('/register/', {
        institution_name: form.institution_name,
        institution_code: form.institution_code,
        institution_type: form.institution_type,
        country: form.country,
        first_name: form.first_name,
        last_name: form.last_name,
        email: form.email,
        password: form.password,
        notes: form.notes,
      });
      setSubmitted(true);
    } catch (err) {
      const errors = err.response?.data?.error?.details || err.response?.data?.error;
      if (errors && typeof errors === 'object') {
        const msgs = Object.values(errors).flat().filter((m) => typeof m === 'string');
        if (msgs.length) {
          msgs.forEach((msg) => toast.error(msg));
        } else {
          toast.error(err.response?.data?.error?.message || 'Registration failed');
        }
      } else {
        toast.error(err.response?.data?.error?.message || 'Registration failed');
      }
    } finally {
      setLoading(false);
    }
  };

  if (submitted) {
    return (
      <div className="text-center space-y-4">
        <div className="w-16 h-16 bg-green-900/40 border border-green-500 rounded-full
                        flex items-center justify-center mx-auto">
          <svg className="w-8 h-8 text-green-400" fill="none" viewBox="0 0 24 24"
               stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                  d="M5 13l4 4L19 7" />
          </svg>
        </div>
        <h2 className="text-xl font-bold text-white">Application received</h2>
        <p className="text-slate-400 text-sm max-w-sm mx-auto">
          We sent a verification link to <strong className="text-white">{form.email}</strong>.
          After verifying your address you will confirm your institution, then a
          platform administrator reviews your application.
        </p>
        <Link to="/login" className="text-primary-400 text-sm hover:underline">
          Back to login
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6 w-full max-w-md">
      <div>
        <h1 className="text-2xl font-bold text-white">Register your institution</h1>
        <p className="text-slate-400 text-sm mt-1">
          Apply for access. A platform administrator reviews each institution
          before the 30-day trial begins.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Institution details */}
        <div className="card space-y-4">
          <h2 className="text-sm font-semibold text-slate-300 uppercase tracking-wider">
            Institution
          </h2>
          <div>
            <label className="label">Institution Name</label>
            <input className="input" required value={form.institution_name}
                   onChange={set('institution_name')}
                   placeholder="University of Example" />
          </div>
          <div>
            <label className="label">Institution Code</label>
            <input className="input" required value={form.institution_code}
                   onChange={set('institution_code')}
                   placeholder="UOEX" maxLength={16} />
            <p className="text-xs text-slate-500 mt-1">
              Short unique abbreviation, e.g. MIT, UNIZIK, LASU
            </p>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">Institution Type</label>
              <select className="input" value={form.institution_type}
                      onChange={set('institution_type')}>
                {INSTITUTION_TYPES.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">Country</label>
              <input className="input" value={form.country}
                     onChange={set('country')} placeholder="Nigeria" />
            </div>
          </div>
        </div>

        {/* Admin account */}
        <div className="card space-y-4">
          <h2 className="text-sm font-semibold text-slate-300 uppercase tracking-wider">
            Your Admin Account
          </h2>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">First Name</label>
              <input className="input" value={form.first_name}
                     onChange={set('first_name')} placeholder="Ada" />
            </div>
            <div>
              <label className="label">Last Name</label>
              <input className="input" value={form.last_name}
                     onChange={set('last_name')} placeholder="Lovelace" />
            </div>
          </div>
          <div>
            <label className="label">Work Email</label>
            <input className="input" type="email" required value={form.email}
                   onChange={set('email')} placeholder="admin@university.edu" />
            <p className="text-xs text-slate-500 mt-1">
              An institutional email domain can be used to verify your institution.
            </p>
          </div>
          <div>
            <label className="label">Password</label>
            <input className="input" type="password" required minLength={8}
                   value={form.password} onChange={set('password')}
                   placeholder="At least 8 characters" />
          </div>
          <div>
            <label className="label">Confirm Password</label>
            <input className="input" type="password" required value={form.confirm_password}
                   onChange={set('confirm_password')} placeholder="Repeat password" />
          </div>
        </div>

        {/* Optional notes */}
        <div className="card space-y-3">
          <label className="label">Notes for the review team (optional)</label>
          <textarea className="input" rows={3} value={form.notes}
                    onChange={set('notes')}
                    placeholder="Anything we should know about your institution" />
        </div>

        <button type="submit" disabled={loading} className="btn-primary w-full">
          {loading ? 'Submitting application…' : 'Submit Application'}
        </button>
      </form>

      <p className="text-center text-sm text-slate-500">
        Already have an account?{' '}
        <Link to="/login" className="text-primary-400 hover:underline">Log in</Link>
      </p>
      <p className="text-center text-xs text-slate-500">
        Invited by your institution?{' '}
        <Link to="/login" className="text-primary-400 hover:underline">
          Use the link in your invitation email
        </Link>
      </p>
    </div>
  );
}
