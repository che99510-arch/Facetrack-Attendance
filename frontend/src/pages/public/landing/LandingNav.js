import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bars3Icon, XMarkIcon } from '@heroicons/react/24/outline';
import Logo from '../../../components/common/Logo';
import { NAV_LINKS } from './landingData';

/**
 * Sticky top navigation for the landing page.
 *  - Tracks the section currently in view to highlight the active link.
 *  - Collapses to a slide-down menu on small screens.
 *  - Sign In → /login, Invite Code → /invite, Request Access → /request-access.
 */
export default function LandingNav() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState('home');

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return undefined;
    const sections = NAV_LINKS
      .map((l) => document.getElementById(l.id))
      .filter(Boolean);
    if (sections.length === 0) return undefined;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((e) => e.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio);
        if (visible[0]) setActive(visible[0].target.id);
      },
      { rootMargin: '-40% 0px -50% 0px', threshold: [0.1, 0.3, 0.6] }
    );
    sections.forEach((s) => observer.observe(s));
    return () => observer.disconnect();
  }, []);

  // Lock body scroll while the mobile menu is open.
  useEffect(() => {
    document.body.style.overflow = open ? 'hidden' : '';
    return () => { document.body.style.overflow = ''; };
  }, [open]);

  const linkClass = (id) =>
    `px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
      active === id
        ? 'text-white bg-slate-800/70'
        : 'text-slate-400 hover:text-white hover:bg-slate-800/50'
    }`;

  return (
    <header
      className={`fixed top-0 inset-x-0 z-50 transition-all duration-300 ${
        scrolled
          ? 'bg-slate-950/85 backdrop-blur-xl border-b border-slate-800/80 shadow-lg shadow-slate-950/30'
          : 'bg-transparent border-b border-transparent'
      }`}
    >
      <nav className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between"
        aria-label="Primary">
        <Logo to="/" />

        {/* Desktop links */}
        <div className="hidden lg:flex items-center gap-1">
          {NAV_LINKS.map((l) => (
            <a key={l.id} href={`#${l.id}`} className={linkClass(l.id)}
              aria-current={active === l.id ? 'page' : undefined}>
              {l.label}
            </a>
          ))}
        </div>

        {/* Desktop actions */}
        <div className="hidden lg:flex items-center gap-2.5">
          <Link to="/login"
            className="px-3.5 py-2 rounded-lg text-sm font-medium text-slate-200 hover:text-white hover:bg-slate-800/60 transition-colors">
            Sign In
          </Link>
          <Link to="/invite"
            className="px-3.5 py-2 rounded-lg text-sm font-medium text-primary-300 hover:text-primary-200 border border-primary-500/30 hover:border-primary-400/60 bg-primary-500/5 transition-colors">
            Invite Code
          </Link>
          <Link to="/request-access"
            className="px-4 py-2 rounded-lg text-sm font-semibold text-white bg-primary-600 hover:bg-primary-500 shadow-lg shadow-primary-600/25 transition-colors">
            Request Access
          </Link>
        </div>

        {/* Mobile toggle */}
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="lg:hidden p-2 -mr-2 rounded-lg text-slate-300 hover:text-white hover:bg-slate-800/60 transition-colors"
          aria-label={open ? 'Close menu' : 'Open menu'}
          aria-expanded={open}
          aria-controls="mobile-menu"
        >
          {open ? <XMarkIcon className="w-6 h-6" /> : <Bars3Icon className="w-6 h-6" />}
        </button>
      </nav>

      {/* Mobile menu */}
      {open && (
        <div id="mobile-menu"
          className="lg:hidden bg-slate-950/97 backdrop-blur-xl border-t border-slate-800/80 animate-fade-in">
          <div className="px-4 py-4 space-y-1">
            {NAV_LINKS.map((l) => (
              <a
                key={l.id}
                href={`#${l.id}`}
                onClick={() => setOpen(false)}
                className={`block px-3 py-2.5 rounded-lg text-base font-medium transition-colors ${
                  active === l.id
                    ? 'text-white bg-slate-800/70'
                    : 'text-slate-300 hover:text-white hover:bg-slate-800/50'
                }`}
              >
                {l.label}
              </a>
            ))}
            <div className="pt-3 mt-2 border-t border-slate-800 flex flex-col gap-2">
              <Link to="/login" onClick={() => setOpen(false)}
                className="px-4 py-2.5 rounded-lg text-center text-sm font-medium text-slate-200 bg-slate-800/70 hover:bg-slate-800 transition-colors">
                Sign In
              </Link>
              <Link to="/invite" onClick={() => setOpen(false)}
                className="px-4 py-2.5 rounded-lg text-center text-sm font-medium text-primary-300 border border-primary-500/30 hover:bg-primary-500/10 transition-colors">
                Invite Code
              </Link>
              <Link to="/request-access" onClick={() => setOpen(false)}
                className="px-4 py-2.5 rounded-lg text-center text-sm font-semibold text-white bg-primary-600 hover:bg-primary-500 transition-colors">
                Request Access
              </Link>
            </div>
          </div>
        </div>
      )}
    </header>
  );
}
