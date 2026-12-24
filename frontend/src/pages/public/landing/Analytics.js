import React from 'react';
import { Section, SectionHeading, Reveal, useInView } from './LandingPrimitives';

// Illustrative figures — explicitly demonstration data, not real statistics.
const TREND = [
  { label: 'W1', value: 78 },
  { label: 'W2', value: 84 },
  { label: 'W3', value: 81 },
  { label: 'W4', value: 89 },
  { label: 'W5', value: 92 },
  { label: 'W6', value: 88 },
  { label: 'W7', value: 94 },
  { label: 'W8', value: 91 },
];

const DEPARTMENTS = [
  { name: 'Computer Science', value: 92 },
  { name: 'Engineering', value: 86 },
  { name: 'Business', value: 79 },
  { name: 'Sciences', value: 88 },
];

const KPIS = [
  { label: 'Attendance rate', value: '91%', accent: 'text-green-400' },
  { label: 'Students present', value: '412', accent: 'text-primary-300' },
  { label: 'Students absent', value: '38', accent: 'text-red-400' },
  { label: 'Late arrivals', value: '24', accent: 'text-amber-400' },
];

function TrendChart() {
  const [ref, inView] = useInView({ threshold: 0.3 });
  const max = 100;

  return (
    <div ref={ref} className="flex items-end gap-2 sm:gap-3 h-44">
      {TREND.map((d, i) => (
        <div key={d.label} className="flex-1 flex flex-col items-center gap-1.5">
          <span className="text-[10px] font-mono text-slate-400">{d.value}</span>
          <div className="w-full h-full flex items-end">
            <div
              className="w-full rounded-t-md bg-gradient-to-t from-primary-700 to-primary-400 origin-bottom transition-[height] duration-700 ease-out"
              style={{
                height: inView ? `${(d.value / max) * 100}%` : '0%',
                transitionDelay: `${i * 60}ms`,
              }}
            />
          </div>
          <span className="text-[10px] text-slate-500">{d.label}</span>
        </div>
      ))}
    </div>
  );
}

export default function Analytics() {
  return (
    <Section id="analytics">
      <SectionHeading
        center
        eyebrow="Analytics"
        title="See classroom participation at a glance"
        description="Turn raw session data into trends, comparisons and early warnings that help staff act before students fall behind."
      />

      <Reveal className="mt-14">
        <div className="relative rounded-2xl bg-slate-900/80 border border-slate-700/70 shadow-2xl shadow-slate-950/50 p-5 sm:p-7">
          {/* demonstration badge */}
          <div className="absolute top-4 right-4 text-[10px] px-2 py-0.5 rounded-full
                          bg-slate-800 border border-slate-700 text-slate-400">
            Demonstration data
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-6">
            {KPIS.map((k) => (
              <div key={k.label} className="rounded-xl bg-slate-950/60 border border-slate-800 px-4 py-3">
                <p className="text-[11px] text-slate-500">{k.label}</p>
                <p className={`text-xl sm:text-2xl font-bold mt-0.5 ${k.accent}`}>{k.value}</p>
              </div>
            ))}
          </div>

          <div className="grid lg:grid-cols-[1.4fr_1fr] gap-6">
            {/* trend */}
            <div className="rounded-xl bg-slate-950/40 border border-slate-800 p-4 sm:p-5">
              <div className="flex items-center justify-between mb-4">
                <p className="text-sm font-semibold text-white">Attendance trend</p>
                <span className="text-[11px] text-slate-500">last 8 weeks · %</span>
              </div>
              <TrendChart />
            </div>

            {/* department comparison */}
            <div className="rounded-xl bg-slate-950/40 border border-slate-800 p-4 sm:p-5">
              <div className="flex items-center justify-between mb-4">
                <p className="text-sm font-semibold text-white">By department</p>
                <span className="text-[11px] text-slate-500">avg %</span>
              </div>
              <div className="space-y-4">
                {DEPARTMENTS.map((d) => (
                  <div key={d.name}>
                    <div className="flex items-center justify-between text-xs mb-1.5">
                      <span className="text-slate-300">{d.name}</span>
                      <span className="font-mono text-slate-400">{d.value}%</span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
                      <div className="h-full rounded-full bg-gradient-to-r from-primary-600 to-accent-400"
                        style={{ width: `${d.value}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <p className="mt-4 text-[11px] text-slate-500">
            All figures on this preview are illustrative demonstration data and do not represent
            any real institution.
          </p>
        </div>
      </Reveal>
    </Section>
  );
}
