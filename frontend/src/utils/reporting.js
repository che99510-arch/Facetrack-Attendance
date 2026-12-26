/**
 * Reporting helpers (Overview Reports tab).
 *
 * Pure functions kept out of the component so the chart data-shaping is
 * unit-testable without rendering recharts.
 */

export const DEPT_CHART_COLORS = [
  '#38bdf8', '#a78bfa', '#34d399', '#fbbf24', '#fb7185', '#22d3ee',
];

/**
 * Merge the institution trend with per-department series into one row-per-week
 * array for a ComposedChart: { week_start, week_label, sessions,
 * attendance_pct, [deptId]: deptPct }.
 */
export function mergeDepartmentTrends(institutionTrend = [], departments = []) {
  const rows = new Map();
  const ensure = (week) => {
    let row = rows.get(week.week_start);
    if (!row) {
      row = {
        week_start: week.week_start,
        week_label: week.week_label,
        sessions: 0,
        attendance_pct: 0,
      };
      rows.set(week.week_start, row);
    }
    return row;
  };
  (institutionTrend || []).forEach((week) => {
    const row = ensure(week);
    row.sessions = week.sessions || 0;
    row.attendance_pct = week.attendance_pct || 0;
  });
  (departments || []).forEach((dept) => {
    (dept.trend || []).forEach((week) => {
      ensure(week)[dept.id] = week.attendance_pct || 0;
    });
  });
  return [...rows.values()].sort((a, b) =>
    String(a.week_start).localeCompare(String(b.week_start)));
}

/**
 * Week-over-week delta between the last two weeks that have records.
 * Returns { delta, current, previous } or null when there is no basis.
 */
export function computeWeekDelta(trend = []) {
  const withData = (trend || []).filter((w) => (w.total || 0) > 0);
  if (withData.length < 2) return null;
  const previous = withData[withData.length - 2];
  const current = withData[withData.length - 1];
  const delta = Math.round(
    ((current.attendance_pct || 0) - (previous.attendance_pct || 0)) * 10) / 10;
  return { delta, current, previous };
}
