import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRightIcon, PlayCircleIcon } from '@heroicons/react/24/outline';
import { Reveal } from './LandingPrimitives';

/**
 * Final call to action — closes the landing page with the primary
 * conversion action (Request Access → /request-access + Redeem Invite Code → /invite).
 */
export default function FinalCTA() {
  return (
    <section id="get-started" className="section-anchor relative overflow-hidden py-20 sm:py-28">
      {/* ambient background */}
      <div className="absolute inset-0 -z-10" aria-hidden="true">
        <div className="absolute inset-0 bg-gradient-to-b from-slate-950 via-slate-900 to-slate-950" />
        <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2
                        w-[42rem] h-[42rem] rounded-full bg-primary-600/20 blur-3xl" />
        <div className="absolute right-1/4 top-1/3 w-72 h-72 rounded-full bg-accent-500/10 blur-3xl" />
      </div>

      <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 text-center">
        <Reveal>
          <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-medium
                           bg-primary-500/10 border border-primary-500/30 text-primary-200">
            <span className="w-1.5 h-1.5 rounded-full bg-primary-400" aria-hidden="true" />
            Ready when your institution is
          </span>
          <h2 className="mt-6 text-3xl sm:text-5xl font-bold tracking-tight text-white text-balance">
            Make Classroom Attendance{' '}
            <span className="bg-gradient-to-r from-primary-300 via-accent-300 to-primary-200 bg-clip-text text-transparent">
              Smarter.
            </span>
          </h2>
          <p className="mt-5 text-base sm:text-lg text-slate-400 leading-relaxed max-w-2xl mx-auto">
            Connect your existing systems, automate attendance and gain better visibility into
            classroom participation.
          </p>

          <div className="mt-9 flex flex-col sm:flex-row items-center justify-center gap-3">
            <Link
              to="/request-access"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3 rounded-xl
                         text-sm font-semibold text-white bg-primary-600 hover:bg-primary-500
                         shadow-lg shadow-primary-600/30 transition-colors"
            >
              Request Access <ArrowRightIcon className="w-4 h-4" />
            </Link>
            <Link
              to="/invite"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3 rounded-xl
                         text-sm font-semibold text-primary-200 bg-primary-500/10 border border-primary-500/35
                         hover:bg-primary-500/20 hover:border-primary-400/60 transition-colors"
            >
              Redeem Invite Code
            </Link>
            <a
              href="#how-it-works"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3 rounded-xl
                         text-sm font-semibold text-slate-200 bg-slate-800/60 border border-slate-700
                         hover:bg-slate-800 hover:text-white transition-colors"
            >
              <PlayCircleIcon className="w-5 h-5 text-primary-300" />
              See how it works
            </a>
          </div>

          <p className="mt-5 text-xs text-slate-500">
            Request a 30-day institutional pilot, or activate immediately with a single-use invite code. Already registered?{' '}
            <Link to="/login" className="text-primary-300 hover:text-primary-200 underline underline-offset-2">
              Sign in
            </Link>
          </p>
        </Reveal>
      </div>
    </section>
  );
}
