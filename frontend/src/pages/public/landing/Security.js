import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRightIcon } from '@heroicons/react/24/outline';
import { Section, SectionHeading, Reveal } from './LandingPrimitives';
import { SECURITY_ITEMS } from './landingData';

export default function Security() {
  return (
    <Section id="security" className="bg-slate-950/60 border-y border-slate-900">
      <div className="grid lg:grid-cols-[0.8fr_1.2fr] gap-12 lg:gap-16">
        <Reveal>
          <SectionHeading
            eyebrow="Security & Privacy"
            title="Biometric data handled with care"
            description="FaceTrack is built around least-privilege access, encryption and explicit consent — so institutions can use facial recognition responsibly."
          />
          <div className="mt-6 flex flex-wrap gap-3">
            <Link to="/privacy"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-primary-300 hover:text-primary-200 transition-colors">
              Privacy Policy <ArrowRightIcon className="w-3.5 h-3.5" />
            </Link>
            <Link to="/biometric-consent"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-primary-300 hover:text-primary-200 transition-colors">
              Biometric Consent <ArrowRightIcon className="w-3.5 h-3.5" />
            </Link>
          </div>
        </Reveal>

        <div className="grid sm:grid-cols-2 gap-4">
          {SECURITY_ITEMS.map((s, i) => (
            <Reveal key={s.title} delay={i * 55}>
              <div className="flex gap-3.5 h-full rounded-2xl bg-slate-900/70 border border-slate-800 p-5">
                <div className="w-10 h-10 shrink-0 rounded-xl bg-slate-800/80 border border-slate-700
                                flex items-center justify-center text-primary-300">
                  <s.icon className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-white">{s.title}</h3>
                  <p className="mt-1 text-sm text-slate-400 leading-relaxed">{s.description}</p>
                </div>
              </div>
            </Reveal>
          ))}
        </div>
      </div>
    </Section>
  );
}
