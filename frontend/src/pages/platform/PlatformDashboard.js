import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  BuildingOfficeIcon, ClipboardDocumentCheckIcon, ArrowRightIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../../components/common/LoadingSpinner';

const PENDING_STATUSES = ['submitted', 'pending_approval', 'proof_verified'];

export default function PlatformDashboard() {
  const [institutions, setInstitutions] = useState([]);
  const [pendingApps, setPendingApps] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      api.get('/institutions/')
        .then(r => r.data.data?.results || r.data.results || [])
        .catch(() => []),
      api.get('/register/applications/')
        .then(r => {
          const rows = r.data.data?.results || r.data.results || [];
          return rows.filter(a => PENDING_STATUSES.includes(a.status)).length;
        })
        .catch(() => 0),
    ])
      .then(([insts, pending]) => {
        setInstitutions(insts);
        setPendingApps(pending);
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingSpinner className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Platform Overview</h1>
        <p className="text-slate-400 text-sm mt-1">
          All institutions on the FaceTrack platform.
        </p>
      </div>

      {/* Pending applications call-out */}
      {pendingApps > 0 && (
        <Link
          to="/platform/applications"
          className="card flex items-center gap-4 border-primary-700/60
                     hover:border-primary-500 transition-colors"
        >
          <div className="w-10 h-10 rounded-lg bg-primary-900/50 flex items-center
                          justify-center flex-shrink-0">
            <ClipboardDocumentCheckIcon className="w-5 h-5 text-primary-400" />
          </div>
          <div className="flex-1 min-w-0">
            <p className="font-semibold text-white">
              {pendingApps} institution application{pendingApps === 1 ? '' : 's'} awaiting review
            </p>
            <p className="text-xs text-slate-400 mt-0.5">
              Approve applicants, reject with a reason, or activate their trial.
            </p>
          </div>
          <ArrowRightIcon className="w-5 h-5 text-primary-400 flex-shrink-0" />
        </Link>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {institutions.map(inst => (
          <div key={inst.id} className="card flex items-start gap-4">
            <div className="w-10 h-10 bg-primary-900/50 rounded-lg flex items-center
                            justify-center flex-shrink-0">
              <BuildingOfficeIcon className="w-5 h-5 text-primary-400" />
            </div>
            <div className="min-w-0">
              <p className="font-semibold text-white truncate">{inst.name}</p>
              <p className="text-xs text-slate-400 mt-0.5">{inst.code}</p>
              <span className={`inline-block mt-2 badge-${
                inst.status === 'active' ? 'success' : 'warning'}`}>
                {inst.status}
              </span>
            </div>
          </div>
        ))}
        {institutions.length === 0 && (
          <p className="text-slate-500 col-span-3 text-center py-10">
            No institutions found. Run the bootstrap command to create the first one.
          </p>
        )}
      </div>
    </div>
  );
}
