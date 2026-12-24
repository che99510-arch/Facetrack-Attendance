import React from 'react';
import { NavLink } from 'react-router-dom';
import { ArrowLeftIcon } from '@heroicons/react/24/outline';

/**
 * Stage 5 — shared chrome for the five consolidated workspaces.
 *
 * Every workspace page renders a WorkspaceHeader with:
 *   - an optional "back to workspace" link
 *   - a title + one-line description
 *   - right-aligned actions (buttons, filters, etc.)
 *   - optional horizontal tabs (Academic workspace has four)
 */

export function WorkspaceHeader({
  title,
  description,
  actions = null,
  backTo = null,
  backLabel = 'Back',
}) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        {backTo && (
          <NavLink
            to={backTo}
            className="inline-flex items-center gap-1 text-xs text-slate-400
                       hover:text-primary-400 transition-colors mb-2"
          >
            <ArrowLeftIcon className="w-3.5 h-3.5" />
            {backLabel}
          </NavLink>
        )}
        <h1 className="text-2xl font-bold text-white truncate">{title}</h1>
        {description && (
          <p className="text-slate-400 text-sm mt-1">{description}</p>
        )}
      </div>
      {actions && (
        <div className="flex items-center gap-2 flex-shrink-0 flex-wrap">
          {actions}
        </div>
      )}
    </div>
  );
}

/**
 * Horizontal tab strip. Each tab is `{ key, label, to?, count? }`.
 * When `to` is given the tab is a route link (NavLink), otherwise a
 * controlled button (`onChange(key)`).
 */
export function WorkspaceTabs({ tabs, active, onChange }) {
  return (
    <div className="flex gap-1 border-b border-slate-800 overflow-x-auto">
      {tabs.map(tab => {
        const isActive = tab.key === active;
        const cls = `relative px-4 py-2.5 text-sm font-medium whitespace-nowrap
          transition-colors border-b-2 -mb-px
          ${isActive
            ? 'text-primary-400 border-primary-500'
            : 'text-slate-400 border-transparent hover:text-white'}`;

        const inner = (
          <>
            {tab.label}
            {typeof tab.count === 'number' && tab.count > 0 && (
              <span className={`ml-2 text-xs rounded-full px-1.5 py-0.5
                ${isActive ? 'bg-primary-600 text-white' : 'bg-slate-800 text-slate-400'}`}>
                {tab.count}
              </span>
            )}
          </>
        );

        if (tab.to) {
          return (
            <NavLink key={tab.key} to={tab.to} className={cls} end>
              {inner}
            </NavLink>
          );
        }
        return (
          <button
            key={tab.key}
            type="button"
            onClick={() => onChange?.(tab.key)}
            className={cls}
            aria-pressed={isActive}
          >
            {inner}
          </button>
        );
      })}
    </div>
  );
}

/** Section card wrapper with optional title + action. */
export function WorkspaceSection({ title, description, action = null, children, className = '' }) {
  return (
    <section className={`card ${className}`}>
      {(title || action) && (
        <div className="flex items-start justify-between gap-4 mb-4">
          <div>
            {title && <h2 className="font-semibold text-white">{title}</h2>}
            {description && (
              <p className="text-xs text-slate-400 mt-0.5">{description}</p>
            )}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

/** Empty-state block. */
export function WorkspaceEmpty({ icon: Icon, title, hint, action = null }) {
  return (
    <div className="text-center py-12 text-slate-500">
      {Icon && <Icon className="w-10 h-10 mx-auto mb-3 opacity-30" />}
      <p className="text-sm">{title}</p>
      {hint && <p className="text-xs mt-1 text-slate-600">{hint}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** Inline error banner used by workspace panels. */
export function WorkspaceError({ message }) {
  if (!message) return null;
  return (
    <div className="card border border-red-500/40 text-red-300 text-sm" role="alert">
      {message}
    </div>
  );
}

export default WorkspaceHeader;
