import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import {
  LinkIcon, ArrowPathIcon, CpuChipIcon,
  ClipboardDocumentListIcon, CheckCircleIcon
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

const STEPS = [
  {
    id: 'connection',
    label: 'Connect SMS',
    icon: LinkIcon,
    description: 'Connect FaceTrack to your School Management System.',
    action: 'Configure your SMS connection in the Integrations page.',
    actionPath: '/admin/integrations',
  },
  {
    id: 'sync',
    label: 'Sync Data',
    icon: ArrowPathIcon,
    description: 'Import students, courses, and timetables from your SMS.',
    action: 'Run a full sync from the Integrations page.',
    actionPath: '/admin/integrations',
  },
  {
    id: 'enrollment',
    label: 'Enroll Faces',
    icon: CpuChipIcon,
    description: 'Upload student photos to generate face recognition templates.',
    action: 'Go to the Biometrics page to upload photos.',
    actionPath: '/admin/embeddings',
  },
  {
    id: 'policy',
    label: 'Configure Policy',
    icon: ClipboardDocumentListIcon,
    description: 'Set your attendance thresholds and eligibility rules.',
    action: 'Configure your attendance policy.',
    actionPath: '/admin/policies',
  },
  {
    id: 'ready',
    label: 'Ready',
    icon: CheckCircleIcon,
    description: "You're all set! Lecturers can now start sessions.",
    action: null,
    actionPath: '/admin',
  },
];

export default function OnboardingWizard() {
  const navigate = useNavigate();
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [advancing, setAdvancing] = useState(false);

  useEffect(() => {
    api.get('/register/onboarding/')
      .then(r => setStatus(r.data.data || r.data))
      .catch(() => toast.error('Failed to load onboarding status'))
      .finally(() => setLoading(false));
  }, []);

  const advanceTo = async (stepId) => {
    setAdvancing(true);
    try {
      const r = await api.patch('/register/onboarding/', { step: stepId });
      setStatus(prev => ({
        ...prev,
        current_step: r.data.data?.step || r.data.step,
        is_complete: r.data.data?.is_complete || r.data.is_complete,
      }));
      if (r.data.data?.is_complete || r.data.is_complete) {
        toast.success('Onboarding complete — welcome to FaceTrack!');
        setTimeout(() => navigate('/admin'), 1500);
      }
    } catch {
      toast.error('Failed to update onboarding step');
    } finally {
      setAdvancing(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;
  if (!status) return null;

  const currentIdx = STEPS.findIndex(s => s.id === status.current_step);

  return (
    <div className="max-w-2xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Setup Wizard</h1>
        <p className="text-slate-400 text-sm mt-1">
          Complete these steps to start using FaceTrack at{' '}
          <strong className="text-white">{status.institution_name}</strong>.
          {status.is_trial && status.trial_ends_at && (
            <span className="ml-2 text-yellow-400">
              Trial ends {new Date(status.trial_ends_at).toLocaleDateString()}
            </span>
          )}
        </p>
      </div>

      {/* Progress bar */}
      <div className="flex gap-1">
        {STEPS.map((step, i) => (
          <div key={step.id}
               className={`flex-1 h-1.5 rounded-full transition-colors ${
                 i <= currentIdx ? 'bg-primary-500' : 'bg-slate-800'
               }`} />
        ))}
      </div>

      {/* Steps */}
      <div className="space-y-3">
        {STEPS.map((step, i) => {
          const done = i < currentIdx;
          const active = i === currentIdx;
          const upcoming = i > currentIdx;
          const Icon = step.icon;

          return (
            <div key={step.id}
                 className={`card flex items-start gap-4 transition-colors ${
                   active ? 'border-primary-600' :
                   done ? 'border-green-900/50 opacity-70' : 'opacity-40'
                 }`}>
              <div className={`w-10 h-10 rounded-full flex items-center justify-center
                               flex-shrink-0 ${
                done ? 'bg-green-900/50' :
                active ? 'bg-primary-900/50' : 'bg-slate-800'
              }`}>
                {done ? (
                  <CheckCircleIcon className="w-5 h-5 text-green-400" />
                ) : (
                  <Icon className={`w-5 h-5 ${
                    active ? 'text-primary-400' : 'text-slate-500'
                  }`} />
                )}
              </div>

              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between gap-3">
                  <p className={`font-medium text-sm ${
                    done ? 'text-green-400' :
                    active ? 'text-white' : 'text-slate-500'
                  }`}>
                    {i + 1}. {step.label}
                    {done && <span className="ml-2 text-xs text-green-500">✓ Done</span>}
                  </p>
                </div>
                <p className="text-xs text-slate-400 mt-0.5">{step.description}</p>

                {active && (
                  <div className="flex items-center gap-3 mt-3">
                    {step.action && (
                      <button onClick={() => navigate(step.actionPath)}
                              className="btn-secondary text-xs">
                        {step.action}
                      </button>
                    )}
                    <button
                      onClick={() => advanceTo(
                        STEPS[i + 1]?.id || 'ready'
                      )}
                      disabled={advancing}
                      className="btn-primary text-xs">
                      {advancing ? 'Saving…' :
                       step.id === 'policy' ? 'Complete Setup' :
                       `Mark as done →`}
                    </button>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {status.is_complete && (
        <div className="card border-green-700 text-center py-6">
          <CheckCircleIcon className="w-10 h-10 text-green-400 mx-auto mb-3" />
          <p className="font-semibold text-white">Setup Complete!</p>
          <p className="text-slate-400 text-sm mt-1">
            FaceTrack is configured and ready for your institution.
          </p>
          <button onClick={() => navigate('/admin')}
                  className="btn-primary text-sm mt-4">
            Go to Dashboard
          </button>
        </div>
      )}
    </div>
  );
}
