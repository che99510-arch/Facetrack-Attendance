import React, { useEffect, useRef, useState } from 'react';

/**
 * Landing-page primitives (no external animation library).
 *
 *  - `useInView` / `Reveal`: one-shot scroll-triggered reveal that respects
 *    `prefers-reduced-motion` (content is shown immediately, no transition).
 *  - `Section`: consistent vertical rhythm + max-width + anchor id.
 *  - `Eyebrow`: small uppercase label above section headings.
 */

export function usePrefersReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return undefined;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReduced(mq.matches);
    update();
    if (mq.addEventListener) mq.addEventListener('change', update);
    else mq.addListener(update);
    return () => {
      if (mq.removeEventListener) mq.removeEventListener('change', update);
      else mq.removeListener(update);
    };
  }, []);
  return reduced;
}

export function useInView(options = {}) {
  const ref = useRef(null);
  const [inView, setInView] = useState(false);
  const { threshold = 0.15, rootMargin = '0px 0px -10% 0px', once = true } = options;

  useEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    if (typeof IntersectionObserver === 'undefined') {
      setInView(true);
      return undefined;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            setInView(true);
            if (once) observer.unobserve(entry.target);
          } else if (!once) {
            setInView(false);
          }
        });
      },
      { threshold, rootMargin }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [threshold, rootMargin, once]);

  return [ref, inView];
}

/**
 * Wraps children and fades/slides them in the first time they scroll into
 * view. `delay` (ms) lets sibling cards stagger.
 */
export function Reveal({ children, delay = 0, className = '', as: Tag = 'div' }) {
  const reduced = usePrefersReducedMotion();
  const [ref, inView] = useInView();

  const style = reduced
    ? undefined
    : {
        opacity: inView ? 1 : 0,
        transform: inView ? 'translateY(0)' : 'translateY(20px)',
        transition: `opacity 0.7s cubic-bezier(0.22,1,0.36,1) ${delay}ms, transform 0.7s cubic-bezier(0.22,1,0.36,1) ${delay}ms`,
      };

  return (
    <Tag ref={ref} style={style} className={className}>
      {children}
    </Tag>
  );
}

export function Section({ id, className = '', children, containerClassName = '' }) {
  return (
    <section id={id} className={`section-anchor py-20 sm:py-24 ${className}`}>
      <div className={`max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 ${containerClassName}`}>
        {children}
      </div>
    </section>
  );
}

export function Eyebrow({ children, className = '' }) {
  return (
    <span className={`inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.18em] text-primary-300 ${className}`}>
      <span className="w-6 h-px bg-primary-400/70" aria-hidden="true" />
      {children}
    </span>
  );
}

export function SectionHeading({ eyebrow, title, description, center = false, className = '' }) {
  return (
    <div className={`${center ? 'text-center mx-auto max-w-2xl' : 'max-w-2xl'} ${className}`}>
      {eyebrow && <Eyebrow className={center ? 'justify-center' : ''}>{eyebrow}</Eyebrow>}
      <h2 className="mt-4 text-3xl sm:text-4xl font-bold tracking-tight text-white text-balance">
        {title}
      </h2>
      {description && (
        <p className="mt-4 text-base sm:text-lg text-slate-400 leading-relaxed">
          {description}
        </p>
      )}
    </div>
  );
}
