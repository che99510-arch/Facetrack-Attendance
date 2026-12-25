from django.db.models import Q
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from facetrack.permissions import (
    IsSuperAdmin, IsLecturer, IsAdminOrLecturer, HasPermission, CanGradeAttendance, AnyOf,
)
from facetrack.tenancy import (
    get_institution_queryset, scope_to_department, scope_to_lecturer,
)
from apps.audit.services import AuditService
from .models import AttendanceSession, Classroom, SessionRosterSnapshot
from .serializers import (AttendanceSessionSerializer, SessionCreateSerializer,
                          ClassroomSerializer, SessionRosterSnapshotSerializer)
from .services import SessionService, SessionRosterService


def _get_scoped_session(request, pk):
    qs = get_institution_queryset(request.user, AttendanceSession)
    qs = scope_to_lecturer(qs, request.user)
    qs = scope_to_department(qs, request.user, 'course__department')
    try:
        return qs.select_related(
            'course', 'lecturer', 'camera_source', 'timetable', 'classroom', 'institution'
        ).get(pk=pk)
    except AttendanceSession.DoesNotExist:
        return None


_CAN_MANAGE_DEVICES = HasPermission.require('can_manage_devices')


class ClassroomListCreateView(generics.ListCreateAPIView):
    """List and create classrooms for the user's institution (Phase 5 full CRUD)."""
    serializer_class = ClassroomSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [AnyOf(IsSuperAdmin, _CAN_MANAGE_DEVICES)]
        return [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, Classroom
        ).prefetch_related('cameras', 'cameras__institution', 'cameras__institution__settings')
        qs = scope_to_department(qs, self.request.user)
        params = self.request.query_params
        building = (params.get('building') or '').strip()
        if building:
            qs = qs.filter(building__icontains=building)
        search = (params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(code__icontains=search)
                | Q(name__icontains=search)
                | Q(building__icontains=search)
                | Q(floor__icontains=search)
            )
        return qs.order_by('code')

    def perform_create(self, serializer):
        from facetrack.tenancy import require_institution
        classroom = serializer.save(institution=require_institution(self.request))
        AuditService.log(
            user=self.request.user,
            action='CLASSROOM_CREATED',
            resource_type='classroom',
            resource_id=str(classroom.id),
            new_value={
                'code': classroom.code,
                'name': classroom.name,
                'capacity': classroom.capacity,
                'building': classroom.building,
            },
            request=self.request,
        )


class ClassroomDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update, and delete a classroom within the user's institution (Phase 5)."""
    serializer_class = ClassroomSerializer

    def get_permissions(self):
        if self.request.method in ('GET', 'HEAD', 'OPTIONS'):
            return [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]
        return [AnyOf(IsSuperAdmin, _CAN_MANAGE_DEVICES)]

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, Classroom
        ).prefetch_related('cameras', 'cameras__institution', 'cameras__institution__settings')
        return scope_to_department(qs, self.request.user)

    def perform_update(self, serializer):
        old_code = serializer.instance.code
        classroom = serializer.save()
        AuditService.log(
            user=self.request.user,
            action='CLASSROOM_UPDATED',
            resource_type='classroom',
            resource_id=str(classroom.id),
            old_value={'code': old_code},
            new_value={
                'code': classroom.code,
                'name': classroom.name,
                'capacity': classroom.capacity,
                'building': classroom.building,
                'floor': classroom.floor,
            },
            request=self.request,
        )

    def destroy(self, request, *args, **kwargs):
        classroom = self.get_object()
        active_sessions = AttendanceSession.objects.filter(
            classroom=classroom, status__in=['active', 'paused']
        ).count()
        if active_sessions > 0:
            return Response(
                {
                    'detail': (
                        f'Cannot delete classroom {classroom.code}: '
                        f'{active_sessions} active/paused session(s) currently use this room.'
                    ),
                    'active_sessions_count': active_sessions,
                },
                status=status.HTTP_409_CONFLICT,
            )
        code = classroom.code
        cid = str(classroom.id)
        classroom.delete()
        AuditService.log(
            user=request.user,
            action='CLASSROOM_DELETED',
            resource_type='classroom',
            resource_id=cid,
            old_value={'code': code},
            request=request,
        )
        return Response({'deleted': True, 'id': cid, 'code': code})


class SessionRosterSnapshotView(APIView):
    """
    GET /api/v1/sessions/<pk>/roster-snapshot/

    Return the immutable roster snapshot frozen when the session was created
    or started. Never changes when later SMS syncs alter course enrollments.
    """
    permission_classes = [IsAdminOrLecturer]

    def get(self, request, pk):
        session = _get_scoped_session(request, pk)
        if session is None:
            return Response({'detail': 'Session not found.'}, status=status.HTTP_404_NOT_FOUND)

        snapshots = list(
            SessionRosterSnapshot.objects.filter(session=session)
            .select_related('student')
            .order_by('student_code')
        )
        frozen = True
        if not snapshots:
            snapshots = SessionRosterService.freeze_roster(session)
            frozen = bool(snapshots)

        return Response({
            'session_id': str(session.id),
            'frozen': frozen,
            'count': len(snapshots),
            'frozen_at': snapshots[0].frozen_at if snapshots else None,
            'results': SessionRosterSnapshotSerializer(snapshots, many=True).data,
        })


class SessionClockView(APIView):
    """
    GET /api/v1/sessions/<pk>/clock/

    Authoritative server timer endpoint for the Live Session Studio.
    """
    permission_classes = [IsAdminOrLecturer]

    def get(self, request, pk):
        session = _get_scoped_session(request, pk)
        if session is None:
            return Response({'detail': 'Session not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(SessionService.get_clock_payload(session))


class SessionReceiptsView(APIView):
    """
    GET /api/v1/sessions/<pk>/receipts/

    Return the full versioned receipt chain for this attendance session
    (v1 finalization -> v2 override revision -> ...).
    """
    permission_classes = [IsAdminOrLecturer]

    def get(self, request, pk):
        session = _get_scoped_session(request, pk)
        if session is None:
            return Response({'detail': 'Session not found.'}, status=status.HTTP_404_NOT_FOUND)
        from apps.audit.models import SessionReceipt
        from apps.audit.serializers import SessionReceiptSerializer
        receipts = SessionReceipt.objects.filter(session=session).select_related(
            'issued_by', 'supersedes_receipt'
        ).order_by('-version', '-created_at')
        return Response({
            'session_id': str(session.id),
            'count': receipts.count(),
            'results': SessionReceiptSerializer(receipts, many=True).data,
        })


class SessionStudioStateView(APIView):
    """
    GET /api/v1/sessions/<pk>/studio-state/

    Consolidated payload for the /sessions/:id Live Session Studio:
    authoritative clock, frozen roster snapshot, active attendance policy,
    session attendance records, inline verification queue, unknown faces,
    Tier-2 unenrolled flags, versioned receipts, and caller capability flags.
    Technical operators are strictly denied (403).
    """
    permission_classes = [IsAdminOrLecturer]

    def get(self, request, pk):
        session = _get_scoped_session(request, pk)
        if session is None:
            return Response({'detail': 'Session not found.'}, status=status.HTTP_404_NOT_FOUND)

        from apps.attendance.models import (
            AttendancePolicy, AttendanceObservation, AttendanceRecord,
        )
        from apps.attendance.serializers import (
            AttendancePolicySerializer, AttendanceObservationSerializer,
            AttendanceRecordSerializer,
        )
        from apps.recognition.models import UnknownFace, RecognitionLog
        from apps.recognition.serializers import UnknownFaceSerializer, RecognitionLogSerializer
        from apps.audit.models import SessionReceipt, AttendanceOverride
        from apps.audit.serializers import SessionReceiptSerializer, AttendanceOverrideSerializer

        snapshots = list(
            SessionRosterSnapshot.objects.filter(session=session)
            .select_related('student')
            .order_by('student_code')
        )
        frozen = True
        if not snapshots:
            snapshots = SessionRosterService.freeze_roster(session)
            frozen = bool(snapshots)

        policy = AttendancePolicy.for_session(session)
        policy_data = AttendancePolicySerializer(policy).data

        records = list(
            AttendanceRecord.objects.filter(session=session)
            .select_related('student', 'course')
            .order_by('student__student_id')
        )
        pending_observations = list(
            AttendanceObservation.objects.filter(
                session=session,
                verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
            ).select_related('student', 'session', 'session__course')
            .order_by('-observed_at')
        )
        pending_records = [r for r in records if r.status == AttendanceRecord.Status.PENDING_VERIFICATION]

        unknown_faces = list(
            UnknownFace.objects.filter(session=session)
            .select_related('session', 'session__course', 'reviewed_by', 'matched_student')
            .order_by('-detected_at')
        )
        unenrolled_flags = list(
            RecognitionLog.objects.filter(
                session=session,
                recognition_status=RecognitionLog.RecognitionStatus.UNENROLLED,
            ).select_related('student').order_by('-created_at')[:100]
        )
        receipts = list(
            SessionReceipt.objects.filter(session=session)
            .select_related('issued_by', 'supersedes_receipt')
            .order_by('-version', '-created_at')
        )
        overrides = list(
            AttendanceOverride.objects.filter(session=session)
            .select_related('user', 'student')
            .order_by('-created_at')[:100]
        )

        user = request.user
        is_tech = user.role == 'technical_operator'
        can_start = (not is_tech) and (user.role == 'super_admin' or bool(getattr(user, 'effective_can_start_sessions', False)))
        can_verify = (not is_tech) and (user.role == 'super_admin' or bool(getattr(user, 'effective_can_verify_attendance', False)))
        can_override = (not is_tech) and (user.role == 'super_admin' or bool(getattr(user, 'effective_can_override_attendance', False)))

        return Response({
            'session': AttendanceSessionSerializer(session).data,
            'clock': SessionService.get_clock_payload(session),
            'policy': policy_data,
            'roster_snapshot': {
                'frozen': frozen,
                'count': len(snapshots),
                'frozen_at': snapshots[0].frozen_at if snapshots else None,
                'results': SessionRosterSnapshotSerializer(snapshots, many=True).data,
            },
            'records': AttendanceRecordSerializer(records, many=True).data,
            'pending_observations': AttendanceObservationSerializer(pending_observations, many=True).data,
            'pending_records': AttendanceRecordSerializer(pending_records, many=True).data,
            'unknown_faces': UnknownFaceSerializer(unknown_faces, many=True).data,
            'unenrolled_flags': RecognitionLogSerializer(unenrolled_flags, many=True).data,
            'receipts': SessionReceiptSerializer(receipts, many=True).data,
            'overrides': AttendanceOverrideSerializer(overrides, many=True).data,
            'capabilities': {
                'can_start_sessions': can_start,
                'can_verify_attendance': can_verify,
                'can_override_attendance': can_override,
                'is_tech_operator': is_tech,
            },
        })


class SessionListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAdminOrLecturer]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['status', 'course', 'session_date', 'classroom']

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, AttendanceSession).select_related(
                'course', 'lecturer', 'camera_source', 'timetable', 'classroom'
        ).order_by('-session_date', '-start_time')
        qs = scope_to_lecturer(qs, self.request.user)
        qs = scope_to_department(qs, self.request.user, 'course__department')
        return qs

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return SessionCreateSerializer
        return AttendanceSessionSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [CanGradeAttendance('can_start_sessions')]
        return [IsAdminOrLecturer()]


class SessionDetailView(generics.RetrieveAPIView):
    serializer_class = AttendanceSessionSerializer
    permission_classes = [IsAdminOrLecturer]

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, AttendanceSession).select_related(
                'course', 'lecturer', 'camera_source', 'classroom')
        qs = scope_to_lecturer(qs, self.request.user)
        qs = scope_to_department(qs, self.request.user, 'course__department')
        return qs


class SessionStartView(APIView):
    """Start an attendance session (requires can_start_sessions; excludes tech_operator)."""
    permission_classes = [CanGradeAttendance('can_start_sessions')]

    def post(self, request, pk):
        session = _get_scoped_session(request, pk)
        if session is None:
            return Response({'detail': 'Session not found.'}, status=status.HTTP_404_NOT_FOUND)
        camera_id = request.data.get('camera_source_id')
        camera = None
        if camera_id:
            from apps.cameras.models import CameraSource
            try:
                camera = get_institution_queryset(
                    request.user, CameraSource).get(pk=camera_id)
            except CameraSource.DoesNotExist:
                return Response({'detail': 'Camera not found.'}, status=status.HTTP_404_NOT_FOUND)
            if (session.classroom_id and camera.classroom_id
                    and camera.classroom_id != session.classroom_id):
                return Response(
                    {'detail': 'Camera is assigned to a different classroom.'},
                    status=status.HTTP_400_BAD_REQUEST)

        try:
            session = SessionService.start_session(session, camera)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        AuditService.log(
            user=request.user,
            action='SESSION_STARTED',
            resource_type='attendance_session',
            resource_id=str(session.id),
            new_value={'status': session.status, 'camera_source_id': str(camera.id) if camera else None},
            request=request,
        )
        return Response(AttendanceSessionSerializer(session).data)


class SessionStopView(APIView):
    """Stop an active session (requires can_start_sessions; excludes tech_operator)."""
    permission_classes = [CanGradeAttendance('can_start_sessions')]

    def post(self, request, pk):
        session = _get_scoped_session(request, pk)
        if session is None:
            return Response({'detail': 'Session not found.'}, status=status.HTTP_404_NOT_FOUND)

        session = SessionService.stop_session(session)
        AuditService.log(
            user=request.user,
            action='SESSION_STOPPED',
            resource_type='attendance_session',
            resource_id=str(session.id),
            new_value={'status': session.status, 'end_time': session.end_time.isoformat() if session.end_time else None},
            request=request,
        )
        return Response(AttendanceSessionSerializer(session).data)


class SessionPauseView(APIView):
    """Pause an active session (requires can_start_sessions; excludes tech_operator)."""
    permission_classes = [CanGradeAttendance('can_start_sessions')]

    def post(self, request, pk):
        session = _get_scoped_session(request, pk)
        if session is None:
            return Response({'detail': 'Session not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            session = SessionService.pause_session(session)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        AuditService.log(
            user=request.user,
            action='SESSION_PAUSED',
            resource_type='attendance_session',
            resource_id=str(session.id),
            new_value={'status': session.status},
            request=request,
        )
        return Response(AttendanceSessionSerializer(session).data)


class SessionResumeView(APIView):
    """Resume a paused session (requires can_start_sessions; excludes tech_operator)."""
    permission_classes = [CanGradeAttendance('can_start_sessions')]

    def post(self, request, pk):
        session = _get_scoped_session(request, pk)
        if session is None:
            return Response({'detail': 'Session not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            session = SessionService.resume_session(session)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        AuditService.log(
            user=request.user,
            action='SESSION_RESUMED',
            resource_type='attendance_session',
            resource_id=str(session.id),
            new_value={'status': session.status},
            request=request,
        )
        return Response(AttendanceSessionSerializer(session).data)


class SessionExtendView(APIView):
    """
    Extend the end time of a scheduled/active/paused session.

    POST /api/v1/sessions/<pk>/extend/
      - Relative server-authoritative mode (Phase 4):
          { "minutes": 15 } | { "minutes": 30 } | { "minutes": <1..600> }
      - Absolute ISO end_time mode (backward-compatible):
          { "end_time": "2026-04-10T10:45:00Z" }
    """
    permission_classes = [CanGradeAttendance('can_start_sessions')]

    def post(self, request, pk):
        session = _get_scoped_session(request, pk)
        if session is None:
            return Response({'detail': 'Session not found or not extendable.'},
                            status=status.HTTP_404_NOT_FOUND)
        if session.status not in ('scheduled', 'active', 'paused'):
            return Response({'detail': 'Session not found or not extendable.'},
                            status=status.HTTP_404_NOT_FOUND)

        old_end = session.end_time.isoformat() if session.end_time else None
        minutes_val = request.data.get('minutes')
        if minutes_val is None:
            minutes_val = request.data.get('extend_minutes')
        new_end_str = request.data.get('end_time')

        try:
            if minutes_val is not None and str(minutes_val).strip() != '':
                try:
                    mins_int = int(minutes_val)
                except (TypeError, ValueError):
                    return Response({'detail': 'minutes must be a whole number between 1 and 600.'},
                                    status=status.HTTP_400_BAD_REQUEST)
                session = SessionService.extend_session_by_minutes(session, mins_int)
            elif new_end_str:
                from django.utils.dateparse import parse_datetime
                parsed = parse_datetime(new_end_str)
                if not parsed:
                    return Response({'detail': 'Invalid end_time.'},
                                    status=status.HTTP_400_BAD_REQUEST)
                session = SessionService.extend_session(session, parsed)
            else:
                return Response({'detail': 'Provide minutes (e.g. 15, 30) or end_time.'},
                                status=status.HTTP_400_BAD_REQUEST)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        AuditService.log(
            user=request.user,
            action='SESSION_EXTENDED',
            resource_type='attendance_session',
            resource_id=str(session.id),
            old_value={'end_time': old_end},
            new_value={
                'end_time': session.end_time.isoformat() if session.end_time else None,
                'minutes_added': minutes_val,
                'extension_count': session.extension_count,
            },
            request=request,
        )
        return Response(AttendanceSessionSerializer(session).data)


class ActiveSessionsView(APIView):
    """Get currently active sessions."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        qs = get_institution_queryset(
            request.user, AttendanceSession).filter(
                status='active').select_related('course', 'lecturer')
        qs = scope_to_lecturer(qs, request.user)
        qs = scope_to_department(qs, request.user, 'course__department')
        serializer = AttendanceSessionSerializer(qs, many=True)
        return Response(serializer.data)


class SessionRecordsView(generics.ListAPIView):
    """Get attendance records for a session."""
    permission_classes = [IsAdminOrLecturer]

    def get_queryset(self):
        session = _get_scoped_session(self.request, self.kwargs['pk'])
        from apps.attendance.models import AttendanceRecord
        if session is None:
            return AttendanceRecord.objects.none()
        return AttendanceRecord.objects.filter(
            session=session).select_related(
            'student', 'course').order_by('student__last_name',
                                          'student__first_name', 'id')

    def get_serializer_class(self):
        from apps.attendance.serializers import AttendanceRecordSerializer
        return AttendanceRecordSerializer


class SessionUnknownFacesView(generics.ListAPIView):
    """Get unknown face reports for a session."""
    permission_classes = [IsAdminOrLecturer]

    def get_queryset(self):
        from apps.recognition.models import UnknownFace
        session = _get_scoped_session(self.request, self.kwargs['pk'])
        if not session:
            return UnknownFace.objects.none()
        return UnknownFace.objects.filter(session=session).select_related(
            'session', 'session__course', 'reviewed_by', 'matched_student'
        ).order_by('-detected_at')

    def get_serializer_class(self):
        from apps.recognition.serializers import UnknownFaceSerializer
        return UnknownFaceSerializer


class SessionRecognitionLogsView(generics.ListAPIView):
    """Get recognition logs for a session."""
    permission_classes = [IsAdminOrLecturer]

    def get_queryset(self):
        from apps.recognition.models import RecognitionLog
        session = _get_scoped_session(self.request, self.kwargs['pk'])
        if not session:
            return RecognitionLog.objects.none()
        return RecognitionLog.objects.filter(
            session=session).select_related('student').order_by('-created_at')

    def get_serializer_class(self):
        from apps.recognition.serializers import RecognitionLogSerializer
        return RecognitionLogSerializer
