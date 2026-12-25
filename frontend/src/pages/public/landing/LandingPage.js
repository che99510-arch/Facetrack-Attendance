import React, { useEffect } from 'react';
import {
  VideoCameraIcon, SignalIcon, ClipboardDocumentCheckIcon,
} from '@heroicons/react/24/outline';
import LandingNav from './LandingNav';
import Hero from './Hero';
import Features from './Features';
import HowItWorks from './HowItWorks';
import Technology from './Technology';
import Integrations from './Integrations';
import Policies from './Policies';
import Security from './Security';
import Analytics from './Analytics';
import About from './About';
import FinalCTA from './FinalCTA';
import Footer from './Footer';

const HARDINESS_ITEMS = [
  {
    icon: VideoCameraIcon,
    badge: 'Start in minutes',
    title: 'USB Webcam Pilot',
    description:
      'Run a live pilot in a single classroom with a laptop or USB webcam at 1–2 FPS — zero NVR, cabling, or dedicated GPU required.',
  },
  {
    icon: SignalIcon,
    badge: 'Multi-hall ready',
    title: 'PoE / RTSP Camera Halls',
    description:
      'Scale across large lecture halls using PoE IP cameras (RTSP) and FaceTrack edge agents with automated health monitoring and frame deduplication.',
  },
  {
    icon: ClipboardDocumentCheckIcon,
    badge: 'Inclusive & compliant',
    title: 'Non-Biometric Fallback',
    description:
      'Lecturer manual verification, SMS/CSV roster sync, and student opt-out with deletion receipts guarantee attendance always runs.',
  },
];

function HardwareReadinessStrip() {
  return (
    <section
      id="hardware-readiness"
      aria-label="Hardware and deployment readiness"
      className="border-y border-slate-800/80 bg-slate-900/50 py-8 sm:py-10"
      data-testid="hardware-readiness-strip"
    >
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-5">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-primary-300">
            Hardware &amp; Readiness
          </p>
          <p className="text-xs text-slate-500">
            Start lightweight in one pilot room, scale to camera halls without locking students out.
          </p>
        </div>
        <div className="grid gap-4 md:grid-cols-3">
          {HARDINESS_ITEMS.map((item) => (
            <div
              key={item.title}
              className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 flex flex-col gap-2
                         hover:border-slate-700 transition-colors"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="w-9 h-9 rounded-lg bg-primary-600/15 border border-primary-500/30
                                flex items-center justify-center text-primary-300 shrink-0">
                  <item.icon className="w-5 h-5" />
                </div>
                <span className="text-[10px] font-medium px-2 py-0.5 rounded-full
                                 bg-slate-800 border border-slate-700 text-slate-300">
                  {item.badge}
                </span>
              </div>
              <h3 className="text-sm font-semibold text-white">{item.title}</h3>
              <p className="text-xs text-slate-400 leading-relaxed">{item.description}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

/**
 * FaceTrack public welcome / landing page (preserves the 15-file landing structure).
 *
 * Route: "/" (public — works for visitors and signed-in users alike; it does
 * not touch auth state or redirect).
 */
export default function LandingPage() {
  // Ensure in-page anchor navigation always starts from the top of the page
  // when the route is first mounted.
  useEffect(() => {
    if (typeof window !== 'undefined' && window.location.hash) {
      const id = window.location.hash.slice(1);
      const el = document.getElementById(id);
      if (el) el.scrollIntoView();
    }
  }, []);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 antialiased selection:bg-primary-500/30">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[60]
                   focus:px-4 focus:py-2 focus:rounded-lg focus:bg-primary-600 focus:text-white
                   focus:text-sm focus:font-semibold"
      >
        Skip to content
      </a>

      <LandingNav />

      <main id="main-content">
        <Hero />
        <HardwareReadinessStrip />
        <Features />
        <HowItWorks />
        <Technology />
        <Integrations />
        <Policies />
        <Security />
        <Analytics />
        <About />
        <FinalCTA />
      </main>

      <Footer />
    </div>
  );
}
