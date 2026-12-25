import React from 'react';
import { Link } from 'react-router-dom';

/**
 * FaceTrack brand mark — "Constellation Face".
 *
 * One source of truth for the logo used by the landing page, policy pages,
 * the sidebar and the auth layout. The glyph abstracts face recognition:
 * five facial landmark dots joined by arcs inside a scan tile. The wordmark
 * pairs "Face" in white with "Track" in the brand accent.
 */
export function LogoMark({ className = 'w-8 h-8' }) {
  return (
    <svg viewBox="0 0 40 40" fill="none" className={className} aria-hidden="true">
      <rect width="40" height="40" rx="12" fill="url(#ft-mark-bg)" />
      <rect x="1" y="1" width="38" height="38" rx="11" stroke="#fff" strokeOpacity="0.25" />
      <circle cx="20" cy="20" r="10.5" stroke="#fff" strokeWidth="1.6" opacity="0.9" />
      <path d="M11 15.5c2.5-3.4 5.5-5 9-5s6.5 1.6 9 5" stroke="#bae6fd" strokeWidth="1.2" opacity="0.7" />
      <path d="M11 24.5c2.5 3.4 5.5 5 9 5s6.5-1.6 9-5" stroke="#bae6fd" strokeWidth="1.2" opacity="0.7" />
      <circle cx="16" cy="17.5" r="1.7" fill="#fff" />
      <circle cx="24" cy="17.5" r="1.7" fill="#fff" />
      <circle cx="20" cy="21.5" r="1.4" fill="#bae6fd" />
      <path d="M16.5 25.5c1-1 2.2-1.5 3.5-1.5s2.5 0.5 3.5 1.5" stroke="#fff" strokeWidth="1.5" strokeLinecap="round" />
      <path d="M8 8.5h5M8 8.5v5M32 31.5h-5M32 31.5v-5" stroke="#7dd3fc" strokeWidth="1.8" strokeLinecap="round" />
      <defs>
        <linearGradient id="ft-mark-bg" x1="0" y1="0" x2="40" y2="40"
          gradientUnits="userSpaceOnUse">
          <stop stopColor="#4f46e5" />
          <stop offset="0.55" stopColor="#2563eb" />
          <stop offset="1" stopColor="#0891b2" />
        </linearGradient>
      </defs>
    </svg>
  );
}

/**
 * Full logo lockup. `to` defaults to the landing page.
 * `size` controls the mark; the wordmark scales alongside.
 */
export default function Logo({ to = '/', size = 'md', className = '', dark = false }) {
  const mark = { sm: 'w-7 h-7', md: 'w-8 h-8', lg: 'w-9 h-9' }[size] || 'w-8 h-8';
  const text = { sm: 'text-base', md: 'text-lg', lg: 'text-xl' }[size] || 'text-lg';
  const track = dark ? 'text-primary-400' : 'text-primary-300';
  return (
    <Link to={to} className={`inline-flex items-center gap-2.5 ${className}`}
      aria-label="FaceTrack home">
      <LogoMark className={mark} />
      <span className={`font-bold tracking-tight ${text} text-white`}>
        Face<span className={track}>Track</span>
      </span>
    </Link>
  );
}
