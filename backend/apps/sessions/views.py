from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from facetrack.permissions import (
    IsSuperAdmin, IsLecturer, IsAdminOrLecturer, HasPermission,
)
from facetrack.tenancy import (
    get_institution_queryset, scope_to_department, scope_to_lecturer,
)
from .models import AttendanceSession, Classroom
from .serializers import (AttendanceSessionSerializer, SessionCreateSerializer,
                          ClassroomSerializer)
from .services import SessionService


class ClassroomListCreateView(generics.ListCreateAPIView):
    """Manage classrooms for the user's institution."""
    serializer_class = ClassroomSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsSuperAdmin()]
        return [IsAdminOrLecturer()]

    def get_queryset(self):
        qs = get_institution_queryset(self.request.user, Classroom)
        return scope_to_department(qs, self.request.user)

    def perform_create(self, serializer):
        from facetrack.tenancy import require_institution
        serializer.save(institution=require_institution(self.request))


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
            # Stage 4: starting/scheduling sessions is governed by the
            # can_start_sessions flag, not just the role name.
            return [HasPermission.require('can_start_sessions')]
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
    """Start an attendance session (requires can_start_sessions)."""
    permission_classes = [HasPermission.require('can_start_sessions')]

    def post(self, request, pk):
        session = self._get_session(request, pk)
        camera_id = request.data.get('camera_source_id')
        camera = None
        if camera_id:
            from apps.cameras.models import CameraSource
            try:
                camera = get_institution_queryset(
                    request.user, CameraSource).get(pk=camera_id)
            except CameraSource.DoesNotExist:
                return Response({'detail': 'Camera not found.'}, status=status.HTTP_404_NOT_FOUND)
            # A camera assigned to a different classroom than the session's
            # cannot be used (spec §10 unauthorized camera rejection)
            if (session.classroom_id and camera.classroom_id
                    and camera.classroom_id != session.classroom_id):
                return Response(
                    {'detail': 'Camera is assigned to a different classroom.'},
                    status=status.HTTP_400_BAD_REQUEST)

        try:
            session = SessionService.start_session(session, camera)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(AttendanceSessionSerializer(session).data)

    def _get_session(self, request, pk):
        qs = get_institution_queryset(request.user, AttendanceSession)
        qs = scope_to_lecturer(qs, request.user)
        try:
            return qs.get(pk=pk)
        except AttendanceSession.DoesNotExist:
            from rest_framework.exceptions import NotFound
            raise NotFound('Session not found.')


class SessionStopView(APIView):
    """Stop an active session (requires can_start_sessions)."""
    permission_classes = [HasPermission.require('can_start_sessions')]

    def post(self, request, pk):
        qs = get_institution_queryset(request.user, AttendanceSession)
        qs = scope_to_lecturer(qs, request.user)
        try:
            session = qs.get(pk=pk)
        except AttendanceSession.DoesNotExist:
            return Response({'detail': 'Session not found.'}, status=status.HTTP_404_NOT_FOUND)

        session = SessionService.stop_session(session)
        return Response(AttendanceSessionSerializer(session).data)


class SessionExtendView(APIView):
    """Extend the end time of an active/closed session (spec §11)."""
    permission_classes = [HasPermission.require('can_start_sessions')]

    def post(self, request, pk):
        qs = get_institution_queryset(request.user, AttendanceSession)
        qs = scope_to_lecturer(qs, request.user)
        try:
            session = qs.get(pk=pk, status__in=['active', 'scheduled'])
        except AttendanceSession.DoesNotExist:
            return Response({'detail': 'Session not found or not extendable.'},
                            status=status.HTTP_404_NOT_FOUND)

        new_end = request.data.get('end_time')
        if not new_end:
            return Response({'detail': 'end_time is required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        from django.utils.dateparse import parse_datetime
        parsed = parse_datetime(new_end)
        if not parsed:
            return Response({'detail': 'Invalid end_time.'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            session = SessionService.extend_session(session, parsed)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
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
        session = self._session()
        from apps.attendance.models import AttendanceRecord
        if session is None:
            return AttendanceRecord.objects.none()
        return AttendanceRecord.objects.filter(
            session=session).select_related('student', 'course')

    def _session(self):
        qs = get_institution_queryset(self.request.user, AttendanceSession)
        qs = scope_to_lecturer(qs, self.request.user)
        return qs.filter(pk=self.kwargs['pk']).first()

    def get_serializer_class(self):
        from apps.attendance.serializers import AttendanceRecordSerializer
        return AttendanceRecordSerializer


class SessionUnknownFacesView(generics.ListAPIView):
    """Get unknown face reports for a session."""
    permission_classes = [IsAdminOrLecturer]

    def get_queryset(self):
        from apps.recognition.models import UnknownFace
        qs = get_institution_queryset(self.request.user, AttendanceSession)
        qs = scope_to_lecturer(qs, self.request.user)
        session = qs.filter(pk=self.kwargs['pk']).first()
        if not session:
            return UnknownFace.objects.none()
        return UnknownFace.objects.filter(session=session)

    def get_serializer_class(self):
        from apps.recognition.serializers import UnknownFaceSerializer
        return UnknownFaceSerializer


class SessionRecognitionLogsView(generics.ListAPIView):
    """Get recognition logs for a session."""
    permission_classes = [IsAdminOrLecturer]

    def get_queryset(self):
        from apps.recognition.models import RecognitionLog
        qs = get_institution_queryset(self.request.user, AttendanceSession)
        qs = scope_to_lecturer(qs, self.request.user)
        session = qs.filter(pk=self.kwargs['pk']).first()
        if not session:
            return RecognitionLog.objects.none()
        return RecognitionLog.objects.filter(
            session=session).select_related('student').order_by('-created_at')

    def get_serializer_class(self):
        from apps.recognition.serializers import RecognitionLogSerializer
        return RecognitionLogSerializer
