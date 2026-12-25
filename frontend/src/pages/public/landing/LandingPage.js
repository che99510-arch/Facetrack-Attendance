import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ShieldCheckIcon, CpuChipIcon, BellAlertIcon,
  ChartBarIcon, DevicePhoneMobileIcon, CheckCircleIcon,
  ArrowRightIcon, FaceSmileIcon, BuildingLibraryIcon,
  VideoCameraIcon, SignalIcon, ClipboardDocumentCheckIcon,
} from '@heroicons/react/24/outline';
import Logo from '../../../components/common/Logo';
import { ParticleField, useReducedMotion } from './landingKit';

/**
 * FaceTrack welcome page — "Aurora" look & feel.
 *
 * Deep-space navy, aurora orbs, particle constellation background,
 * glassmorphism, and a live-feeling recognition feed in the hero.
 * Slogan: "Attendance that recognizes you."
 */

const FEED = [
  { name: 'Ada Lovelace', id: 'STU-2041', conf: 98 },
  { name: 'Chidi Okafor', id: 'STU-1873', conf: 96 },
  { name: 'Fatima Bello', id: 'STU-2210', conf: 93 },
  { name: 'Tunde Adeyemi', id: 'STU-1904', conf: 91 },
  { name: 'Ngozi Eze', id: 'STU-2330', conf: 97 },
  { name: 'Kwame Mensah', id: 'STU-1756', conf: 95 },
];

function LiveFeed() {
  const reduced = useReducedMotion();
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (reduced) return undefined;
    const t = setInterval(() => setTick((v) => v + 1), 2200);
    return () => clearInterval(t);
  }, [reduced]);
  const rows = [0, 1, 2, 3].map((i) => FEED[(tick + i) % FEED.length]);
  return (
    <div className="space-y-1.5">
      {rows.map((s, i) => (
        <div key={`${s.id}-${tick > 0 && i === 0 ? tick : 's'}`}
          className={`flex items-center gap-2.5 rounded-lg border px-2.5 py-2 ${
            i === 0
              ? 'border-cyan-300/40 bg-cyan-400/10 cf-flash'
              : 'border-white/10 bg-white/5'}`}>
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-indigo-400 via-sky-400 to-cyan-300 text-[10px] font-bold text-slate-950">
            {s.name.split(' ').map((n) => n[0]).join('')}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-white">{s.name}</p>
            <p className="font-mono text-[10px] text-slate-400">{s.id}</p>
          </div>
          <div className="w-16 shrink-0">
            <div className="h-1 overflow-hidden rounded-full bg-white/10">
              <div className="h-full rounded-full bg-gradient-to-r from-cyan-300 to-emerald-300"
                style={{ width: `${s.conf}%` }} />
            </div>
            <p className="mt-0.5 text-right text-[10px] font-bold text-cyan-200">{s.conf}%</p>
          </div>
          <CheckCircleIcon className="h-4 w-4 shrink-0 text-emerald-300" />
        </div>
      ))}
    </div>
  );
}

function ScanCard() {
  return (
    <div className="relative overflow-hidden rounded-2xl border border-white/15 bg-slate-950/70 shadow-[0_0_80px_-20px_rgba(56,189,248,0.5)] backdrop-blur-xl">
      <div className="relative h-44 overflow-hidden">
        <div className="absolute inset-0 bg-grid opacity-60" aria-hidden="true" />
        <div className="absolute inset-0 bg-gradient-to-br from-indigo-600/30 via-transparent to-cyan-500/20" aria-hidden="true" />
        <div className="absolute left-[14%] top-[20%] h-20 w-16 rounded-lg border-2 border-cyan-300/90 shadow-[0_0_28px_rgba(34,211,238,0.45)]">
          <span className="absolute -top-5 left-0 whitespace-nowrap text-[9px] font-bold tracking-widest text-cyan-200">ADA · 98%</span>
          <span className="absolute inset-x-2 top-1/3 h-px bg-cyan-200/80" aria-hidden="true" />
          <span className="absolute inset-x-4 top-2/3 h-px bg-cyan-200/50" aria-hidden="true" />
        </div>
        <div className="absolute left-[44%] top-[30%] h-16 w-14 rounded-lg border-2 border-indigo-300/70">
          <span className="absolute -top-5 left-0 whitespace-nowrap text-[9px] font-bold tracking-widest text-indigo-200">CHIDI · 96%</span>
        </div>
        <div className="absolute left-[70%] top-[24%] h-[60px] w-12 rounded-lg border-2 border-primary-400/60">
          <span className="absolute -top-5 left-0 whitespace-nowrap text-[9px] font-bold tracking-widest text-primary-300">FATIMA · 93%</span>
        </div>
        <div className="absolute inset-x-0 top-0 h-full overflow-hidden" aria-hidden="true">
          <div className="h-0.5 w-full bg-gradient-to-r from-transparent via-cyan-300 to-transparent cf-scan-y" />
        </div>
        <div className="absolute left-3 top-2.5 flex items-center gap-1.5 text-[10px] font-bold tracking-widest text-rose-300">
          <span className="h-1.5 w-1.5 rounded-full bg-rose-400 live-pulse" /> LIVE · CS101 · AMPHI 200
        </div>
        <div className="absolute bottom-2.5 right-3 font-mono text-[10px] text-slate-400">edge cam 03 · 2 fps</div>
      </div>
      <div className="border-t border-white/10 p-3">
        <div className="mb-2 flex items-center justify-between">
          <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-slate-400">Just recognized</p>
          <p className="text-[10px] font-bold text-emerald-300">● 214 present</p>
        </div>
        <LiveFeed />
      </div>
    </div>
  );
}

const READINESS = [
  {
    icon: VideoCameraIcon, badge: 'Start in minutes', title: 'USB Webcam Pilot',
    text: 'Run a live pilot in a single classroom with a laptop or USB webcam at 1–2 FPS — zero NVR, cabling, or dedicated GPU required.',
  },
  {
    icon: SignalIcon, badge: 'Multi-hall ready', title: 'PoE / RTSP Camera Halls',
    text: 'Scale across large lecture halls using PoE IP cameras (RTSP) and FaceTrack edge agents with automated health monitoring and frame deduplication.',
  },
  {
    icon: ClipboardDocumentCheckIcon, badge: 'Inclusive & compliant', title: 'Non-Biometric Fallback',
    text: 'Lecturer manual verification, SMS/CSV roster sync, and student opt-out with deletion receipts guarantee attendance always runs.',
  },
];

const FEATURES = [
  {
    icon: FaceSmileIcon, tint: 'from-cyan-400 to-sky-500',
    title: 'Recognition in under 2 seconds',
    text: 'Students walk in and sit down. InsightFace embeddings match them against the frozen class roster — no queues, no roll call, no lost lecture time.',
  },
  {
    icon: ShieldCheckIcon, tint: 'from-emerald-400 to-teal-500',
    title: 'Liveness + consent by design',
    text: 'Anti-spoofing blocks printed photos, consent receipts prove every enrollment, and one-tap erasure keeps the school defensible.',
  },
  {
    icon: BuildingLibraryIcon, tint: 'from-indigo-400 to-violet-500',
    title: 'Plugs into your school system',
    text: 'REST, CSV, or OneRoster roster sync with a dry-run preview and drop-guard — your SIS stays the source of truth.',
  },
  {
    icon: BellAlertIcon, tint: 'from-amber-400 to-orange-500',
    title: 'Absence alerts that act',
    text: 'Parents and advisors get notified the moment patterns slip — email, in-app, and SMS where it matters most.',
  },
  {
    icon: ChartBarIcon, tint: 'from-fuchsia-400 to-pink-500',
    title: 'Eligibility without spreadsheets',
    text: 'Exam eligibility, at-risk lists, and weekly trends compute themselves from finalized sessions and signed receipts.',
  },
  {
    icon: DevicePhoneMobileIcon, tint: 'from-sky-400 to-blue-500',
    title: 'Works where the network doesn’t',
    text: 'Edge agents keep recognizing offline and sync when the link returns. Two hours of internet a day is enough.',
  },
];

const STEPS = [
  { n: '01', title: 'Connect your roster', text: 'Point FaceTrack at your school system or drop in a CSV. Preview the diff, then sync.' },
  { n: '02', title: 'Enroll faces in minutes', text: 'Bulk photo upload or self-enrollment with consent. Embeddings train automatically.' },
  { n: '03', title: 'Start the session', text: 'Press start — or let the timetable auto-open it. Attendance finalizes itself with a signed receipt.' },
];

export default function LandingPage() {
  return (
    <div className="relative min-h-screen overflow-x-clip bg-[#050816] text-slate-200">
      {/* ── Animated background ── */}
      <div className="pointer-events-none absolute inset-0" aria-hidden="true">
        <div className="absolute -top-40 left-1/2 h-[560px] w-[820px] -translate-x-1/2 rounded-full bg-indigo-600/25 blur-[130px] cf-drift-a" />
        <div className="absolute right-[-160px] top-[30%] h-[480px] w-[480px] rounded-full bg-cyan-500/15 blur-[120px] cf-drift-b" />
        <div className="absolute left-[-180px] top-[62%] h-[520px] w-[520px] rounded-full bg-fuchsia-600/12 blur-[130px] cf-drift-a" />
        <div className="absolute inset-0 bg-grid opacity-70 [mask-image:radial-gradient(ellipse_75%_60%_at_50%_0%,black,transparent)]" />
      </div>
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[480px]" aria-hidden="true">
        <ParticleField colors={['#38bdf8', '#818cf8', '#e879f9']} count={80} />
      </div>

      <div className="relative">
        {/* ── Nav ── */}
        <header className="sticky top-0 z-40 border-b border-white/10 bg-[#050816]/70 backdrop-blur-xl">
          <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
            <Logo />
            <nav className="hidden items-center gap-7 text-sm font-medium text-slate-300 md:flex">
              <a href="#features" className="transition hover:text-white">Features</a>
              <a href="#how" className="transition hover:text-white">How it works</a>
              <a href="#security" className="transition hover:text-white">Trust</a>
              <a href="#hardware-readiness" className="transition hover:text-white">Readiness</a>
            </nav>
            <div className="flex items-center gap-2.5">
              <Link to="/invite" className="hidden rounded-lg px-3 py-2 text-sm font-semibold text-slate-300 transition hover:text-white lg:block">
                Invite Code
              </Link>
              <Link to="/login" className="hidden rounded-lg px-3 py-2 text-sm font-semibold text-slate-200 transition hover:bg-white/10 sm:block">
                Sign in
              </Link>
              <Link to="/request-access" className="rounded-lg bg-gradient-to-r from-indigo-500 to-cyan-400 px-4 py-2 text-sm font-bold text-slate-950 shadow-[0_0_24px_-6px_rgba(56,189,248,0.8)] transition hover:brightness-110">
                Request Access
              </Link>
            </div>
          </div>
        </header>

        {/* ── Hero ── */}
        <section className="mx-auto grid max-w-6xl items-center gap-12 px-4 pb-20 pt-14 sm:px-6 lg:grid-cols-2 lg:pt-20">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-cyan-300/30 bg-cyan-400/10 px-3.5 py-1.5 text-xs font-semibold text-cyan-200">
              <CpuChipIcon className="h-4 w-4" /> New · Liveness anti-spoofing built in
            </div>
            <h1 className="mt-5 text-balance text-4xl font-extrabold leading-[1.05] tracking-tight text-white sm:text-5xl lg:text-6xl">
              Attendance that{' '}
              <span className="bg-gradient-to-r from-cyan-300 via-sky-300 to-fuchsia-300 bg-clip-text text-transparent">
                recognizes you.
              </span>
            </h1>
            <p className="mt-5 max-w-lg text-lg leading-relaxed text-slate-300">
              FaceTrack marks attendance the moment students walk in — synced with
              your school system, guarded by liveness, and proven by signed receipts.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link to="/request-access"
                className="group inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-cyan-400 px-6 py-3.5 font-bold text-slate-950 shadow-[0_8px_40px_-8px_rgba(56,189,248,0.7)] transition hover:brightness-110">
                Request Access <ArrowRightIcon className="h-4 w-4 transition-transform group-hover:translate-x-1" />
              </Link>
              <Link to="/invite"
                className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/5 px-6 py-3.5 font-semibold text-white backdrop-blur transition hover:bg-white/10">
                I have an invite code
              </Link>
            </div>
            <dl className="mt-9 grid max-w-md grid-cols-3 gap-4">
              {[
                ['98.4%', 'match accuracy'],
                ['< 2s', 'per student'],
                ['0', 'queues at the door'],
              ].map(([v, l]) => (
                <div key={l} className="rounded-xl border border-white/10 bg-white/5 px-3 py-3 text-center backdrop-blur">
                  <dt className="text-xl font-extrabold text-white">{v}</dt>
                  <dd className="mt-0.5 text-[11px] text-slate-400">{l}</dd>
                </div>
              ))}
            </dl>
          </div>
          <ScanCard />
        </section>

        {/* ── Hardware & readiness strip ── */}
        <section id="hardware-readiness" aria-label="Hardware and deployment readiness"
          data-testid="hardware-readiness-strip"
          className="section-anchor border-y border-white/10 bg-white/[0.02] py-10">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-cyan-300">
                Hardware &amp; Readiness
              </p>
              <p className="text-xs text-slate-500">
                Start lightweight in one pilot room, scale to camera halls without locking students out.
              </p>
            </div>
            <div className="grid gap-4 md:grid-cols-3">
              {READINESS.map((item) => (
                <div key={item.title}
                  className="flex flex-col gap-2 rounded-2xl border border-white/10 bg-slate-950/60 p-4 backdrop-blur transition-colors hover:border-cyan-300/30">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-cyan-300/30 bg-cyan-400/10 text-cyan-200">
                      <item.icon className="h-5 w-5" />
                    </div>
                    <span className="rounded-full border border-white/10 bg-white/5 px-2 py-0.5 text-[10px] font-medium text-slate-300">
                      {item.badge}
                    </span>
                  </div>
                  <h3 className="text-sm font-bold text-white">{item.title}</h3>
                  <p className="text-xs leading-relaxed text-slate-400">{item.text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ── Features ── */}
        <section id="features" className="section-anchor mx-auto max-w-6xl px-4 py-16 sm:px-6">
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-cyan-300">Why FaceTrack</p>
          <h2 className="mt-2 max-w-xl text-3xl font-extrabold tracking-tight text-white sm:text-4xl">
            Everything after the camera, handled.
          </h2>
          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f) => (
              <div key={f.title}
                className="group rounded-2xl border border-white/10 bg-white/[0.04] p-5 backdrop-blur transition hover:border-cyan-300/40 hover:bg-white/[0.07]">
                <div className={`inline-flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br ${f.tint} shadow-lg`}>
                  <f.icon className="h-5 w-5 text-slate-950" />
                </div>
                <h3 className="mt-3 font-bold text-white">{f.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{f.text}</p>
              </div>
            ))}
          </div>
        </section>

        {/* ── How it works ── */}
        <section id="how" className="section-anchor border-y border-white/10 bg-white/[0.02] py-16">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <p className="text-xs font-bold uppercase tracking-[0.2em] text-cyan-300">How it works</p>
            <h2 className="mt-2 text-3xl font-extrabold tracking-tight text-white sm:text-4xl">Live in a day, not a semester.</h2>
            <div className="mt-8 grid gap-4 md:grid-cols-3">
              {STEPS.map((s) => (
                <div key={s.n} className="relative overflow-hidden rounded-2xl border border-white/10 bg-slate-950/60 p-6">
                  <span className="pointer-events-none absolute -right-2 -top-4 text-[88px] font-extrabold text-white/5">{s.n}</span>
                  <p className="font-mono text-xs font-bold text-cyan-300">{s.n}</p>
                  <h3 className="mt-1.5 text-lg font-bold text-white">{s.title}</h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{s.text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ── Trust CTA ── */}
        <section id="security" className="section-anchor mx-auto max-w-6xl px-4 py-16 sm:px-6">
          <div className="relative overflow-hidden rounded-3xl border border-cyan-300/25 bg-gradient-to-br from-indigo-600/30 via-slate-950 to-cyan-500/20 p-8 text-center sm:p-12">
            <div className="pointer-events-none absolute -left-20 -top-20 h-64 w-64 rounded-full bg-cyan-400/20 blur-[100px] cf-drift-b" aria-hidden="true" />
            <ShieldCheckIcon className="mx-auto h-10 w-10 text-cyan-300" />
            <h2 className="mx-auto mt-4 max-w-xl text-balance text-3xl font-extrabold tracking-tight text-white">
              The system your registrar — and your regulator — will love.
            </h2>
            <p className="mx-auto mt-3 max-w-lg text-slate-300">
              Consent receipts, biometric erasure on demand, and an audit trail
              an inspector can verify. Trust isn’t a page here. It’s the architecture.
            </p>
            <div className="mt-7 flex flex-wrap justify-center gap-3">
              <Link to="/request-access" className="rounded-xl bg-white px-6 py-3 font-bold text-slate-950 transition hover:bg-cyan-100">
                Request Access
              </Link>
              <Link to="/invite" className="rounded-xl border border-white/20 px-6 py-3 font-semibold text-white transition hover:bg-white/10">
                I have an invite code
              </Link>
            </div>
          </div>
        </section>

        {/* ── Footer ── */}
        <footer className="border-t border-white/10 bg-slate-950/60">
          <div className="mx-auto grid max-w-6xl gap-8 px-4 py-12 sm:px-6 md:grid-cols-3">
            <div>
              <Logo />
              <p className="mt-3 max-w-xs text-sm leading-relaxed text-slate-400">
                Attendance that recognizes you. Face recognition attendance for
                schools — synced, guarded, and proven.
              </p>
            </div>
            <nav aria-label="Product">
              <p className="text-xs font-bold uppercase tracking-[0.18em] text-slate-500">Product</p>
              <ul className="mt-3 space-y-2 text-sm font-medium text-slate-300">
                <li><a href="#features" className="transition hover:text-white">Features</a></li>
                <li><a href="#how" className="transition hover:text-white">How it works</a></li>
                <li><a href="#security" className="transition hover:text-white">Trust &amp; security</a></li>
                <li><a href="#hardware-readiness" className="transition hover:text-white">Hardware readiness</a></li>
              </ul>
            </nav>
            <nav aria-label="Access">
              <p className="text-xs font-bold uppercase tracking-[0.18em] text-slate-500">Access</p>
              <ul className="mt-3 space-y-2 text-sm font-medium text-slate-300">
                <li><Link to="/request-access" className="transition hover:text-white">Request Access</Link></li>
                <li><Link to="/invite" className="transition hover:text-white">Redeem Invite Code</Link></li>
                <li><Link to="/login" className="transition hover:text-white">Sign in</Link></li>
              </ul>
            </nav>
          </div>
          <div className="border-t border-white/10">
            <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-2 px-4 py-5 text-xs text-slate-500 sm:flex-row sm:px-6">
              <span>© {new Date().getFullYear()} FaceTrack. Attendance that recognizes you.</span>
              <span className="inline-flex gap-4">
                <Link to="/login" className="transition hover:text-slate-300">Sign in</Link>
                <Link to="/request-access" className="transition hover:text-slate-300">Request Access</Link>
              </span>
            </div>
          </div>
        </footer>
      </div>
    </div>
  );
}
