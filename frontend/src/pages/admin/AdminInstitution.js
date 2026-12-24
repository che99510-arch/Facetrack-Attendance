import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import MfaSettings from '../../components/settings/MfaSettings';

export default function AdminInstitution() {
  const [settings, setSettings] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.get('/institutions/settings/')
      .then(r => setSettings(r.data.data))
      .catch(() => toast.error('Failed to load institution settings'))
      .finally(() => setLoading(false));
  }, []);

  const handleSave = async () => {
    setSaving(true);
    try {
      await api.patch('/institutions/settings/', settings);
      toast.success('Settings saved');
    } catch {
      toast.error('Save failed');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Institution Settings</h1>
        <p className="text-slate-400 text-sm mt-1">
          Configure operational parameters for your institution.
        </p>
      </div>

      <div className="card space-y-5">
        <h2 className="font-semibold text-white">Camera & Recognition</h2>

        <div>
          <label className="block text-sm text-slate-300 mb-1">
            Frame sampling interval (seconds)
          </label>
          <input
            type="number" min={1} max={30}
            value={settings?.frame_sampling_interval_seconds ?? 2}
            onChange={e => setSettings(prev => ({
              ...prev, frame_sampling_interval_seconds: parseInt(e.target.value)
            }))}
            className="input w-32"
          />
          <p className="text-xs text-slate-500 mt-1">
            How often a frame is captured from the camera feed (1–2 s recommended).
          </p>
        </div>

        <label className="flex items-center gap-3 cursor-pointer">
          <input
            type="checkbox"
            checked={settings?.browser_demo_camera_enabled ?? true}
            onChange={e => setSettings(prev => ({
              ...prev, browser_demo_camera_enabled: e.target.checked
            }))}
            className="w-4 h-4"
          />
          <div>
            <p className="text-sm text-white">Allow browser demo camera</p>
            <p className="text-xs text-slate-500">
              Lets the lecturer's browser webcam submit frames without a hardware camera API key.
            </p>
          </div>
        </label>
      </div>

      <div className="card space-y-5">
        <h2 className="font-semibold text-white">Data Retention</h2>
        <div>
          <label className="block text-sm text-slate-300 mb-1">
            Media retention (days)
          </label>
          <input
            type="number" min={1} max={365}
            value={settings?.media_retention_days ?? 7}
            onChange={e => setSettings(prev => ({
              ...prev, media_retention_days: parseInt(e.target.value)
            }))}
            className="input w-32"
          />
          <p className="text-xs text-slate-500 mt-1">
            Enrollment photos and unknown-face snapshots are deleted after this many days.
          </p>
        </div>
      </div>

      <button onClick={handleSave} disabled={saving} className="btn-primary">
        {saving ? 'Saving…' : 'Save Settings'}
      </button>

      {/* Account security — MFA enrolment & recovery codes (Stage 3) */}
      <MfaSettings />
    </div>
  );
}
