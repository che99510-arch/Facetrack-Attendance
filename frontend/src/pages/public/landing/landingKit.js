import React, { useEffect, useRef, useState } from 'react';

/**
 * Landing page motion kit — lightweight, dependency-free animation
 * primitives (canvas particle field + reduced-motion hook). All motion
 * also respects `prefers-reduced-motion` via the `cf-` CSS guard.
 */

export function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return undefined;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setReduced(mq.matches);
    const onChange = (e) => setReduced(e.matches);
    if (mq.addEventListener) mq.addEventListener('change', onChange);
    return () => { if (mq.removeEventListener) mq.removeEventListener('change', onChange); };
  }, []);
  return reduced;
}

export function ParticleField({
  colors = ['#38bdf8', '#818cf8', '#e879f9'],
  count = 70,
  links = true,
  speed = 0.35,
  className = '',
}) {
  const ref = useRef(null);
  const reduced = useReducedMotion();

  useEffect(() => {
    if (reduced) return undefined;
    const canvas = ref.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined; // no 2D canvas (e.g. jsdom, rare browsers)
    let raf = 0;
    let w = 0;
    let h = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      w = Math.max(rect.width, 1);
      h = Math.max(rect.height, 1);
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    window.addEventListener('resize', resize);

    const dots = Array.from({ length: count }, () => ({
      x: Math.random() * w,
      y: Math.random() * h,
      vx: (Math.random() - 0.5) * speed,
      vy: (Math.random() - 0.5) * speed,
      r: 1 + Math.random() * 1.8,
      c: colors[Math.floor(Math.random() * colors.length)],
    }));

    const LINK_DIST = 110;
    const step = () => {
      if (document.hidden) { raf = requestAnimationFrame(step); return; }
      ctx.clearRect(0, 0, w, h);
      for (const d of dots) {
        d.x += d.vx; d.y += d.vy;
        if (d.x < -8) d.x = w + 8; if (d.x > w + 8) d.x = -8;
        if (d.y < -8) d.y = h + 8; if (d.y > h + 8) d.y = -8;
      }
      if (links) {
        for (let i = 0; i < dots.length; i += 1) {
          for (let j = i + 1; j < dots.length; j += 1) {
            const a = dots[i]; const b = dots[j];
            const dx = a.x - b.x; const dy = a.y - b.y;
            const dist = Math.hypot(dx, dy);
            if (dist < LINK_DIST) {
              ctx.strokeStyle = `${a.c}${Math.round((1 - dist / LINK_DIST) * 40).toString(16).padStart(2, '0')}`;
              ctx.lineWidth = 1;
              ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
            }
          }
        }
      }
      for (const d of dots) {
        ctx.fillStyle = d.c;
        ctx.globalAlpha = 0.85;
        ctx.beginPath(); ctx.arc(d.x, d.y, d.r, 0, Math.PI * 2); ctx.fill();
      }
      ctx.globalAlpha = 1;
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(raf); window.removeEventListener('resize', resize); };
  }, [reduced, count, speed, links, colors]);

  return (
    <canvas ref={ref} aria-hidden="true"
      className={`pointer-events-none absolute inset-0 h-full w-full ${className}`} />
  );
}
