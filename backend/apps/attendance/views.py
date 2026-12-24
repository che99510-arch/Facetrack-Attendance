from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from facetrack.permissions import (
    IsLecturer, IsAdminOrLecturer, IsSuperAdmin, HasPermission,
)
from facetrack.tenancy import (
    get_institution_queryset, scope_to_department, scope_to_lecturer,
)
from .models import AttendanceRecord, AttendanceObservation, AttendancePolicy
from .serializers import (
    AttendanceRecordSerializer, AttendanceObservationSerializer,
    AttendancePolicySerializer, OverrideSerializer,
    VerifyObservationSerializer, ApproveRejectSerializer,
)
from .services import AttendanceService


# ── Attendance Policy ───────────────────────────────────────────────────────

class AttendancePolicyListView(generics.ListCreateAPIView):
    serializer_class = AttendancePolicySerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsSuperAdmin()]
        return [IsAdminOrLecturer()]

    def get_queryset(self):
        return get_institution_queryset(self.request.user, AttendancePolicy)

    def perform_create(self, serializer):
        from facetrack.tenancy import require_institution
        serializer.save(institution=require_institution(self.request))


class AttendancePolicyDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = AttendancePolicySerializer

    def get_permissions(self):
        if self.request.method in ('PUT', 'PATCH'):
            return [IsSuperAdmin()]
        return [IsAdminOrLecturer()]

    def get_queryset(self):
        return get_institution_queryset(self.request.user, AttendancePolicy)


# ── Verification Queue ──────────────────────────────────────────────────────

class PendingVerificationView(generics.ListAPIView):
    """Pending low-confidence observations awaiting lecturer decision."""
    serializer_class = AttendanceObservationSerializer
    permission_classes = [HasPermission.require('can_verify_attendance')]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['session']

    def get_queryset(self):
        qs = AttendanceObservation.objects.filter(
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        ).select_related('student', 'session')
        qs = scope_to_lecturer(qs, self.request.user, 'session__lecturer')
        qs = scope_to_department(qs, self.request.user,
                                 'session__course__department')
        return qs.order_by('-observed_at')


class VerifyObservationView(APIView):
    """Lecturer accepts or rejects a pending observation (spec §12)."""
    permission_classes = [HasPermission.require('can_verify_attendance')]

    def post(self, request, pk):
        serializer = VerifyObservationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        qs = AttendanceObservation.objects.filter(
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        )
        qs = scope_to_lecturer(qs, request.user, 'session__lecturer')
        qs = scope_to_department(qs, request.user,
                                 'session__course__department')
        try:
            obs = qs.get(pk=pk)
        except AttendanceObservation.DoesNotExist:
            return Response({'detail': 'Observation not found or not pending.'},
                            status=status.HTTP_404_NOT_FOUND)
        try:
            obs = AttendanceService.verify_observation(
                obs, serializer.validated_data['accepted'], request.user)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(AttendanceObservationSerializer(obs).data)


# ── Records & Overrides ─────────────────────────────────────────────────────

def _scope_records_to_institution(qs, user):
    """Tenant-scope an AttendanceRecord queryset.

    AttendanceRecord has no direct institution FK; tenancy flows through
    the session. Platform super admins may act across tenants. Everyone
    else is confined to their own institution, and a non-platform user
    with no institution fails closed (empty queryset) rather than
    matching NULL.
    """
    if user.role == 'super_admin':
        return qs
    if not user.institution_id:
        return qs.none()
    return qs.filter(session__institution_id=user.institution_id)


def _scope_sessions_to_institution(qs, user):
    """Tenant-scope an AttendanceSession queryset (direct institution FK)."""
    if user.role == 'super_admin':
        return qs
    if not user.institution_id:
        return qs.none()
    return qs.filter(institution_id=user.institution_id)


class AttendanceRecordListView(generics.ListAPIView):
    """List attendance records, scoped by institution."""
    serializer_class = AttendanceRecordSerializer
    permission_classes = [IsAdminOrLecturer]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['session', 'course', 'status', 'sync_status']

    def get_queryset(self):
        qs = AttendanceRecord.objects.select_related(
            'student', 'course', 'session').order_by('-session__start_time')
        user = self.request.user
        # AttendanceRecord has no direct institution FK: it is tenant-scoped
        # through its session. A non-platform user without an institution
        # (or whose institution is missing from the record's session) must
        # see nothing — fail closed instead of filtering on ``None``.
        qs = _scope_records_to_institution(qs, user)
        # Stage 4: lecturers only see records for their own sessions, and
        # department admins only for courses in their department.
        qs = scope_to_lecturer(qs, user, 'session__lecturer')
        qs = scope_to_department(qs, user, 'course__department')
        return qs


class OverrideAttendanceView(APIView):
    """Manually correct a finalized attendance record (spec §12).

    POST /api/v1/attendance/records/{id}/override/
        { "new_status": "present|late|absent|left_early",
          "reason": "At least 5 characters" }

    Permissions: ``can_override_attendance`` (Stage 4) — school_admin,
    department_admin (own department), attendance_officer and platform
    super_admin by default; a lecturer cannot override unless the flag is
    explicitly granted. Every override is written to AttendanceOverride
    (audit trail, original status preserved) and to the system audit log.
    """
    permission_classes = [HasPermission.require('can_override_attendance')]

    def post(self, request, pk):
        serializer = OverrideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # AttendanceRecord has no direct institution FK: it is tenant-scoped
        # through its session. Platform super admins may act across tenants.
        qs = AttendanceRecord.objects.select_related('session')
        qs = _scope_records_to_institution(qs, request.user)
        qs = scope_to_department(qs, request.user, 'course__department')
        try:
            record = qs.get(pk=pk)
        except AttendanceRecord.DoesNotExist:
            return Response({'detail': 'Record not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        previous_status = record.status
        record = AttendanceService.override_record(
            record,
            serializer.validated_data['new_status'],
            serializer.validated_data['reason'],
            request.user,
        )
        from apps.audit.services import AuditService
        AuditService.log(
            user=request.user,
            action='ATTENDANCE_OVERRIDDEN',
            resource_type='attendance_record',
            resource_id=str(record.id),
            old_value={'status': previous_status},
            new_value={'status': record.status, 'is_overridden': True,
                       'reason': serializer.validated_data['reason']},
            request=request,
        )
        data = AttendanceRecordSerializer(record).data
        data['override'] = {
            'previous_status': previous_status,
            'new_status': record.status,
            'reason': serializer.validated_data['reason'],
            'overridden_by': getattr(request.user, 'email', ''),
        }
        return Response(data)


# ── Finalization ────────────────────────────────────────────────────────────

class FinalizeSessionView(APIView):
    """Finalize a session — computes all attendance records (spec §11)."""
    permission_classes = [IsAdminOrLecturer]

    def post(self, request, session_pk):
        from apps.sessions.models import AttendanceSession
        qs = get_institution_queryset(request.user, AttendanceSession)
        qs = scope_to_lecturer(qs, request.user)
        qs = scope_to_department(qs, request.user, 'course__department')
        try:
            session = qs.get(pk=session_pk)
        except AttendanceSession.DoesNotExist:
            return Response({'detail': 'Session not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        try:
            result = AttendanceService.finalize_session(session, request.user)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


# ── Legacy compatibility views (kept for existing tests / frontend) ─────────
class PendingApprovalsView(generics.ListAPIView):
    """Legacy: returns PENDING_VERIFICATION records for the lecturer."""
    serializer_class = AttendanceRecordSerializer
    permission_classes = [HasPermission.require('can_verify_attendance')]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['session', 'course']

    def get_queryset(self):
        qs = AttendanceRecord.objects.filter(
            status=AttendanceRecord.Status.PENDING_VERIFICATION,
        ).select_related('student', 'course', 'session').order_by(
            '-session__start_time', 'id')
        qs = _scope_records_to_institution(qs, self.request.user)
        qs = scope_to_lecturer(qs, self.request.user, 'session__lecturer')
        qs = scope_to_department(qs, self.request.user, 'course__department')
        return qs


class ApproveAttendanceView(APIView):
    permission_classes = [HasPermission.require('can_verify_attendance')]

    def post(self, request, pk):
        qs = _scope_records_to_institution(AttendanceRecord.objects.all(), request.user)
        qs = scope_to_lecturer(qs, request.user, 'session__lecturer')
        qs = scope_to_department(qs, request.user, 'course__department')
        try:
            record = qs.get(pk=pk)
        except AttendanceRecord.DoesNotExist:
            return Response({'detail': 'Record not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        record = AttendanceService.approve_record(record, request.user)
        return Response(AttendanceRecordSerializer(record).data)


class RejectAttendanceView(APIView):
    permission_classes = [HasPermission.require('can_verify_attendance')]

    def post(self, request, pk):
        s = ApproveRejectSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        qs = _scope_records_to_institution(AttendanceRecord.objects.all(), request.user)
        qs = scope_to_lecturer(qs, request.user, 'session__lecturer')
        qs = scope_to_department(qs, request.user, 'course__department')
        try:
            record = qs.get(pk=pk)
        except AttendanceRecord.DoesNotExist:
            return Response({'detail': 'Record not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        record = AttendanceService.reject_record(
            record, request.user, s.validated_data.get('reason', ''))
        return Response(AttendanceRecordSerializer(record).data)


class BulkApproveSessionView(APIView):
    permission_classes = [HasPermission.require('can_verify_attendance')]

    def post(self, request, session_pk):
        from apps.sessions.models import AttendanceSession
        qs = _scope_sessions_to_institution(AttendanceSession.objects.all(), request.user)
        qs = scope_to_lecturer(qs, request.user)
        qs = scope_to_department(qs, request.user, 'course__department')
        try:
            session = qs.get(pk=session_pk)
        except AttendanceSession.DoesNotExist:
            return Response({'detail': 'Session not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        count = AttendanceService.bulk_approve_session(session, request.user)
        return Response({'approved_count': count})


class BulkRejectSessionView(APIView):
    permission_classes = [HasPermission.require('can_verify_attendance')]

    def post(self, request, session_pk):
        from apps.sessions.models import AttendanceSession
        qs = _scope_sessions_to_institution(AttendanceSession.objects.all(), request.user)
        qs = scope_to_lecturer(qs, request.user)
        qs = scope_to_department(qs, request.user, 'course__department')
        try:
            session = qs.get(pk=session_pk)
        except AttendanceSession.DoesNotExist:
            return Response({'detail': 'Session not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        pending = AttendanceRecord.objects.filter(
            session=session,
            status=AttendanceRecord.Status.PENDING_VERIFICATION)
        count = 0
        for record in pending:
            AttendanceService.reject_record(record, request.user)
            count += 1
        return Response({'rejected_count': count})
