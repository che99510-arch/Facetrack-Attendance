import React from 'react';
import { Section, SectionHeading, Reveal } from './LandingPrimitives';
import { TECH_STEPS } from './landingData';

export default function Technology() {
  return (
    <Section id="technology">
      <div className="grid lg:grid-cols-[0.9fr_1.1fr] gap-12 lg:gap-16 items-start">
        <Reveal>
          <SectionHeading
            eyebrow="Recognition Technology"
            title="How FaceTrack recognises a student"
            description="FaceTrack turns classroom camera frames into attendance decisions through a transparent, multi-stage process — with a human check whenever a match is uncertain."
          />
          <p className="mt-5 text-sm text-slate-500 leading-relaxed">
            A single frame never proves continuous attendance. FaceTrack records time-stamped
            observations across the session, then applies your attendance policy to decide the
            outcome.
          </p>
        </Reveal>

        <div className="grid sm:grid-cols-2 gap-4">
          {TECH_STEPS.map((s, i) => (
            <Reveal key={s.title} delay={i * 60}>
              <div className="relative h-full rounded-2xl bg-slate-900/70 border border-slate-800 p-5">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-accent-500/10 border border-accent-500/30
                                  flex items-center justify-center text-accent-300">
                    <s.icon className="w-5 h-5" />
                  </div>
                  <span className="text-[11px] font-mono text-slate-500">
                    {String(i + 1).padStart(2, '0')}
                  </span>
                </div>
                <h3 className="mt-3 text-sm font-semibold text-white">{s.title}</h3>
                <p className="mt-1 text-sm text-slate-400 leading-relaxed">{s.description}</p>
              </div>
            </Reveal>
          ))}
        </div>
      </div>
    </Section>
  );
}
