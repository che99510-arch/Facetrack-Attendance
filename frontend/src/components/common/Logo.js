import React from 'react';
import { Link } from 'react-router-dom';

/**
 * FaceTrack brand mark.
 *
 * One source of truth for the logo used by the landing page, policy pages,
 * the sidebar and the auth layout. The glyph is the FaceTrack eye/scan mark
 * (an aperture-style eye with a focus point); the wordmark pairs "Face" in
 * white with "Track" in the brand accent.
 */
export function LogoMark({ className = 'w-8 h-8' }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" className={className} aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="url(#ft-mark-bg)" />
      <path
        d="M6.2 16c2.1-3.9 5.7-6.2 9.8-6.2s7.7 2.3 9.8 6.2c-2.1 3.9-5.7 6.2-9.8 6.2S8.3 19.9 6.2 16z"
        stroke="#fff" strokeWidth="1.7" strokeLinejoin="round" opacity="0.95"
      />
      <circle cx="16" cy="16" r="3.1" fill="#fff" />
      <circle cx="16" cy="16" r="1.3" fill="#0b1220" />
      <path d="M16 5.2v2.1M16 24.7v2.1M5.2 16h2.1M24.7 16h2.1"
        stroke="#7dd3fc" strokeWidth="1.5" strokeLinecap="round" />
      <defs>
        <linearGradient id="ft-mark-bg" x1="0" y1="0" x2="32" y2="32"
          gradientUnits="userSpaceOnUse">
          <stop stopColor="#2563eb" />
          <stop offset="1" stopColor="#0ea5e9" />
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
