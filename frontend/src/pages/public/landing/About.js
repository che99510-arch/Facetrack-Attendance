import React from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRightIcon, BuildingOfficeIcon, GlobeAltIcon, AcademicCapIcon,
  ArrowPathIcon,
} from '@heroicons/react/24/outline';
import { Section, SectionHeading, Reveal } from './LandingPrimitives';

const PILLARS = [
  {
    icon: BuildingOfficeIcon,
    title: 'Built for institutions',
    description:
      'Multi-tenant by design: every faculty, department and course is scoped to its '
      + 'institution, with role-based access for administrators, lecturers and students.',
  },
  {
    icon: ArrowPathIcon,
    title: 'Automated where it matters',
    description:
      'Sessions can open and close automatically from the timetable, attendance is computed '
      + 'by policy, and results are synchronised back to your School Management System.',
  },
  {
    icon: AcademicCapIcon,
    title: 'Designed for classrooms',
    description:
      'From lecture halls to large cohorts, FaceTrack handles bulk enrollment, re-enrollment '
      + 'reminders and per-course policy overrides.',
  },
  {
    icon: GlobeAltIcon,
    title: 'Ready to integrate',
    description:
      'A REST adapter, file-based import/export and pluggable adapters let FaceTrack fit '
      + 'around the systems an institution already runs.',
  },
];

export default function About() {
  return (
    <Section id="about" className="bg-slate-950/60 border-y border-slate-900">
      <div className="grid lg:grid-cols-[1fr_1fr] gap-12 lg:gap-16 items-start">
        <Reveal>
          <SectionHeading
            eyebrow="About FaceTrack"
            title="A focused attendance intelligence layer for modern institutions"
            description="FaceTrack is a modular attendance service that captures, verifies, approves and synchronises classroom attendance using facial recognition. It is not a replacement for your School Management System — it is the intelligence layer that makes attendance reliable."
          />
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/request-access"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold
                         text-white bg-primary-600 hover:bg-primary-500 shadow-lg shadow-primary-600/25 transition-colors">
              Request Access <ArrowRightIcon className="w-4 h-4" />
            </Link>
            <Link to="/invite"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold
                         text-primary-200 bg-primary-500/10 border border-primary-500/30
                         hover:bg-primary-500/20 transition-colors">
              Have an invite code?
            </Link>
          </div>
        </Reveal>

        <div className="grid sm:grid-cols-2 gap-4">
          {PILLARS.map((p, i) => (
            <Reveal key={p.title} delay={i * 70}>
              <div className="h-full rounded-2xl bg-slate-900/70 border border-slate-800 p-5">
                <div className="w-10 h-10 rounded-xl bg-primary-600/15 border border-primary-500/30
                                flex items-center justify-center text-primary-300">
                  <p.icon className="w-5 h-5" />
                </div>
                <h3 className="mt-3 text-sm font-semibold text-white">{p.title}</h3>
                <p className="mt-1 text-sm text-slate-400 leading-relaxed">{p.description}</p>
              </div>
            </Reveal>
          ))}
        </div>
      </div>
    </Section>
  );
}
