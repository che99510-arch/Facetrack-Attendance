import React from 'react';
import { Section, SectionHeading, Reveal } from './LandingPrimitives';
import { FEATURES } from './landingData';

export default function Features() {
  return (
    <Section id="features">
      <SectionHeading
        center
        eyebrow="Why FaceTrack"
        title="Everything you need for reliable, automated attendance"
        description="A focused attendance intelligence platform that plugs into the systems you already use and keeps you in control of the rules."
      />

      <div className="mt-14 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {FEATURES.map((f, i) => (
          <Reveal key={f.title} delay={i * 70}>
            <article className="group h-full rounded-2xl bg-slate-900/70 border border-slate-800 p-6
                                hover:border-primary-500/50 hover:bg-slate-900 transition-colors duration-300">
              <div className="w-11 h-11 rounded-xl bg-primary-600/15 border border-primary-500/30
                              flex items-center justify-center text-primary-300
                              group-hover:bg-primary-600/25 transition-colors">
                <f.icon className="w-5 h-5" />
              </div>
              <h3 className="mt-4 text-base font-semibold text-white">{f.title}</h3>
              <p className="mt-2 text-sm text-slate-400 leading-relaxed">{f.description}</p>
            </article>
          </Reveal>
        ))}
      </div>
    </Section>
  );
}
