import React, { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { VideoCameraIcon, KeyIcon } from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

export default function AdminCameras() {
  const [cameras, setCameras] = useState([]);
  const [loading, setLoading] = useState(true);
  const [apiKeys, setApiKeys] = useState({});

  useEffect(() => {
    api.get('/cameras/')
      .then(r => setCameras(r.data.data?.results || []))
      .catch(() => toast.error('Failed to load cameras'))
      .finally(() => setLoading(false));
  }, []);

  const issueKey = async (cameraId) => {
    try {
      const r = await api.post(`/cameras/${cameraId}/api-key/`);
      setApiKeys(prev => ({ ...prev, [cameraId]: r.data.data.api_key }));
      toast.success('API key issued — copy it now, it will not be shown again');
    } catch {
      toast.error('Failed to issue API key');
    }
  };

  const testConnection = async (cameraId) => {
    try {
      const r = await api.post(`/cameras/${cameraId}/test/`);
      toast[r.data.data?.status === 'ok' ? 'success' : 'error'](
        r.data.data?.message || 'Test complete');
    } catch {
      toast.error('Camera test failed');
    }
  };

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Camera Management</h1>
        <p className="text-slate-400 text-sm mt-1">
          Registered cameras and their API keys for edge-device authentication.
        </p>
      </div>

      {cameras.length === 0 ? (
        <div className="card text-center py-12 text-slate-500">
          <VideoCameraIcon className="w-10 h-10 mx-auto mb-3 opacity-30" />
          <p>No cameras registered.</p>
        </div>
      ) : (
        <div className="space-y-4">
          {cameras.map(cam => (
            <div key={cam.id} className="card">
              <div className="flex items-start justify-between gap-4">
                <div className="flex items-center gap-3">
                  <VideoCameraIcon className="w-8 h-8 text-primary-400 flex-shrink-0" />
                  <div>
                    <p className="font-medium text-white">{cam.name}</p>
                    <p className="text-xs text-slate-400 mt-0.5">
                      {cam.source_type} ·{' '}
                      {cam.classroom || 'No classroom assigned'}
                    </p>
                    <p className="text-xs text-slate-500">
                      Key hint: …{cam.api_key_hint || 'none issued'}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2 flex-shrink-0">
                  <span className={`badge-${cam.health_status === 'online' ? 'success' :
                    cam.health_status === 'offline' ? 'danger' : 'warning'}`}>
                    {cam.health_status}
                  </span>
                  <button onClick={() => testConnection(cam.id)}
                    className="btn-secondary text-xs">Test</button>
                  <button onClick={() => issueKey(cam.id)}
                    className="btn-secondary text-xs flex items-center gap-1">
                    <KeyIcon className="w-3 h-3" /> Issue Key
                  </button>
                </div>
              </div>

              {apiKeys[cam.id] && (
                <div className="mt-3 p-3 bg-yellow-900/30 border border-yellow-700
                                rounded-lg text-sm">
                  <p className="text-yellow-300 font-medium mb-1">
                    New API key (copy now — shown once):
                  </p>
                  <code className="text-yellow-200 break-all text-xs">
                    {apiKeys[cam.id]}
                  </code>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
