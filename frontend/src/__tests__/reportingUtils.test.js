import {
  DEPT_CHART_COLORS, mergeDepartmentTrends, computeWeekDelta,
} from '../utils/reporting';

describe('reporting utils — department overlay + week delta', () => {
  test('mergeDepartmentTrends joins institution and department series by week', () => {
    const institution = [
      { week_start: '2026-12-14', week_label: 'Dec 14', sessions: 3, attendance_pct: 80.0 },
      { week_start: '2026-12-21', week_label: 'Dec 21', sessions: 2, attendance_pct: 90.0 },
    ];
    const departments = [
      {
        id: 'dept-a', code: 'CS',
        trend: [
          { week_start: '2026-12-14', week_label: 'Dec 14', attendance_pct: 75.0 },
          { week_start: '2026-12-21', week_label: 'Dec 21', attendance_pct: 95.0 },
        ],
      },
      {
        id: 'dept-b', code: 'MA',
        trend: [
          { week_start: '2026-12-21', week_label: 'Dec 21', attendance_pct: 50.0 },
        ],
      },
    ];
    const rows = mergeDepartmentTrends(institution, departments);
    expect(rows).toEqual([
      {
        week_start: '2026-12-14', week_label: 'Dec 14',
        sessions: 3, attendance_pct: 80.0, 'dept-a': 75.0,
      },
      {
        week_start: '2026-12-21', week_label: 'Dec 21',
        sessions: 2, attendance_pct: 90.0, 'dept-a': 95.0, 'dept-b': 50.0,
      },
    ]);
  });

  test('mergeDepartmentTrends tolerates missing series', () => {
    expect(mergeDepartmentTrends([], [])).toEqual([]);
    expect(mergeDepartmentTrends(undefined, undefined)).toEqual([]);
    const rows = mergeDepartmentTrends([], [
      { id: 'dept-a', trend: [{ week_start: 'w1', week_label: 'W1', attendance_pct: 10 }] },
    ]);
    expect(rows).toEqual([
      { week_start: 'w1', week_label: 'W1', sessions: 0, attendance_pct: 0, 'dept-a': 10 },
    ]);
  });

  test('computeWeekDelta compares the last two weeks with records', () => {
    expect(computeWeekDelta([])).toBeNull();
    expect(computeWeekDelta([{ attendance_pct: 80, total: 5 }])).toBeNull();
    // Zero-record weeks are skipped, not treated as 0%.
    const delta = computeWeekDelta([
      { week_label: 'Dec 07', attendance_pct: 70.0, total: 10 },
      { week_label: 'Dec 14', attendance_pct: 0.0, total: 0 },
      { week_label: 'Dec 21', attendance_pct: 82.5, total: 8 },
    ]);
    expect(delta.delta).toBe(12.5);
    expect(delta.current.week_label).toBe('Dec 21');
    expect(delta.previous.week_label).toBe('Dec 07');
  });

  test('department palette has distinct entries', () => {
    expect(new Set(DEPT_CHART_COLORS).size).toBe(DEPT_CHART_COLORS.length);
    expect(DEPT_CHART_COLORS.length).toBeGreaterThanOrEqual(4);
  });
});
