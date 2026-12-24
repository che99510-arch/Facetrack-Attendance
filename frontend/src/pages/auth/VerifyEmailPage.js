import React, { useEffect, useState } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

/**
 * /register/verify/:token — verifies the applicant's email and moves the
 * institution from intake → pending_approval. After verification the user
 * proves their institution (domain or referral code) and awaits approval.
 */
export default function VerifyEmailPage() {
  const { token } = useParams();
  const navigate = useNavigate();
  const [state, setState] = useState('loading'); // loading | success | error
  const [detail, setDetail] = useState({});
  const [proofMethod, setProofMethod] = useState('email_domain');
  const [referralCode, setReferralCode] = useState('');
  const [proofState, setProofState] = useState('idle'); // idle | submitting | done | error
  const [proofError, setProofError] = useState('');

  useEffect(() => {
    api.get(`/register/verify/${token}/`)
      .then((r) => {
        setState('success');
        setDetail(r.data.data || r.data);
      })
      .catch((err) => {
        setState('error');
        setDetail({ message: err.response?.data?.error?.message
          || err.response?.data?.detail || 'Verification failed' });
      });
  }, [token]);

  const submitProof = async (e) => {
    e.preventDefault();
    setProofState('submitting');
    setProofError('');
    try {
      await api.post('/register/proof/', {
        institution_id: detail.institution_id,
        method: proofMethod,
        code: proofMethod === 'referral_code' ? referralCode : undefined,
      });
      setProofState('done');
    } catch (err) {
      setProofState('error');
      setProofError(err.response?.data?.error?.message
        || err.response?.data?.detail || 'Proof verification failed');
    }
  };

  if (state === 'loading') {
    return <LoadingSpinner className="h-48" />;
  }

  if (state === 'error') {
    return (
      <div className="text-center space-y-4">
        <div className="w-16 h-16 bg-red-900/40 border border-red-500 rounded-full
                        flex items-center justify-center mx-auto">
          <svg className="w-8 h-8 text-red-400" fill="none" viewBox="0 0 24 24"
               stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                  d="M6 18L18 6M6 6l12 12" />
          </svg>
        </div>
        <h2 className="text-xl font-bold text-white">Verification Failed</h2>
        <p className="text-slate-400 text-sm">{detail.message}</p>
        <Link to="/login" className="text-primary-400 text-sm hover:underline">
          Back to login
        </Link>
      </div>
    );
  }

  if (proofState === 'done') {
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
        <h2 className="text-xl font-bold text-white">Proof verified</h2>
        <p className="text-slate-400 text-sm max-w-sm mx-auto">
          Your institution is now awaiting approval by a platform administrator.
          You will receive an email once a decision is made.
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
      <div className="text-center space-y-2">
        <div className="w-16 h-16 bg-green-900/40 border border-green-500 rounded-full
                        flex items-center justify-center mx-auto">
          <svg className="w-8 h-8 text-green-400" fill="none" viewBox="0 0 24 24"
               stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                  d="M5 13l4 4L19 7" />
          </svg>
        </div>
        <h2 className="text-xl font-bold text-white">Email verified</h2>
        <p className="text-slate-400 text-sm">
          Your application is now pending approval. To speed up review, confirm
          your institution below.
        </p>
      </div>

      {proofError && (
        <div className="p-3 bg-red-900/30 border border-red-700 rounded-lg text-red-400 text-sm">
          {proofError}
        </div>
      )}

      <form onSubmit={submitProof} className="card space-y-4">
        <h3 className="text-sm font-semibold text-slate-300 uppercase tracking-wider">
          Confirm your institution
        </h3>

        <label className="flex items-start gap-3 cursor-pointer">
          <input type="radio" name="proof" value="email_domain"
                 checked={proofMethod === 'email_domain'}
                 onChange={() => setProofMethod('email_domain')} className="mt-1" />
          <span>
            <span className="block text-sm text-white">Institutional email domain</span>
            <span className="block text-xs text-slate-500">
              We use the domain of the email you just verified.
            </span>
          </span>
        </label>

        <label className="flex items-start gap-3 cursor-pointer">
          <input type="radio" name="proof" value="referral_code"
                 checked={proofMethod === 'referral_code'}
                 onChange={() => setProofMethod('referral_code')} className="mt-1" />
          <span>
            <span className="block text-sm text-white">Referral code</span>
            <span className="block text-xs text-slate-500">
              Use the code provided by your FaceTrack representative.
            </span>
          </span>
        </label>

        {proofMethod === 'referral_code' && (
          <div>
            <label className="label">Referral code</label>
            <input className="input" value={referralCode}
                   onChange={(e) => setReferralCode(e.target.value)}
                   placeholder="Paste your referral code" required />
          </div>
        )}

        <button type="submit" disabled={proofState === 'submitting'}
          className="btn-primary w-full">
          {proofState === 'submitting' ? 'Verifying…' : 'Verify institution'}
        </button>
      </form>

      <p className="text-center text-xs text-slate-500">
        You can also <Link to="/login" className="text-primary-400 hover:underline">sign in</Link>{' '}
        and complete this step later.
      </p>
    </div>
  );
}
