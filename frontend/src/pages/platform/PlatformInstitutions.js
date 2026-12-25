import React from 'react';
import PlatformInstitutionsPanel from '../../components/platform/PlatformInstitutionsPanel';

export default function PlatformInstitutions() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Institutions</h1>
        <p className="text-slate-400 text-sm mt-1">
          Create institutions and perform audited platform lifecycle transitions.
        </p>
      </div>
      <PlatformInstitutionsPanel />
    </div>
  );
}
