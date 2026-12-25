/**
 * Stage 4 + Stage 5 — permission-driven routing + navigation registry.
 *
 * Stage 5 consolidated the dashboard into five workspaces:
 *   /app/overview    — dashboard KPIs, quick actions, attention queue
 *   /app/sessions    — sessions, verification queue, attendance records
 *   /app/academic    — 4 tabs: students, courses, timetables, policies
 *   /app/devices     — cameras + integrations (connectors, sync runs)
 *   /app/compliance  — data protection, audit logs, system health
 *
 * Platform super-admin keeps /platform/*, students keep /student/*.
 * Every legacy /admin/* and /lecturer/* path still resolves (renders the
 * same workspace page) so existing links and bookmarks keep working.
 *
 * One source of truth for:
 *   - which permission flag (or role list) guards each route
 *   - where each role lands after login
 *   - which sidebar entries a user sees
 *
 * The backend remains the authority: every flag here mirrors a
 * ``User.effective_can_*`` property returned in ``user.permissions`` by
 * ``/api/v1/users/me/``. This module only keeps the UI from advertising
 * doors the user cannot open.
 */

export const FALLBACK_ROUTE = '/login';

/** Role → default landing route. Never points at an unmounted route (incl. /dept). */
const ROLE_ROUTES = {
  super_admin: '/platform',
  school_admin: '/app/overview',
  // department_admin has no dedicated /dept hierarchy: it works inside the
  // same five workspaces, scoped server-side to its department.
  department_admin: '/app/overview',
  lecturer: '/app/sessions',
  attendance_officer: '/app/sessions',
  technical_operator: '/app/devices',
  student: '/student/enrollment',
};

/**
 * Effective permission flags for a user object from the auth store.
 * ``user.permissions`` comes from the API; if absent (older payload) we
 * derive the role defaults so the UI never flashes an empty nav.
 */
export function getPermissions(user) {
  if (!user) return {};
  if (user.permissions && typeof user.permissions === 'object') {
    return user.permissions;
  }
  const role = user.role;
  const admin = ['super_admin', 'school_admin', 'department_admin'];
  const sessions = [...admin, 'lecturer', 'attendance_officer'];
  return {
    can_start_sessions: sessions.includes(role),
    can_verify_attendance: sessions.includes(role),
    can_override_attendance: [...admin, 'attendance_officer'].includes(role),
    can_view_reports: sessions.includes(role),
    can_manage_devices: ['super_admin', 'school_admin', 'technical_operator'].includes(role),
    can_manage_integrations: ['super_admin', 'school_admin', 'technical_operator'].includes(role),
    can_manage_compliance: [...admin, 'technical_operator'].includes(role),
    can_manage_staff: admin.includes(role),
  };
}

export function hasPermission(user, flag) {
  if (!user) return false;
  if (user.role === 'super_admin') return true;
  return !!getPermissions(user)[flag];
}

/**
 * Resolve the default landing route from a ``user`` object (preferred) or a
 * legacy role string. Never returns ``/dept`` or an unauthorized route.
 */
export function getDefaultRoute(userOrRole) {
  if (!userOrRole) return FALLBACK_ROUTE;
  if (typeof userOrRole === 'string') {
    return ROLE_ROUTES[userOrRole] || FALLBACK_ROUTE;
  }
  const user = userOrRole;
  const role = user.role;
  if (!role) return FALLBACK_ROUTE;

  // Permission-aware landing for staff whose granular flags may be narrowed.
  if (role === 'lecturer' || role === 'attendance_officer') {
    if (hasPermission(user, 'can_start_sessions')) return '/app/sessions';
    if (hasPermission(user, 'can_verify_attendance')) return '/app/sessions/verification';
    if (hasPermission(user, 'can_view_reports')) return '/app/overview/reports';
    return '/forbidden';
  }
  if (role === 'technical_operator') {
    if (hasPermission(user, 'can_manage_devices')) return '/app/devices';
    if (hasPermission(user, 'can_manage_compliance')) return '/app/compliance';
    return '/forbidden';
  }

  return ROLE_ROUTES[role] || FALLBACK_ROUTE;
}

export const ROLE_LABELS = {
  super_admin: 'Platform Super Admin',
  school_admin: 'School Admin',
  department_admin: 'Department Admin',
  lecturer: 'Lecturer',
  attendance_officer: 'Attendance Officer',
  technical_operator: 'Technical Operator',
  student: 'Student',
};

/** Role-group route guards (kept for the existing RoleRoute API). */
export const PLATFORM_ROLES = ['super_admin'];
export const SCHOOL_ADMIN_ROLES = ['super_admin', 'school_admin', 'department_admin'];
/** Roles allowed into lecturer / session portal routes — technical_operator strictly excluded. */
export const LECTURER_PORTAL_ROLES = [
  'super_admin', 'school_admin', 'department_admin',
  'lecturer', 'attendance_officer',
];
/** Legacy non-student staff roles (kept for backward compatibility; excludes technical_operator from lecturer routes). */
export const STAFF_ROLES = [
  'super_admin', 'school_admin', 'department_admin',
  'lecturer', 'attendance_officer', 'technical_operator',
];
export const STUDENT_ROLES = ['student'];

/**
 * Which roles may enter each workspace at all. Individual capabilities
 * inside a workspace are still gated per-route / per-nav-entry below.
 */
export const WORKSPACE_ROLES = {
  overview: ['super_admin', 'school_admin', 'department_admin'],
  sessions: ['super_admin', 'school_admin', 'department_admin',
             'lecturer', 'attendance_officer'],
  academic: ['super_admin', 'school_admin', 'department_admin'],
  devices: ['super_admin', 'school_admin', 'department_admin', 'technical_operator'],
  compliance: ['super_admin', 'school_admin', 'department_admin', 'technical_operator'],
};

/**
 * Per-tab guards for the workspaces that have tabs. A tab is only shown
 * when the user satisfies both the workspace role list and the tab's
 * permission flag.
 */
export const WORKSPACE_TAB_GUARDS = {
  '/app/overview': [
    { key: 'overview', label: 'Overview' },
    { key: 'reports', label: 'Reports', perm: 'can_view_reports' },
  ],
  '/app/sessions': [
    { key: 'sessions', label: 'Sessions' },
    { key: 'verification', label: 'Verification Queue', perm: 'can_verify_attendance' },
    { key: 'records', label: 'Attendance Records', perm: 'can_override_attendance' },
  ],
  '/app/academic': [
    { key: 'setup', label: 'Setup & Org Tree' },
    { key: 'connectors', label: 'SMS & Sync' },
    { key: 'roster', label: 'Roster & Bulk ZIP' },
    { key: 'timetables', label: 'Timetables & Rooms' },
    { key: 'policies', label: 'Policies' },
    { key: 'staff', label: 'Staff & Invitations', perm: 'can_manage_staff' },
  ],
  '/academics': [
    { key: 'setup', label: 'Setup & Org Tree' },
    { key: 'connectors', label: 'SMS & Sync' },
    { key: 'roster', label: 'Roster & Bulk ZIP' },
    { key: 'timetables', label: 'Timetables & Rooms' },
    { key: 'policies', label: 'Policies' },
    { key: 'staff', label: 'Staff & Invitations', perm: 'can_manage_staff' },
  ],
  '/app/devices': [
    { key: 'cameras', label: 'Cameras', perm: 'can_manage_devices' },
    { key: 'classrooms', label: 'Classrooms', perm: 'can_manage_devices' },
    { key: 'diagnostics', label: 'Diagnostics', perm: 'can_manage_devices' },
    { key: 'integrations', label: 'Integrations', perm: 'can_manage_integrations' },
  ],
  '/devices': [
    { key: 'cameras', label: 'Cameras', perm: 'can_manage_devices' },
    { key: 'classrooms', label: 'Classrooms', perm: 'can_manage_devices' },
    { key: 'diagnostics', label: 'Diagnostics', perm: 'can_manage_devices' },
    { key: 'integrations', label: 'Integrations', perm: 'can_manage_integrations' },
  ],
  '/app/compliance': [
    { key: 'consent', label: 'Consent & Erasure', perm: 'can_manage_compliance' },
    { key: 'reports', label: 'Reports & Eligibility', perm: 'can_view_reports' },
    { key: 'audit-receipts', label: 'Audit Logs & Receipts', perm: 'can_manage_compliance' },
    { key: 'system-health', label: 'System Health' },
  ],
  '/compliance': [
    { key: 'consent', label: 'Consent & Erasure', perm: 'can_manage_compliance' },
    { key: 'reports', label: 'Reports & Eligibility', perm: 'can_view_reports' },
    { key: 'audit-receipts', label: 'Audit Logs & Receipts', perm: 'can_manage_compliance' },
    { key: 'system-health', label: 'System Health' },
  ],
};

/** Tabs a user may open inside a workspace (permission-filtered). */
export function getTabsForUser(user, workspacePath) {
  const tabs = WORKSPACE_TAB_GUARDS[workspacePath] || [];
  return filterNavForUser(tabs, user);
}

/**
 * Route table: path → guard.
 *
 * ``perm``  — a single permission flag (checked against user.permissions)
 * ``roles`` — role list
 */
export const ROUTE_GUARDS = {
  // Platform
  '/platform': { roles: PLATFORM_ROLES },
  '/platform/approvals': { roles: PLATFORM_ROLES },
  '/platform/invite-codes': { roles: PLATFORM_ROLES },
  '/platform/health-webhooks': { roles: PLATFORM_ROLES },
  '/platform/applications': { roles: PLATFORM_ROLES },
  '/platform/institutions': { roles: PLATFORM_ROLES },
  '/platform/users': { roles: PLATFORM_ROLES },
  '/platform/audit-logs': { roles: PLATFORM_ROLES },
  '/platform/system-health': { roles: PLATFORM_ROLES },

  // ── Five consolidated workspaces (Stage 5) ──────────────────────
  '/app/overview': { roles: WORKSPACE_ROLES.overview },
  '/app/sessions': { roles: WORKSPACE_ROLES.sessions, perm: 'can_start_sessions' },
  '/app/sessions/verification': { roles: WORKSPACE_ROLES.sessions, perm: 'can_verify_attendance' },
  '/app/sessions/records': { roles: WORKSPACE_ROLES.sessions, perm: 'can_override_attendance' },
  '/sessions': { roles: WORKSPACE_ROLES.sessions },
  '/sessions/live': { roles: WORKSPACE_ROLES.sessions },
  '/app/academic': { roles: WORKSPACE_ROLES.academic },
  '/app/academic/setup': { roles: WORKSPACE_ROLES.academic },
  '/app/academic/connectors': { roles: WORKSPACE_ROLES.academic },
  '/app/academic/roster': { roles: WORKSPACE_ROLES.academic },
  '/app/academic/students': { roles: WORKSPACE_ROLES.academic },
  '/app/academic/courses': { roles: WORKSPACE_ROLES.academic },
  '/app/academic/timetables': { roles: WORKSPACE_ROLES.academic },
  '/app/academic/policies': { roles: WORKSPACE_ROLES.academic },
  '/app/academic/staff': { roles: WORKSPACE_ROLES.academic, perm: 'can_manage_staff' },
  '/academics': { roles: WORKSPACE_ROLES.academic },
  '/academics/setup': { roles: WORKSPACE_ROLES.academic },
  '/academics/connectors': { roles: WORKSPACE_ROLES.academic },
  '/academics/integrations': { roles: WORKSPACE_ROLES.academic },
  '/academics/roster': { roles: WORKSPACE_ROLES.academic },
  '/academics/students': { roles: WORKSPACE_ROLES.academic },
  '/academics/courses': { roles: WORKSPACE_ROLES.academic },
  '/academics/timetables': { roles: WORKSPACE_ROLES.academic },
  '/academics/policies': { roles: WORKSPACE_ROLES.academic },
  '/academics/staff': { roles: WORKSPACE_ROLES.academic, perm: 'can_manage_staff' },
  '/app/devices': { roles: WORKSPACE_ROLES.devices },
  '/app/devices/cameras': { roles: WORKSPACE_ROLES.devices, perm: 'can_manage_devices' },
  '/app/devices/classrooms': { roles: WORKSPACE_ROLES.devices, perm: 'can_manage_devices' },
  '/app/devices/diagnostics': { roles: WORKSPACE_ROLES.devices, perm: 'can_manage_devices' },
  '/app/devices/integrations': { roles: WORKSPACE_ROLES.devices, perm: 'can_manage_integrations' },
  '/devices': { roles: WORKSPACE_ROLES.devices },
  '/devices/cameras': { roles: WORKSPACE_ROLES.devices, perm: 'can_manage_devices' },
  '/devices/classrooms': { roles: WORKSPACE_ROLES.devices, perm: 'can_manage_devices' },
  '/devices/diagnostics': { roles: WORKSPACE_ROLES.devices, perm: 'can_manage_devices' },
  '/devices/integrations': { roles: WORKSPACE_ROLES.devices, perm: 'can_manage_integrations' },
  '/app/compliance': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/app/compliance/consent': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/app/compliance/data-protection': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/app/compliance/reports': { roles: WORKSPACE_ROLES.compliance, perm: 'can_view_reports' },
  '/app/compliance/audit-receipts': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/app/compliance/audit-logs': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/app/compliance/system-health': { roles: WORKSPACE_ROLES.compliance },
  '/compliance': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/compliance/consent': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/compliance/data-protection': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/compliance/reports': { roles: WORKSPACE_ROLES.compliance, perm: 'can_view_reports' },
  '/compliance/audit-receipts': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/compliance/audit-logs': { roles: WORKSPACE_ROLES.compliance, perm: 'can_manage_compliance' },
  '/compliance/system-health': { roles: WORKSPACE_ROLES.compliance },

  // ── Legacy school-admin paths (still rendered, not advertised) ──
  '/admin': { roles: SCHOOL_ADMIN_ROLES },
  '/admin/department': { roles: SCHOOL_ADMIN_ROLES },
  '/admin/setup': { roles: SCHOOL_ADMIN_ROLES },
  '/admin/institution': { roles: SCHOOL_ADMIN_ROLES, perm: 'can_manage_compliance' },
  '/admin/integrations': { perm: 'can_manage_integrations' },
  '/admin/policies': { roles: SCHOOL_ADMIN_ROLES },
  '/admin/reports': { roles: LECTURER_PORTAL_ROLES, perm: 'can_view_reports' },
  '/admin/sessions': { roles: LECTURER_PORTAL_ROLES, perm: 'can_start_sessions' },
  '/admin/students': { roles: SCHOOL_ADMIN_ROLES },
  '/admin/courses': { roles: SCHOOL_ADMIN_ROLES },
  '/admin/timetables': { roles: SCHOOL_ADMIN_ROLES },
  '/admin/users': { perm: 'can_manage_staff' },
  '/admin/embeddings': { roles: SCHOOL_ADMIN_ROLES },
  '/admin/data-protection': { perm: 'can_manage_compliance' },
  '/admin/cameras': { perm: 'can_manage_devices' },
  '/admin/unknown-faces': { roles: LECTURER_PORTAL_ROLES, perm: 'can_verify_attendance' },
  '/admin/attendance': { roles: LECTURER_PORTAL_ROLES, perm: 'can_verify_attendance' },
  '/admin/sync-logs': { perm: 'can_manage_integrations' },
  '/admin/audit-logs': { perm: 'can_manage_compliance' },
  '/admin/system-health': { roles: SCHOOL_ADMIN_ROLES },

  // Student
  '/student': { roles: STUDENT_ROLES },
  '/student/enrollment': { roles: STUDENT_ROLES },
  '/student/attendance': { roles: STUDENT_ROLES },
  '/student/privacy': { roles: STUDENT_ROLES },

  // ── Legacy lecturer / attendance-officer paths (technical_operator blocked) ──
  '/lecturer': { roles: LECTURER_PORTAL_ROLES },
  '/lecturer/sessions': { roles: LECTURER_PORTAL_ROLES, perm: 'can_start_sessions' },
  '/lecturer/approvals': { roles: LECTURER_PORTAL_ROLES, perm: 'can_verify_attendance' },
};

/**
 * Sidebar entries per role — the five workspace entries plus the
 * platform / student portals. Each entry is tagged with the permission
 * flag it needs (or none). Filtered at render time by
 * ``filterNavForUser`` so revoking a flag hides the door.
 */
const WORKSPACE_NAV = [
  { to: '/app/overview', label: 'Overview', icon: 'home', end: true },
  { to: '/app/sessions', label: 'Sessions', icon: 'camera', perm: 'can_start_sessions' },
  { to: '/academics', label: 'Academics', icon: 'academic' },
  { to: '/app/devices', label: 'Devices', icon: 'cpu', perm: 'can_manage_devices' },
  { to: '/app/compliance', label: 'Compliance', icon: 'shield', perm: 'can_manage_compliance' },
];

export const NAV_BY_ROLE = {
  super_admin: [
    { to: '/platform', label: 'Platform Overview', icon: 'home', end: true },
    { to: '/platform/applications', label: 'Applications', icon: 'clipboard' },
    { to: '/platform/institutions', label: 'Institutions', icon: 'building' },
    { to: '/platform/users', label: 'All Users', icon: 'shield' },
    { to: '/platform/audit-logs', label: 'Audit Logs', icon: 'doc' },
    { to: '/platform/system-health', label: 'System Health', icon: 'server' },
  ],
  school_admin: [...WORKSPACE_NAV],
  department_admin: [...WORKSPACE_NAV],
  lecturer: [
    { to: '/app/sessions', label: 'Sessions', icon: 'camera', perm: 'can_start_sessions' },
  ],
  attendance_officer: [
    { to: '/app/sessions', label: 'Sessions', icon: 'camera', perm: 'can_start_sessions' },
  ],
  technical_operator: [
    { to: '/app/devices', label: 'Devices', icon: 'cpu', perm: 'can_manage_devices' },
    { to: '/app/compliance', label: 'Compliance', icon: 'shield', perm: 'can_manage_compliance' },
  ],
  student: [
    { to: '/student/enrollment', label: 'Face Enrollment', icon: 'camera' },
    { to: '/student/attendance', label: 'My Attendance', icon: 'clipboard' },
    { to: '/student/privacy', label: 'My Data & Privacy', icon: 'shield' },
  ],
};

/** Filter a nav list for the signed-in user, dropping entries whose
 *  permission flag is not set. Entries without a `perm` always stay. */
export function filterNavForUser(items, user) {
  if (!items) return [];
  return items.filter((item) => !item.perm || hasPermission(user, item.perm));
}

/** Nav list for a user (role lookup + permission filtering). */
export function getNavForUser(user) {
  if (!user) return [];
  const base = NAV_BY_ROLE[user.role] || NAV_BY_ROLE.lecturer;
  return filterNavForUser(base, user);
}

/** Does the user satisfy a route guard ({roles, perm})? */
export function canAccessRoute(user, guard) {
  if (!user || !guard) return false;
  if (guard.roles && !guard.roles.includes(user.role)) return false;
  if (guard.perm && !hasPermission(user, guard.perm)) return false;
  return true;
}

/**
 * Check whether a post-login deep-link (?next=/...) is safe and allowed for
 * this user's role/permissions. Prevents login bounce loops and accidental
 * 403 landings on role-mismatched bookmarks.
 */
export function isAllowedNextPath(user, nextPath) {
  if (!user || !nextPath || !nextPath.startsWith('/') || nextPath.startsWith('//')) {
    return false;
  }
  const pathOnly = nextPath.split('?')[0];
  // Legacy /dept and /admin/department always redirect via getDefaultRoute(user).
  if (pathOnly === '/dept' || pathOnly.startsWith('/dept/')
      || pathOnly === '/admin/department' || pathOnly.startsWith('/admin/department/')) {
    return true;
  }
  if (pathOnly === '/pending-approval' || pathOnly === '/onboarding/pending' || pathOnly === '/forbidden') {
    return true;
  }
  if (ROUTE_GUARDS[pathOnly]) {
    return canAccessRoute(user, ROUTE_GUARDS[pathOnly]);
  }
  if (pathOnly === '/academics' || pathOnly.startsWith('/academics/')) {
    return canAccessRoute(user, ROUTE_GUARDS['/academics']);
  }
  if (pathOnly === '/devices' || pathOnly.startsWith('/devices/')) {
    return canAccessRoute(user, ROUTE_GUARDS['/devices']);
  }
  if (pathOnly === '/compliance' || pathOnly.startsWith('/compliance/')) {
    return canAccessRoute(user, ROUTE_GUARDS['/compliance']);
  }
  if (pathOnly.startsWith('/platform/')) {
    const tabKey = pathOnly.split('/')[2];
    const tabGuard = ROUTE_GUARDS[pathOnly] || ROUTE_GUARDS['/platform'];
    return Boolean(tabKey) && canAccessRoute(user, tabGuard);
  }
  if (pathOnly.startsWith('/sessions/')) {
    return canAccessRoute(user, ROUTE_GUARDS['/sessions']);
  }
  // Check parent workspace prefix (e.g. /app/sessions/verification → /app/sessions).
  const segments = pathOnly.split('/').filter(Boolean);
  if (segments.length >= 2) {
    const parentKey = `/${segments[0]}/${segments[1]}`;
    if (ROUTE_GUARDS[parentKey]) {
      return canAccessRoute(user, ROUTE_GUARDS[parentKey]);
    }
  }
  return false;
}

export default ROLE_ROUTES;
