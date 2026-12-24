import React from 'react';
import { CheckCircleIcon } from '@heroicons/react/24/outline';
import { Section, SectionHeading, Reveal } from './LandingPrimitives';
import { POLICY_SETTINGS } from './landingData';

const OUTCOMES = [
  { label: 'Present', tone: 'text-green-400', dot: 'bg-green-400' },
  { label: 'Late', tone: 'text-amber-400', dot: 'bg-amber-400' },
  { label: 'Left early', tone: 'text-orange-400', dot: 'bg-orange-400' },
  { label: 'Absent', tone: 'text-red-400', dot: 'bg-red-400' },
];

export default function Policies() {
  return (
    <Section id="policies">
      <div className="grid lg:grid-cols-[1fr_1fr] gap-12 lg:gap-16 items-center">
        <Reveal>
          <SectionHeading
            eyebrow="Attendance Policies"
            title="Your rules, configured precisely"
            description="Attendance is never one-size-fits-all. Institutions can tune every threshold per policy — and override per course where needed — so the outcome matches your academic regulations."
          />
          <ul className="mt-8 space-y-3">
            {[
              'Grace periods for students arriving just after the start',
              'Late-arrival thresholds and early-departure rules',
              'Minimum attendance duration per session',
              'Cumulative attendance requirements and exam eligibility',
            ].map((t) => (
              <li key={t} className="flex items-start gap-2.5 text-sm text-slate-300">
                <CheckCircleIcon className="w-5 h-5 text-primary-400 mt-0.5 shrink-0" />
                {t}
              </li>
            ))}
          </ul>
        </Reveal>

        {/* Settings preview */}
        <Reveal delay={120}>
          <div className="rounded-2xl bg-slate-900/80 border border-slate-700/70 shadow-2xl shadow-slate-950/50 p-5 sm:p-6">
            <div className="flex items-center justify-between mb-4">
              <div>
                <p className="text-sm font-semibold text-white">Attendance policy</p>
                <p className="text-[11px] text-slate-500">Institution default · applies to all courses</p>
              </div>
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-primary-600/20 text-primary-300 font-medium">
                Configurable
              </span>
            </div>

            <div className="rounded-xl border border-slate-800 divide-y divide-slate-800">
              {POLICY_SETTINGS.map((p) => (
                <div key={p.key} className="flex items-center justify-between gap-4 px-4 py-3">
                  <div>
                    <p className="text-sm text-slate-200">{p.key}</p>
                    <p className="text-[11px] text-slate-500">{p.hint}</p>
                  </div>
                  <span className="font-mono text-sm text-primary-300 shrink-0">{p.value}</span>
                </div>
              ))}
            </div>

            <div className="mt-4">
              <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500 mb-2">
                Possible outcomes
              </p>
              <div className="flex flex-wrap gap-2">
                {OUTCOMES.map((o) => (
                  <span key={o.label}
                    className={`inline-flex items-center gap-1.5 rounded-full bg-slate-950/60 border border-slate-800 px-2.5 py-1 text-[11px] font-medium ${o.tone}`}>
                    <span className={`w-1.5 h-1.5 rounded-full ${o.dot}`} />
                    {o.label}
                  </span>
                ))}
              </div>
            </div>

            <p className="mt-4 text-[11px] text-slate-500">
              Illustrative configuration — values are examples, not fixed defaults.
            </p>
          </div>
        </Reveal>
      </div>
    </Section>
  );
}
