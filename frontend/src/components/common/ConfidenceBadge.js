import React from 'react';

export default function ConfidenceBadge({ score }) {
  const pct = Math.round((score || 0) * 100);

  if (pct >= 95) return <span className="badge-success">{pct}% High</span>;
  if (pct >= 80) return <span className="badge-warning">{pct}% Low</span>;
  return <span className="badge-danger">{pct}% Unknown</span>;
}
