import React, { useEffect } from 'react';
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

/**
 * FaceTrack public welcome / landing page.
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
