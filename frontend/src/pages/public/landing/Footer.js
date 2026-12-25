import React from 'react';
import { Link } from 'react-router-dom';
import { LogoMark } from '../../../components/common/Logo';

/**
 * Landing-page footer.
 *
 * Only links that resolve to real destinations are included:
 *  - in-page anchors for product sections
 *  - existing public policy routes (/privacy, /terms, /biometric-consent)
 * No placeholder contact details or documentation URLs are invented.
 */
const PRODUCT_LINKS = [
  { label: 'Features', href: '#features' },
  { label: 'How It Works', href: '#how-it-works' },
  { label: 'Integrations', href: '#integrations' },
  { label: 'Security', href: '#security' },
  { label: 'Analytics', href: '#analytics' },
  { label: 'About', href: '#about' },
];

const LEGAL_LINKS = [
  { label: 'Privacy Policy', to: '/privacy' },
  { label: 'Terms of Service', to: '/terms' },
  { label: 'Biometric Consent', to: '/biometric-consent' },
];

export default function Footer() {
  const year = new Date().getFullYear();

  return (
    <footer className="border-t border-slate-800/80 bg-slate-950">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-12 sm:py-14">
        <div className="grid gap-10 md:grid-cols-[1.4fr_1fr_1fr]">
          {/* Brand */}
          <div className="max-w-sm">
            <Link to="/" className="inline-flex items-center gap-2.5" aria-label="FaceTrack home">
              <LogoMark className="w-8 h-8" />
              <span className="font-bold tracking-tight text-lg text-white">
                Face<span className="text-primary-300">Track</span>
              </span>
            </Link>
            <p className="mt-4 text-sm text-slate-400 leading-relaxed">
              Intelligent, policy-driven classroom attendance built on facial recognition and
              seamless School Management System integration.
            </p>
          </div>

          {/* Product */}
          <nav aria-label="Product">
            <h3 className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">
              Product
            </h3>
            <ul className="mt-4 space-y-2.5">
              {PRODUCT_LINKS.map((l) => (
                <li key={l.href}>
                  <a href={l.href}
                    className="text-sm text-slate-400 hover:text-white transition-colors">
                    {l.label}
                  </a>
                </li>
              ))}
            </ul>
          </nav>

          {/* Legal */}
          <nav aria-label="Legal">
            <h3 className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">
              Legal &amp; Privacy
            </h3>
            <ul className="mt-4 space-y-2.5">
              {LEGAL_LINKS.map((l) => (
                <li key={l.to}>
                  <Link to={l.to}
                    className="text-sm text-slate-400 hover:text-white transition-colors">
                    {l.label}
                  </Link>
                </li>
              ))}
              <li>
                <Link to="/login"
                  className="text-sm text-slate-400 hover:text-white transition-colors">
                  Sign In
                </Link>
              </li>
              <li>
                <Link to="/request-access"
                  className="text-sm text-slate-400 hover:text-white transition-colors">
                  Request Access
                </Link>
              </li>
              <li>
                <Link to="/invite"
                  className="text-sm text-slate-400 hover:text-white transition-colors">
                  Invite Code
                </Link>
              </li>
            </ul>
          </nav>
        </div>

        <div className="mt-10 pt-6 border-t border-slate-800/80 flex flex-col sm:flex-row
                        items-center justify-between gap-3">
          <p className="text-xs text-slate-500">
            &copy; {year} FaceTrack. All rights reserved.
          </p>
          <p className="text-xs text-slate-600">
            Attendance intelligence for universities &amp; colleges.
          </p>
        </div>
      </div>
    </footer>
  );
}
