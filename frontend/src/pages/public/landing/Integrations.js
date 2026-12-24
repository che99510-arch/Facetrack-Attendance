import React from 'react';
import { ArrowDownIcon } from '@heroicons/react/24/solid';
import { Section, SectionHeading, Reveal } from './LandingPrimitives';
import { INTEGRATION_CHANNELS } from './landingData';

const FLOW = [
  { label: 'Existing School Management System', tone: 'slate' },
  { label: 'FaceTrack Integration API', tone: 'primary' },
  { label: 'Academic Data Synchronisation', tone: 'slate' },
  { label: 'Attendance Processing', tone: 'slate' },
  { label: 'Attendance Results', tone: 'slate' },
  { label: 'Existing School Management System', tone: 'slate' },
];

const TONES = {
  primary: 'border-primary-500/60 bg-primary-600/15 text-primary-200',
  slate: 'border-slate-700 bg-slate-900/80 text-slate-200',
};

export default function Integrations() {
  return (
    <Section id="integrations" className="bg-slate-950/60 border-y border-slate-900">
      <SectionHeading
        center
        eyebrow="Integrations"
        title="Works with the systems you already run"
        description="FaceTrack is a specialised attendance service, not a replacement for your School Management System. It synchronises with it — in both directions."
      />

      <div className="mt-14 grid lg:grid-cols-[0.95fr_1.05fr] gap-10 lg:gap-14 items-center">
        {/* Flow diagram */}
        <Reveal>
          <div className="rounded-2xl bg-slate-900/60 border border-slate-800 p-6 sm:p-8">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500 mb-5">
              Synchronisation flow
            </p>
            <ol className="flex flex-col items-stretch gap-0">
              {FLOW.map((node, i) => (
                <li key={`${node.label}-${i}`}>
                  <div className={`rounded-xl border px-4 py-3 text-sm font-medium text-center ${TONES[node.tone]}`}>
                    {node.label}
                  </div>
                  {i < FLOW.length - 1 && (
                    <div className="flex justify-center py-1.5 text-slate-600" aria-hidden="true">
                      <ArrowDownIcon className="w-4 h-4" />
                    </div>
                  )}
                </li>
              ))}
            </ol>
          </div>
        </Reveal>

        {/* Channels */}
        <div className="space-y-4">
          {INTEGRATION_CHANNELS.map((c, i) => (
            <Reveal key={c.title} delay={i * 80}>
              <div className="flex gap-4 rounded-2xl bg-slate-900/70 border border-slate-800 p-5
                              hover:border-primary-500/40 transition-colors">
                <div className="w-11 h-11 shrink-0 rounded-xl bg-primary-600/15 border border-primary-500/30
                                flex items-center justify-center text-primary-300">
                  <c.icon className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-base font-semibold text-white">{c.title}</h3>
                  <p className="mt-1 text-sm text-slate-400 leading-relaxed">{c.description}</p>
                </div>
              </div>
            </Reveal>
          ))}

          <Reveal delay={260}>
            <p className="text-sm text-slate-500 leading-relaxed pt-1">
              Institutions do not need to replace their existing school management systems —
              FaceTrack connects to them and returns attendance results where your staff already work.
            </p>
          </Reveal>
        </div>
      </div>
    </Section>
  );
}
