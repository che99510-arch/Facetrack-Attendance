import React from 'react';
import ConsentAndErasurePanel from '../../components/compliance/ConsentAndErasurePanel';

export default function AdminDataProtection() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Data Protection &amp; Biometric Compliance</h1>
        <p className="text-slate-400 text-sm mt-1">
          Consent evidence, two-step biometric erasure with anonymized historical totals, DPA acknowledgement, and retention controls.
        </p>
      </div>
      <ConsentAndErasurePanel />
    </div>
  );
}
