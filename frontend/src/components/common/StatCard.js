import React from 'react';
import clsx from 'clsx';

export default function StatCard({ title, value, subtitle, icon: Icon, color = 'blue', trend }) {
  const colors = {
    blue:   'bg-primary-600/20 text-primary-400',
    green:  'bg-green-600/20 text-green-400',
    yellow: 'bg-yellow-600/20 text-yellow-400',
    red:    'bg-red-600/20 text-red-400',
    purple: 'bg-purple-600/20 text-purple-400',
  };

  return (
    <div className="card flex items-start gap-4">
      {Icon && (
        <div className={clsx('p-3 rounded-xl flex-shrink-0', colors[color])}>
          <Icon className="w-6 h-6" />
        </div>
      )}
      <div className="flex-1 min-w-0">
        <p className="text-sm text-slate-400">{title}</p>
        <p className="text-2xl font-bold text-white mt-0.5">{value ?? '—'}</p>
        {subtitle && <p className="text-xs text-slate-500 mt-1">{subtitle}</p>}
      </div>
    </div>
  );
}
