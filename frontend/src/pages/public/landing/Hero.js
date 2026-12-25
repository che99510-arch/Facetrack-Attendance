import React from 'react';
import { Link } from 'react-router-dom';
import {
  CheckCircleIcon, PlayIcon, SignalIcon, UserGroupIcon,
  ArrowTrendingUpIcon, ArrowRightIcon,
} from '@heroicons/react/24/outline';
import { usePrefersReducedMotion } from './LandingPrimitives';

const RECOGNISED = [
  { name: 'Ada Lovelace', id: 'STU-2041', confidence: 98, state: 'present' },
  { name: 'Chidi Okafor', id: 'STU-1873', confidence: 96, state: 'present' },
  { name: 'Fatima Bello', id: 'STU-2210', confidence: 91, state: 'present' },
  { name: 'Tunde Adeyemi', id: 'STU-1904', confidence: 72, state: 'review' },
];

function ScanFrame() {
  return (
    <div className="relative h-40 sm:h-44 rounded-xl overflow-hidden bg-slate-950 border border-slate-800">
      {/* simulated camera backdrop */}
      <div className="absolute inset-0 bg-grid opacity-40" aria-hidden="true" />
      <div className="absolute inset-0 bg-gradient-to-br from-primary-900/40 via-slate-950 to-slate-950" aria-hidden="true" />

      {/* detection boxes */}
      <div className="absolute left-[16%] top-[22%] w-16 h-20 rounded-lg border-2 border-accent-400/90 shadow-[0_0_24px_rgba(56,189,248,0.35)]">
        <span className="absolute -top-5 left-0 text-[9px] font-semibold text-accent-300 tracking-wide">FACE · 98%</span>
        <span className="absolute inset-x-2 top-1/2 h-px bg-accent-400/70" aria-hidden="true" />
      </div>
      <div className="absolute left-[44%] top-[30%] w-14 h-[68px] rounded-lg border-2 border-primary-400/80">
        <span className="absolute -top-5 left-0 text-[9px] font-semibold text-primary-300 tracking-wide">FACE · 96%</span>
      </div>
      <div className="absolute left-[68%] top-[24%] w-14 h-16 rounded-lg border-2 border-primary-400/60">
        <span className="absolute -top-5 left-0 text-[9px] font-semibold text-primary-300 tracking-wide">FACE · 91%</span>
      </div>

      {/* scanning line */}
      <div className="absolute inset-x-0 top-0 h-full overflow-hidden" aria-hidden="true">
        <div className="h-0.5 w-full bg-gradient-to-r from-transparent via-accent-400 to-transparent animate-scan-line" />
      </div>

      {/* live badge */}
      <div className="absolute top-2.5 left-3 flex items-center gap-1.5 text-[10px] font-semibold text-red-300">
        <span className="w-1.5 h-1.5 rounded-full bg-red-400 live-pulse" />
        LIVE · CS101 · ROOM 101
      </div>
      <div className="absolute bottom-2.5 right-3 text-[10px] text-slate-500 font-mono">
        camera · 2 fps
      </div>
    </div>
  );
}

function RecognisedList() {
  return (
    <div className="space-y-1.5">
      {RECOGNISED.map((s) => (
        <div key={s.id}
          className="flex items-center gap-2.5 rounded-lg bg-slate-900/80 border border-slate-800/80 px-2.5 py-2">
          <div className="w-7 h-7 rounded-full bg-gradient-to-br from-primary-500 to-accent-500
                          flex items-center justify-center text-[10px] font-bold text-white shrink-0">
            {s.name.split(' ').map((n) => n[0]).join('')}
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-xs font-medium text-slate-200 truncate">{s.name}</p>
            <p className="text-[10px] text-slate-500">{s.id}</p>
          </div>
          <span className="text-[10px] font-mono text-slate-400">{s.confidence}%</span>
          {s.state === 'present' ? (
            <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-green-400">
              <CheckCircleIcon className="w-3.5 h-3.5" /> Present
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-amber-400">
              Review
            </span>
          )}
        </div>
      ))}
    </div>
  );
}

export default function Hero() {
  const reduced = usePrefersReducedMotion();
  const float = reduced ? '' : 'animate-float-slow';

  return (
    <section id="home" className="section-anchor relative overflow-hidden pt-28 pb-16 sm:pt-36 sm:pb-24">
      {/* backdrop */}
      <div className="absolute inset-0 -z-10" aria-hidden="true">
        <div className="absolute inset-0 bg-slate-950" />
        <div className="absolute inset-0 bg-grid opacity-50 [mask-image:radial-gradient(ellipse_at_top,black,transparent_70%)]" />
        <div className="absolute -top-40 left-1/2 -translate-x-1/2 w-[900px] h-[600px]
                        bg-primary-600/20 blur-[140px] rounded-full" />
        <div className="absolute top-40 -right-20 w-[420px] h-[420px]
                        bg-accent-500/10 blur-[120px] rounded-full" />
      </div>

      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid lg:grid-cols-[1.05fr_1fr] gap-12 lg:gap-10 items-center">
          {/* Copy */}
          <div className="animate-fade-up">
            <div className="inline-flex items-center gap-2 rounded-full border border-slate-700/80 bg-slate-900/60 px-3 py-1 text-xs text-slate-300">
              <span className="w-1.5 h-1.5 rounded-full bg-accent-400 live-pulse" />
              Attendance intelligence for universities &amp; colleges
            </div>

            <h1 className="mt-6 text-4xl sm:text-5xl lg:text-[3.4rem] font-bold tracking-tight text-white leading-[1.08] text-balance">
              Intelligent Attendance.{' '}
              <span className="bg-gradient-to-r from-primary-300 via-primary-400 to-accent-400 bg-clip-text text-transparent">
                Seamless Integration.
              </span>{' '}
              Complete Control.
            </h1>

            <p className="mt-6 text-base sm:text-lg text-slate-400 leading-relaxed max-w-xl">
              FaceTrack transforms classroom attendance through intelligent facial recognition
              and configurable attendance automation, connecting seamlessly with existing
              school management systems.
            </p>

            <div className="mt-8 flex flex-col sm:flex-row flex-wrap gap-3">
              <Link to="/request-access"
                className="inline-flex items-center justify-center gap-2 px-6 py-3 rounded-xl
                           text-sm font-semibold text-white bg-primary-600 hover:bg-primary-500
                           shadow-lg shadow-primary-600/30 transition-colors">
                Request Access <ArrowRightIcon className="w-4 h-4" />
              </Link>
              <Link to="/invite"
                className="inline-flex items-center justify-center gap-2 px-6 py-3 rounded-xl
                           text-sm font-semibold text-primary-200 bg-primary-500/10 border border-primary-500/35
                           hover:bg-primary-500/20 hover:border-primary-400/60 transition-colors">
                Have an Invite Code?
              </Link>
              <a href="#how-it-works"
                className="inline-flex items-center justify-center gap-2 px-5 py-3 rounded-xl
                           text-sm font-semibold text-slate-200 bg-slate-900 border border-slate-700
                           hover:bg-slate-800 hover:border-slate-600 transition-colors">
                <PlayIcon className="w-4 h-4 text-primary-300" />
                How It Works
              </a>
            </div>

            <dl className="mt-10 grid grid-cols-3 gap-4 max-w-md">
              {[
                ['4', 'RBAC scopes'],
                ['30-day', 'pilot ready'],
                ['Tenant', 'isolated'],
              ].map(([v, l]) => (
                <div key={l}>
                  <dt className="text-2xl font-bold text-white">{v}</dt>
                  <dd className="text-xs text-slate-500 mt-0.5">{l}</dd>
                </div>
              ))}
            </dl>
          </div>

          {/* Product visual */}
          <div className="relative animate-fade-in [animation-delay:150ms]">
            {/* console */}
            <div className="relative rounded-2xl bg-slate-900/80 backdrop-blur border border-slate-700/70
                            shadow-2xl shadow-slate-950/60 p-4 sm:p-5">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <SignalIcon className="w-4 h-4 text-accent-400" />
                  <span className="text-sm font-semibold text-white">Live Session</span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-green-500/15 text-green-400 font-medium">Active</span>
                </div>
                <span className="text-[10px] text-slate-500">CS101 · Lecture Room 101</span>
              </div>

              <ScanFrame />

              <div className="mt-4">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">
                    Recognised students
                  </span>
                  <span className="text-[10px] text-slate-500">28 / 30 present</span>
                </div>
                <RecognisedList />
              </div>

              {/* mini analytics strip */}
              <div className="mt-4 grid grid-cols-3 gap-2">
                {[
                  ['93%', 'Attendance'],
                  ['2', 'Late'],
                  ['1', 'Review'],
                ].map(([v, l]) => (
                  <div key={l} className="rounded-lg bg-slate-950/60 border border-slate-800 px-3 py-2">
                    <p className="text-sm font-bold text-white">{v}</p>
                    <p className="text-[10px] text-slate-500">{l}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* floating card: recognition status */}
            <div className={`absolute -left-3 sm:-left-8 top-24 hidden sm:flex items-center gap-2
                             rounded-xl bg-slate-900/95 border border-slate-700 shadow-xl px-3 py-2.5 ${float}`}>
              <span className="relative flex w-6 h-6 items-center justify-center">
                <span className="absolute inset-0 rounded-full bg-accent-400/30 animate-pulse-ring" />
                <CheckCircleIcon className="w-5 h-5 text-accent-400 relative" />
              </span>
              <div>
                <p className="text-[11px] font-semibold text-white leading-tight">Face matched</p>
                <p className="text-[10px] text-slate-400">98% confidence</p>
              </div>
            </div>

            {/* floating card: SMS sync */}
            <div className={`absolute -right-2 sm:-right-6 -bottom-5 flex items-center gap-2
                             rounded-xl bg-slate-900/95 border border-slate-700 shadow-xl px-3 py-2.5 ${float} [animation-delay:1.2s]`}>
              <ArrowTrendingUpIcon className="w-5 h-5 text-primary-400" />
              <div>
                <p className="text-[11px] font-semibold text-white leading-tight">Synced to SMS</p>
                <p className="text-[10px] text-slate-400">Attendance pushed</p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
