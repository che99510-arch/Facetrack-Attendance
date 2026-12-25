import React, { useEffect } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { useDispatch, useSelector } from 'react-redux';
import { restoreAuth } from './store/slices/authSlice';
import { getDefaultRoute } from './utils/roleRoutes';

// Layouts
import AuthLayout from './layouts/AuthLayout';
import DashboardLayout from './layouts/DashboardLayout';

// Auth
import LoginPage from './pages/auth/LoginPage';
import RegisterPage from './pages/auth/RegisterPage';
import VerifyEmailPage from './pages/auth/VerifyEmailPage';
import ForgotPasswordPage from './pages/auth/ForgotPasswordPage';
import ResetPasswordPage from './pages/auth/ResetPasswordPage';
import AcceptInvitationPage from './pages/auth/AcceptInvitationPage';
import InvitePage from './pages/auth/InvitePage';
import PendingApprovalPage from './pages/auth/PendingApprovalPage';

// Errors
import ForbiddenPage from './pages/errors/ForbiddenPage';
import NotFoundPage from './pages/errors/NotFoundPage';

// Onboarding
import OnboardingWizard from './pages/admin/OnboardingWizard';

// Platform admin (super_admin only)
import PlatformDashboard from './pages/platform/PlatformDashboard';
import PlatformInstitutions from './pages/platform/PlatformInstitutions';
import PlatformApplications from './pages/platform/PlatformApplications';
import PlatformAuditLogs from './pages/platform/PlatformAuditLogs';
import PlatformSystemHealth from './pages/platform/PlatformSystemHealth';

// ── Stage 5 & Phase 3/4/5/6 consolidated workspaces ────────────────
import OverviewWorkspace from './pages/app/OverviewWorkspace';
import SessionsWorkspace from './pages/app/SessionsWorkspace';
import LiveSessionStudio from './pages/sessions/LiveSessionStudio';
import AcademicWorkspace from './pages/app/AcademicWorkspace';
import DevicesWorkspace from './pages/app/DevicesWorkspace';
import ComplianceWorkspace from './pages/app/ComplianceWorkspace';

// Legacy school-admin pages (still routed — existing links keep working)
import AdminDashboard from './pages/admin/AdminDashboard';
import AdminInstitution from './pages/admin/AdminInstitution';
import AdminIntegrations from './pages/admin/AdminIntegrations';
import AdminPolicy from './pages/admin/AdminPolicy';
import AdminReports from './pages/admin/AdminReports';
import AdminSessions from './pages/admin/AdminSessions';
import AdminStudents from './pages/admin/AdminStudents';
import AdminCourses from './pages/admin/AdminCourses';
import AdminTimetables from './pages/admin/AdminTimetables';
import AdminUsers from './pages/admin/AdminUsers';
import AdminAuditLogs from './pages/admin/AdminAuditLogs';
import AdminSyncLogs from './pages/admin/AdminSyncLogs';
import AdminUnknownFaces from './pages/admin/AdminUnknownFaces';
import AdminSystemHealth from './pages/admin/AdminSystemHealth';
import AdminEmbeddings from './pages/admin/AdminEmbeddings';
import AdminCameras from './pages/admin/AdminCameras';
import AdminDataProtection from './pages/admin/AdminDataProtection';
import AdminAttendanceRecords from './pages/admin/AdminAttendanceRecords';

// Student (self-service)
import StudentEnrollment from './pages/student/StudentEnrollment';
import StudentPrivacy from './pages/student/StudentPrivacy';
import StudentAttendance from './pages/student/StudentAttendance';

// Public welcome / landing page
import LandingPage from './pages/public/landing/LandingPage';

// Public policy pages (Phase C7-E)
import {
  PrivacyPolicyPage, TermsOfServicePage, BiometricConsentPolicyPage,
} from './pages/public/PolicyPages';

// Lecturer / attendance officer
import LecturerDashboard from './pages/lecturer/LecturerDashboard';
import LecturerSessions from './pages/lecturer/LecturerSessions';
import LecturerApprovals from './pages/lecturer/LecturerApprovals';

// Guards
import PrivateRoute from './components/common/PrivateRoute';
import RoleRoute from './components/common/RoleRoute';
import InstitutionGate from './components/common/InstitutionGate';
import {
  PLATFORM_ROLES, SCHOOL_ADMIN_ROLES, LECTURER_PORTAL_ROLES, STUDENT_ROLES,
  WORKSPACE_ROLES,
} from './utils/roleRoutes';

/**
 * Legacy /dept and /admin/department redirector — resolves via getDefaultRoute(user)
 * so department_admin and other signed-in roles land cleanly without redirect loops.
 */
function DefaultRouteRedirect() {
  const { isAuthenticated, user } = useSelector(s => s.auth);
  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />;
  }
  return <Navigate to={getDefaultRoute(user)} replace />;
}

export default function App() {
  const dispatch = useDispatch();
  const { isInitialized } = useSelector(s => s.auth);

  useEffect(() => { dispatch(restoreAuth()); }, [dispatch]);

  if (!isInitialized) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950">
        <div className="w-8 h-8 border-2 border-primary-500 border-t-transparent
                        rounded-full animate-spin" />
      </div>
    );
  }

  return (
    <Routes>
      {/* Public welcome / landing page */}
      <Route path="/" element={<LandingPage />} />

      {/* Public */}
      <Route element={<AuthLayout />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/request-access" element={<RegisterPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/register/verify/:token" element={<VerifyEmailPage />} />
        <Route path="/invite" element={<InvitePage />} />
        <Route path="/invite/:token" element={<InvitePage />} />
        <Route path="/register/invitation/:token" element={<AcceptInvitationPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password/:token" element={<ResetPasswordPage />} />
      </Route>

      {/* Access denied (authenticated users reaching a page outside their role) */}
      <Route path="/forbidden" element={<ForbiddenPage />} />

      {/* Institution awaiting approval / suspended / rejected + legacy /dept redirects */}
      <Route element={<PrivateRoute />}>
        <Route path="/onboarding/pending" element={<PendingApprovalPage />} />
        <Route path="/pending-approval" element={<PendingApprovalPage />} />
        <Route path="/dept" element={<DefaultRouteRedirect />} />
        <Route path="/dept/*" element={<DefaultRouteRedirect />} />
        <Route path="/admin/department" element={<DefaultRouteRedirect />} />
        <Route path="/admin/department/*" element={<DefaultRouteRedirect />} />
      </Route>

      {/* Public policy documents (no auth, standalone layout) — Phase C7-E */}
      <Route path="/privacy" element={<PrivacyPolicyPage />} />
      <Route path="/terms" element={<TermsOfServicePage />} />
      <Route path="/biometric-consent" element={<BiometricConsentPolicyPage />} />
      <Route path="/biometric-consent/:version" element={<BiometricConsentPolicyPage />} />

      {/* Protected */}
      <Route element={<PrivateRoute />}>
        <Route element={<DashboardLayout />}>
          <Route element={<InstitutionGate />}>

          {/* ── Platform Super Admin ──────────────────────────────── */}
          <Route element={<RoleRoute roles={PLATFORM_ROLES} />}>
            <Route path="/platform" element={<PlatformDashboard />} />
            <Route path="/platform/:tab" element={<PlatformDashboard />} />
            <Route path="/platform/applications" element={<PlatformApplications />} />
            <Route path="/platform/institutions" element={<PlatformInstitutions />} />
            <Route path="/platform/users" element={<AdminUsers />} />
            <Route path="/platform/audit-logs" element={<PlatformAuditLogs />} />
            <Route path="/platform/system-health" element={<PlatformSystemHealth />} />
          </Route>

          {/* ── Stage 5: five consolidated workspaces ─────────────── */}
          <Route element={<RoleRoute roles={WORKSPACE_ROLES.overview} />}>
            <Route path="/app/overview" element={<OverviewWorkspace />} />
            <Route path="/app/overview/:tab" element={<OverviewWorkspace />} />
          </Route>
          <Route element={<RoleRoute roles={WORKSPACE_ROLES.sessions} perm="can_start_sessions" />}>
            <Route path="/app/sessions" element={<SessionsWorkspace />} />
            <Route path="/app/sessions/:tab" element={<SessionsWorkspace />} />
          </Route>
          <Route element={<RoleRoute roles={WORKSPACE_ROLES.academic} />}>
            <Route path="/academics" element={<AcademicWorkspace />} />
            <Route path="/academics/:tab" element={<AcademicWorkspace />} />
            <Route path="/app/academic" element={<AcademicWorkspace />} />
            <Route path="/app/academic/:tab" element={<AcademicWorkspace />} />
          </Route>
          <Route element={<RoleRoute roles={WORKSPACE_ROLES.devices} />}>
            <Route path="/devices" element={<DevicesWorkspace />} />
            <Route path="/devices/:tab" element={<DevicesWorkspace />} />
            <Route path="/app/devices" element={<DevicesWorkspace />} />
            <Route path="/app/devices/:tab" element={<DevicesWorkspace />} />
          </Route>
          <Route element={<RoleRoute roles={WORKSPACE_ROLES.compliance} />}>
            <Route path="/compliance" element={<ComplianceWorkspace />} />
            <Route path="/compliance/:tab" element={<ComplianceWorkspace />} />
            <Route path="/app/compliance" element={<ComplianceWorkspace />} />
            <Route path="/app/compliance/:tab" element={<ComplianceWorkspace />} />
          </Route>

          {/* ── Legacy school-admin paths (kept alive) ─────────────── */}
          <Route element={<RoleRoute roles={SCHOOL_ADMIN_ROLES} />}>
            <Route path="/admin" element={<AdminDashboard />} />
            <Route path="/admin/setup" element={<OnboardingWizard />} />
            <Route path="/admin/institution" element={<AdminInstitution />} />
            <Route path="/admin/policies" element={<AdminPolicy />} />
            <Route path="/admin/students" element={<AdminStudents />} />
            <Route path="/admin/courses" element={<AdminCourses />} />
            <Route path="/admin/timetables" element={<AdminTimetables />} />
            <Route path="/admin/embeddings" element={<AdminEmbeddings />} />
            <Route path="/admin/system-health" element={<AdminSystemHealth />} />
          </Route>

          {/* Permission-gated school-admin pages: a flag revoked on the user
              hides the page (the API enforces the same flag server-side). */}
          <Route element={<RoleRoute roles={SCHOOL_ADMIN_ROLES} perm="can_manage_integrations" />}>
            <Route path="/admin/integrations" element={<AdminIntegrations />} />
            <Route path="/admin/sync-logs" element={<AdminSyncLogs />} />
          </Route>
          <Route element={<RoleRoute roles={LECTURER_PORTAL_ROLES} perm="can_view_reports" />}>
            <Route path="/admin/reports" element={<AdminReports />} />
          </Route>
          <Route element={<RoleRoute roles={LECTURER_PORTAL_ROLES} perm="can_start_sessions" />}>
            <Route path="/admin/sessions" element={<AdminSessions />} />
          </Route>
          <Route element={<RoleRoute roles={SCHOOL_ADMIN_ROLES} perm="can_manage_staff" />}>
            <Route path="/admin/users" element={<AdminUsers />} />
          </Route>
          <Route element={<RoleRoute roles={WORKSPACE_ROLES.devices} perm="can_manage_devices" />}>
            <Route path="/admin/cameras" element={<AdminCameras />} />
          </Route>
          <Route element={<RoleRoute roles={LECTURER_PORTAL_ROLES} perm="can_verify_attendance" />}>
            <Route path="/admin/unknown-faces" element={<AdminUnknownFaces />} />
            <Route path="/admin/attendance" element={<AdminAttendanceRecords />} />
          </Route>
          <Route element={<RoleRoute roles={SCHOOL_ADMIN_ROLES} perm="can_manage_compliance" />}>
            <Route path="/admin/data-protection" element={<AdminDataProtection />} />
            <Route path="/admin/audit-logs" element={<AdminAuditLogs />} />
          </Route>

          {/* ── Student ─────────────────────────────────────────── */}
          <Route element={<RoleRoute roles={STUDENT_ROLES} />}>
            <Route path="/student" element={<StudentEnrollment />} />
            <Route path="/student/enrollment" element={<StudentEnrollment />} />
            <Route path="/student/privacy" element={<StudentPrivacy />} />
            <Route path="/student/attendance" element={<StudentAttendance />} />
          </Route>

          {/* ── Live Session Studio (/sessions/:id + legacy /lecturer/sessions/:sessionId) ── */}
          <Route element={<RoleRoute roles={WORKSPACE_ROLES.sessions} />}>
            <Route path="/sessions/:id" element={<LiveSessionStudio />} />
            <Route path="/lecturer/sessions/:sessionId" element={<LiveSessionStudio />} />
          </Route>
          {/* ── Lecturer / Attendance Officer (technical_operator strictly blocked) */}
          <Route element={<RoleRoute roles={LECTURER_PORTAL_ROLES} />}>
            <Route path="/lecturer" element={<LecturerDashboard />} />
          </Route>
          <Route element={<RoleRoute roles={LECTURER_PORTAL_ROLES} perm="can_start_sessions" />}>
            <Route path="/lecturer/sessions" element={<LecturerSessions />} />
          </Route>
          <Route element={<RoleRoute roles={LECTURER_PORTAL_ROLES} perm="can_verify_attendance" />}>
            <Route path="/lecturer/approvals" element={<LecturerApprovals />} />
          </Route>

          </Route>
        </Route>
      </Route>

      {/* Catch-all 404 (replaces the old `*` → /login redirect) */}
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
