import React from 'react';
import { Section, SectionHeading, Reveal } from './LandingPrimitives';
import { WORKFLOW } from './landingData';

export default function HowItWorks() {
  return (
    <Section id="how-it-works" className="bg-slate-950/60 border-y border-slate-900">
      <SectionHeading
        center
        eyebrow="How It Works"
        title="From your existing systems to synchronised attendance"
        description="Eight clear steps take an institution from connecting its School Management System to pushing finalised attendance results back."
      />

      <ol className="mt-14 relative grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
        {/* connecting line (desktop) */}
        <div className="hidden lg:block absolute top-[22px] left-[12%] right-[12%] h-px bg-gradient-to-r
                        from-transparent via-slate-700 to-transparent" aria-hidden="true" />

        {WORKFLOW.map((w, i) => (
          <Reveal as="li" key={w.step} delay={i * 60} className="relative">
            <div className="flex items-center gap-3 lg:block">
              <span className="relative z-10 inline-flex w-11 h-11 rounded-full items-center justify-center
                               bg-slate-900 border border-primary-500/50 text-sm font-bold text-primary-300
                               shadow-[0_0_0_4px_rgba(2,6,23,1)]">
                {w.step}
              </span>
              <h3 className="lg:mt-4 text-sm font-semibold text-white">{w.title}</h3>
            </div>
            <p className="mt-1.5 text-sm text-slate-400 leading-relaxed pl-14 lg:pl-0">
              {w.description}
            </p>
          </Reveal>
        ))}
      </ol>
    </Section>
  );
}
