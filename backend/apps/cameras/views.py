from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from django.utils import timezone
from facetrack.permissions import (
    IsSuperAdmin, IsAdminOrLecturer, HasPermission, AnyOf,
)
from facetrack.tenancy import get_institution_queryset
from .models import CameraSource
from .serializers import CameraSourceSerializer
from .services import CameraTestService

_CAN_MANAGE_DEVICES = HasPermission.require('can_manage_devices')


class CameraListCreateView(generics.ListCreateAPIView):
    serializer_class = CameraSourceSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [_CAN_MANAGE_DEVICES]
        # Read: admins/lecturers OR technical operators (device managers).
        return [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]

    def get_queryset(self):
        qs = get_institution_queryset(self.request.user, CameraSource).select_related(
            'classroom')
        health = self.request.query_params.get('health_status')
        if health:
            qs = qs.filter(health_status=health)
        search = self.request.query_params.get('search')
        if search:
            from django.db.models import Q
            qs = qs.filter(Q(name__icontains=search) |
                           Q(connection_string__icontains=search))
        return qs

    def perform_create(self, serializer):
        from facetrack.tenancy import require_institution
        from apps.audit.services import AuditService
        camera = serializer.save(institution=require_institution(self.request))
        AuditService.log(
            user=self.request.user, action='CAMERA_CREATED',
            resource_type='camera_source', resource_id=str(camera.id),
            request=self.request,
            extra_data={'name': camera.name, 'source_type': camera.source_type})


class CameraDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = CameraSourceSerializer

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]
        return [_CAN_MANAGE_DEVICES]

    def get_queryset(self):
        return get_institution_queryset(self.request.user, CameraSource)

    def perform_update(self, serializer):
        from apps.audit.services import AuditService
        camera = serializer.save()
        AuditService.log(
            user=self.request.user, action='CAMERA_UPDATED',
            resource_type='camera_source', resource_id=str(camera.id),
            request=self.request,
            extra_data={'name': camera.name, 'is_active': camera.is_active})

    def perform_destroy(self, instance):
        from apps.audit.services import AuditService
        AuditService.log(
            user=self.request.user, action='CAMERA_DELETED',
            resource_type='camera_source', resource_id=str(instance.id),
            request=self.request, extra_data={'name': instance.name})
        instance.delete()


class CameraApiKeyView(APIView):
    """Issue (or re-issue) the camera's API token.
    The plaintext token is returned exactly once. Rotating an existing key
    requires a recent authentication (step-up); issuing the first key does
    not."""
    permission_classes = [_CAN_MANAGE_DEVICES]

    def post(self, request, pk):
        try:
            camera = get_institution_queryset(
                request.user, CameraSource).get(pk=pk)
        except CameraSource.DoesNotExist:
            return Response({'detail': 'Camera not found.'}, status=status.HTTP_404_NOT_FOUND)

        rotating = bool(camera.api_key_hash)
        if rotating:
            from apps.authentication.stepup import require_recent_auth
            require_recent_auth(request)

        token = camera.issue_api_key()
        from apps.audit.services import AuditService
        AuditService.log(
            user=request.user,
            action='CAMERA_KEY_ROTATED' if rotating else 'CAMERA_KEY_ISSUED',
            resource_type='camera_source', resource_id=str(camera.id),
            request=request)
        return Response({
            'camera_id': str(camera.id),
            'api_key': token,
            'api_key_hint': camera.api_key_hint,
            'rotated': rotating,
            'message': 'Store this key securely — it will not be shown again.',
        })


class CameraHealthSummaryView(APIView):
    """
    GET /api/v1/cameras/health/

    Institution-wide camera health summary for the health table: totals by
    health status, how many are active and how many have a key issued.
    """
    permission_classes = [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]

    def get(self, request):
        from django.db.models import Count
        qs = get_institution_queryset(request.user, CameraSource)
        counts = {row['health_status']: row['n']
                  for row in qs.values('health_status').annotate(n=Count('id'))}
        total = qs.count()
        active = qs.filter(is_active=True).count()
        keyed = qs.exclude(api_key_hash='').count()
        return Response({
            'total': total,
            'active': active,
            'with_key': keyed,
            'online': counts.get('online', 0),
            'degraded': counts.get('degraded', 0),
            'offline': counts.get('offline', 0),
            'unknown': counts.get('unknown', 0),
        })


class CameraTestView(APIView):
    """Test camera connection. Updates health_status + last_heartbeat_at so
    the health table reflects the result."""
    permission_classes = [_CAN_MANAGE_DEVICES]

    def post(self, request, pk):
        try:
            camera = get_institution_queryset(
                request.user, CameraSource).get(pk=pk)
        except CameraSource.DoesNotExist:
            return Response({'detail': 'Camera not found.'}, status=status.HTTP_404_NOT_FOUND)

        result = CameraTestService.test_connection(camera)
        camera.health_status = 'online' if result.get('status') == 'ok' else 'offline'
        camera.last_heartbeat_at = timezone.now()
        camera.save(update_fields=['health_status', 'last_heartbeat_at', 'updated_at'])
        result['health_status'] = camera.health_status
        result['tested_at'] = camera.last_heartbeat_at.isoformat()
        return Response(result)


# ---------------------------------------------------------------------------
# Edge-agent endpoints — Phase C6
#
# These are authenticated with the CAMERA API KEY (X-Camera-Key header), not
# with a user JWT, because the submitter is a device (Raspberry Pi / mini PC
# driving a USB or IP camera), not a person. Do not require DRF auth here;
# the key IS the authorization and its failure must be a clean 403.
# ---------------------------------------------------------------------------

class CameraHeartbeatView(APIView):
    """
    POST /api/v1/cameras/<id>/heartbeat/   header: X-Camera-Key: <token>

    Marks the camera ONLINE and stamps last_heartbeat_at. The health monitor
    flags cameras whose heartbeat stops.
    """
    permission_classes = [AllowAny]
    authentication_classes = []   # bypass JWT — key auth only

    def post(self, request, pk):
        key = request.headers.get('X-Camera-Key', '')
        camera = CameraSource.authenticate(pk, key)
        if camera is None:
            return Response({'detail': 'Invalid camera credentials.'},
                            status=status.HTTP_403_FORBIDDEN)
        return Response({
            'camera_id': str(camera.id),
            'status': 'online',
            'heartbeat_at': camera.last_heartbeat_at.isoformat(),
        })


class CameraSubmitFrameView(APIView):
    """
    POST /api/v1/cameras/submit-frame/
    header: X-Camera-Key: <token>
    body:   { "camera_id": "<uuid>", "frame": "<base64 jpeg>",
              "timestamp": "<iso8601, optional>" }

    Authenticates the camera, resolves the ACTIVE session assigned to that
    camera (by explicit session-camera assignment, else by classroom), and
    queues recognition on the 'recognition' queue.

    Responses:
      202 — frame queued for recognition
      200 — camera authenticated but no active session right now
            (agent keeps capturing; heartbeat continues)
      400 — malformed payload
      403 — invalid camera credentials
      404 — camera not found / inactive
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        key = request.headers.get('X-Camera-Key', '')
        camera_id = request.data.get('camera_id')
        frame_b64 = request.data.get('frame')

        if not camera_id or not frame_b64:
            return Response(
                {'detail': 'camera_id and frame are required.'},
                status=status.HTTP_400_BAD_REQUEST)

        camera = CameraSource.authenticate(camera_id, key)
        if camera is None:
            return Response({'detail': 'Invalid camera credentials.'},
                            status=status.HTTP_403_FORBIDDEN)

        session = self._active_session_for_camera(camera)
        if session is None:
            return Response({
                'camera_id': str(camera.id),
                'status': 'no_active_session',
                'detail': 'No active session is assigned to this camera.',
            })

        from apps.recognition.tasks import process_camera_frame
        task = process_camera_frame.delay(
            str(session.id), frame_b64, str(camera.id))

        return Response({
            'camera_id': str(camera.id),
            'session_id': str(session.id),
            'task_id': task.id if hasattr(task, 'id') else None,
            'status': 'queued',
        }, status=status.HTTP_202_ACCEPTED)

    @staticmethod
    def _active_session_for_camera(camera):
        """Prefer the session explicitly bound to this camera; otherwise any
        active session in the camera's classroom."""
        from apps.sessions.models import AttendanceSession
        qs = AttendanceSession.objects.filter(
            status='active', institution=camera.institution)
        session = qs.filter(camera_source=camera).select_related(
            'course', 'lecturer', 'institution').first()
        if session:
            return session
        if camera.classroom_id:
            return qs.filter(classroom_id=camera.classroom_id).select_related(
                'course', 'lecturer', 'institution').first()
        return None
