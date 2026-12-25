import {
  getDefaultRoute,
  getNavForUser,
  isAllowedNextPath,
  LECTURER_PORTAL_ROLES,
  WORKSPACE_ROLES,
  WORKSPACE_TAB_GUARDS,
} from './roleRoutes';

describe('roleRoutes — Phase 1 routing & RBAC stabilization', () => {
  test('getDefaultRoute accepts a full user object and never returns /dept', () => {
    expect(getDefaultRoute({ role: 'super_admin' })).toBe('/platform');
    expect(getDefaultRoute({ role: 'school_admin' })).toBe('/app/overview');
    expect(getDefaultRoute({ role: 'department_admin' })).toBe('/app/overview');
    expect(getDefaultRoute({ role: 'lecturer' })).toBe('/app/sessions');
    expect(getDefaultRoute({ role: 'attendance_officer' })).toBe('/app/sessions');
    expect(getDefaultRoute({ role: 'technical_operator' })).toBe('/app/devices');
    expect(getDefaultRoute({ role: 'student' })).toBe('/student/enrollment');
    expect(getDefaultRoute(null)).toBe('/login');
  });

  test('getDefaultRoute remains backwards-compatible with role strings', () => {
    expect(getDefaultRoute('department_admin')).toBe('/app/overview');
    expect(getDefaultRoute('technical_operator')).toBe('/app/devices');
    expect(getDefaultRoute('unknown_role')).toBe('/login');
  });

  test('getDefaultRoute respects narrowed staff permissions', () => {
    expect(getDefaultRoute({
      role: 'lecturer',
      permissions: { can_start_sessions: false, can_verify_attendance: true },
    })).toBe('/app/sessions/verification');

    expect(getDefaultRoute({
      role: 'technical_operator',
      permissions: { can_manage_devices: false, can_manage_compliance: true },
    })).toBe('/app/compliance');
  });

  test('technical_operator is strictly excluded from lecturer portal roles and paths', () => {
    expect(LECTURER_PORTAL_ROLES).not.toContain('technical_operator');
    const techOp = {
      role: 'technical_operator',
      permissions: { can_manage_devices: true, can_manage_compliance: true },
    };
    expect(isAllowedNextPath(techOp, '/lecturer/sessions')).toBe(false);
    expect(isAllowedNextPath(techOp, '/lecturer/approvals')).toBe(false);
    expect(isAllowedNextPath(techOp, '/app/devices')).toBe(true);
  });

  test('isAllowedNextPath allows /dept redirect without loops and blocks cross-role paths', () => {
    const deptAdmin = {
      role: 'department_admin',
      permissions: { can_start_sessions: true, can_verify_attendance: true },
    };
    const student = { role: 'student', permissions: {} };

    expect(isAllowedNextPath(deptAdmin, '/dept')).toBe(true);
    expect(isAllowedNextPath(deptAdmin, '/admin/department')).toBe(true);
    expect(isAllowedNextPath({ role: 'school_admin' }, '/onboarding/pending')).toBe(true);
    expect(isAllowedNextPath(student, '/platform')).toBe(false);
    expect(isAllowedNextPath(student, '//evil.example')).toBe(false);
  });

  test('Pre-Phase-2 check: department_admin and technical_operator align on /app/overview and /app/devices with zero extra redirect hops', () => {
    const deptAdmin = {
      role: 'department_admin',
      permissions: { can_start_sessions: true, can_verify_attendance: true, can_view_reports: true },
    };
    const techOp = {
      role: 'technical_operator',
      permissions: { can_manage_devices: true, can_manage_compliance: true },
    };

    // Default routes match workspace routes & sidebar entries directly
    expect(getDefaultRoute(deptAdmin)).toBe('/app/overview');
    expect(WORKSPACE_ROLES.overview).toContain('department_admin');
    expect(getNavForUser(deptAdmin).map(item => item.to)).toContain('/app/overview');
    expect(WORKSPACE_TAB_GUARDS['/app/overview'].map(t => t.key)).toContain('overview');

    expect(getDefaultRoute(techOp)).toBe('/app/devices');
    expect(WORKSPACE_ROLES.devices).toContain('technical_operator');
    expect(getNavForUser(techOp).map(item => item.to)).toContain('/app/devices');
    expect(WORKSPACE_TAB_GUARDS['/app/devices'].map(t => t.key)).toContain('integrations');
  });
});
