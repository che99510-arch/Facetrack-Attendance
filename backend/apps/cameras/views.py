import uuid
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from django.utils import timezone
from facetrack.permissions import (
    IsSuperAdmin, IsAdminOrLecturer, HasPermission, AnyOf,
)
from facetrack.tenancy import get_institution_queryset, require_institution
from .models import CameraSource
from .serializers import CameraSourceSerializer
from .services import CameraTestService, CameraHealthService

_CAN_MANAGE_DEVICES = HasPermission.require('can_manage_devices')


def _parse_optional_uuid(val, field_name):
    if not val:
        return None
    try:
        return str(uuid.UUID(str(val)))
    except (ValueError, TypeError):
        raise ValueError(f'Invalid {field_name} UUID.')


class CameraListCreateView(generics.ListCreateAPIView):
    serializer_class = CameraSourceSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [_CAN_MANAGE_DEVICES]
        # Read: admins/lecturers OR technical operators (device managers).
        return [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]

    def get_queryset(self):
        qs = get_institution_queryset(self.request.user, CameraSource).select_related(
            'classroom', 'institution', 'institution__settings'
        )
        health = self.request.query_params.get('health_status') or self.request.query_params.get('derived_health')
        if health:
            health_norm = health.strip().lower()
            if health_norm == 'degraded':
                qs = qs.filter(health_status__in=['degraded', 'error'])
            else:
                qs = qs.filter(health_status=health_norm)
        classroom_id = self.request.query_params.get('classroom')
        if classroom_id:
            qs = qs.filter(classroom_id=classroom_id)
        is_active = self.request.query_params.get('is_active')
        if is_active in ('true', '1'):
            qs = qs.filter(is_active=True)
        elif is_active in ('false', '0'):
            qs = qs.filter(is_active=False)
        search = self.request.query_params.get('search')
        if search:
            from django.db.models import Q
            qs = qs.filter(Q(name__icontains=search) |
                           Q(connection_string__icontains=search) |
                           Q(dedup_notes__icontains=search))
        return qs

    def perform_create(self, serializer):
        from apps.audit.services import AuditService
        active = serializer.validated_data.get('is_active', True)
        initial_health = CameraSource.HealthStatus.CONNECTING if active else CameraSource.HealthStatus.OFFLINE
        camera = serializer.save(
            institution=require_institution(self.request),
            health_status=initial_health,
            reported_status='connecting' if active else 'offline',
        )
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
        return get_institution_queryset(self.request.user, CameraSource).select_related(
            'classroom', 'institution', 'institution__settings'
        )

    def perform_update(self, serializer):
        from apps.audit.services import AuditService
        old_active = serializer.instance.is_active
        old_classroom = str(serializer.instance.classroom_id) if serializer.instance.classroom_id else None
        camera = serializer.save()
        # Synchronize health status if active flag flipped via PATCH
        if old_active != camera.is_active:
            if camera.is_active:
                camera.reported_status = 'connecting'
                camera.consecutive_errors = 0
                camera.last_error_message = ''
                camera.health_status = CameraSource.HealthStatus.CONNECTING
            else:
                camera.reported_status = 'offline'
                camera.health_status = CameraSource.HealthStatus.OFFLINE
            camera.save(update_fields=[
                'reported_status', 'consecutive_errors', 'last_error_message',
                'health_status', 'updated_at',
            ])
        AuditService.log(
            user=self.request.user, action='CAMERA_UPDATED',
            resource_type='camera_source', resource_id=str(camera.id),
            request=self.request,
            old_value={'is_active': old_active, 'classroom': old_classroom},
            new_value={
                'name': camera.name,
                'is_active': camera.is_active,
                'classroom': str(camera.classroom_id) if camera.classroom_id else None,
                'dedup_priority': camera.dedup_priority,
                'dedup_notes': camera.dedup_notes,
            },
        )

    def perform_destroy(self, instance):
        from apps.audit.services import AuditService
        AuditService.log(
            user=self.request.user, action='CAMERA_DELETED',
            resource_type='camera_source', resource_id=str(instance.id),
            request=self.request, extra_data={'name': instance.name})
        instance.delete()


class CameraToggleActiveView(APIView):
    """POST /api/v1/cameras/<pk>/toggle-active/ — activate or deactivate a camera."""
    permission_classes = [_CAN_MANAGE_DEVICES]

    def post(self, request, pk):
        try:
            camera = get_institution_queryset(
                request.user, CameraSource
            ).select_related('classroom', 'institution', 'institution__settings').get(pk=pk)
        except CameraSource.DoesNotExist:
            return Response({'detail': 'Camera not found.'}, status=status.HTTP_404_NOT_FOUND)

        if 'is_active' in request.data:
            raw = request.data.get('is_active')
            if isinstance(raw, bool):
                target = raw
            elif isinstance(raw, str):
                target = raw.strip().lower() in ('true', '1', 'yes')
            else:
                target = bool(raw)
        else:
            target = not camera.is_active

        old_active = camera.is_active
        camera.is_active = target
        if target:
            camera.reported_status = 'connecting'
            camera.consecutive_errors = 0
            camera.last_error_message = ''
            camera.last_error_at = None
            camera.health_status = CameraSource.HealthStatus.CONNECTING
        else:
            camera.reported_status = 'offline'
            camera.health_status = CameraSource.HealthStatus.OFFLINE
        camera.save(update_fields=[
            'is_active', 'reported_status', 'consecutive_errors',
            'last_error_message', 'last_error_at', 'health_status', 'updated_at',
        ])

        from apps.audit.services import AuditService
        AuditService.log(
            user=request.user,
            action='CAMERA_ACTIVATED' if target else 'CAMERA_DEACTIVATED',
            resource_type='camera_source',
            resource_id=str(camera.id),
            old_value={'is_active': old_active},
            new_value={'is_active': target},
            request=request,
        )
        return Response({
            'camera_id': str(camera.id),
            'is_active': camera.is_active,
            'derived_health_state': camera.derive_health_state()['state'],
            'data': CameraSourceSerializer(camera, context={'request': request}).data,
        })


class CameraApiKeyView(APIView):
    """Issue (first key) or dual-key grace rotate (re-issue) a camera's API token.

    The plaintext token is returned exactly once. Rotating an existing key
    requires recent authentication (step-up) and, when ``grace_period_seconds``
    is explicitly provided (e.g. 300s from the /devices workspace), keeps the
    previous key valid during the grace window so active live sessions are
    never dropped mid-stream.
    """
    permission_classes = [_CAN_MANAGE_DEVICES]

    def post(self, request, pk):
        try:
            camera = get_institution_queryset(
                request.user, CameraSource
            ).select_related('classroom', 'institution').get(pk=pk)
        except CameraSource.DoesNotExist:
            return Response({'detail': 'Camera not found.'}, status=status.HTTP_404_NOT_FOUND)

        rotating = bool(camera.api_key_hash)
        if rotating:
            from apps.authentication.stepup import require_recent_auth
            require_recent_auth(request)

        # Determine grace window: explicit grace_period_seconds enables dual-key
        # grace rotation; omitting it keeps immediate revocation for legacy callers.
        raw_grace = request.data.get('grace_period_seconds', None)
        if raw_grace is None and 'grace_seconds' in request.data:
            raw_grace = request.data.get('grace_seconds')
        if raw_grace is None:
            grace_sec = 0
        else:
            try:
                grace_sec = int(raw_grace)
            except (TypeError, ValueError):
                return Response(
                    {'grace_period_seconds': ['Must be an integer between 0 and 86400.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if grace_sec < 0 or grace_sec > 86400:
                return Response(
                    {'grace_period_seconds': ['Must be between 0 and 86400.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        active_session = CameraHealthService.active_session_for_camera(camera)
        if not rotating:
            res = camera.rotate_api_key(grace_period_seconds=0)
        else:
            res = camera.rotate_api_key(grace_period_seconds=grace_sec)

        from apps.audit.services import AuditService
        AuditService.log(
            user=request.user,
            action='CAMERA_KEY_ROTATED' if rotating else 'CAMERA_KEY_ISSUED',
            resource_type='camera_source', resource_id=str(camera.id),
            request=request,
            extra_data={
                'key_generation': res['key_generation'],
                'grace_period_seconds': res['grace_period_seconds'] if rotating else 0,
                'grace_key_active': res['grace_key_active'],
                'active_session_preserved': bool(active_session) and rotating and res['grace_key_active'],
            },
        )
        return Response({
            'camera_id': str(camera.id),
            'api_key': res['token'],
            'api_key_hint': res['api_key_hint'],
            'rotated': res['rotated'],
            'key_generation': res['key_generation'],
            'grace_key_active': res['grace_key_active'],
            'previous_api_key_hint': res['previous_api_key_hint'],
            'grace_expires_at': res['grace_expires_at'].isoformat() if res['grace_expires_at'] else None,
            'grace_period_seconds': res['grace_period_seconds'] if rotating else 0,
            'active_sessions_preserved': bool(active_session) and rotating and res['grace_key_active'],
            'message': (
                'Dual-key grace rotation active — both old and new keys are accepted until grace expiry. '
                'Store the new key securely; it will not be shown again.'
                if (rotating and res['grace_key_active'])
                else 'Store this key securely — it will not be shown again.'
            ),
        })


class CameraRevokeGraceKeyView(APIView):
    """POST /api/v1/cameras/<pk>/revoke-grace-key/ — immediately revoke the old grace key."""
    permission_classes = [_CAN_MANAGE_DEVICES]

    def post(self, request, pk):
        try:
            camera = get_institution_queryset(
                request.user, CameraSource).get(pk=pk)
        except CameraSource.DoesNotExist:
            return Response({'detail': 'Camera not found.'}, status=status.HTTP_404_NOT_FOUND)

        was_active = camera.has_active_grace_key()
        camera.revoke_grace_key()

        from apps.audit.services import AuditService
        AuditService.log(
            user=request.user,
            action='CAMERA_GRACE_KEY_REVOKED',
            resource_type='camera_source',
            resource_id=str(camera.id),
            request=request,
            extra_data={'was_active': was_active},
        )
        return Response({
            'camera_id': str(camera.id),
            'revoked': was_active,
            'grace_key_active': False,
            'message': 'Previous grace key revoked immediately.' if was_active else 'No active grace key to revoke.',
        })


class CameraHealthSummaryView(APIView):
    """
    GET /api/v1/cameras/health/

    Institution-wide 5-state camera health summary derived from heartbeat TTLs.
    """
    permission_classes = [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]

    def get(self, request):
        qs = get_institution_queryset(request.user, CameraSource)
        return Response(CameraHealthService.fleet_health_summary(qs))


class CameraTestView(APIView):
    """Test camera connection. Updates health_status + last_heartbeat_at so
    the health table reflects the result."""
    permission_classes = [_CAN_MANAGE_DEVICES]

    def post(self, request, pk):
        try:
            camera = get_institution_queryset(
                request.user, CameraSource
            ).select_related('institution', 'institution__settings').get(pk=pk)
        except CameraSource.DoesNotExist:
            return Response({'detail': 'Camera not found.'}, status=status.HTTP_404_NOT_FOUND)

        result = CameraTestService.test_connection(camera)
        ok = result.get('status') == 'ok'
        now = timezone.now()
        if ok:
            camera.reported_status = 'online'
            camera.consecutive_errors = 0
            camera.last_error_message = ''
            camera.last_error_at = None
            camera.last_heartbeat_at = now
            camera.health_status = CameraSource.HealthStatus.ONLINE
        else:
            camera.reported_status = 'offline'
            camera.consecutive_errors = (camera.consecutive_errors or 0) + 1
            camera.last_error_message = str(result.get('message') or 'Connection test failed')[:300]
            camera.last_error_at = now
            camera.frames_error_count = (camera.frames_error_count or 0) + 1
            camera.health_status = CameraSource.HealthStatus.OFFLINE
        camera.save(update_fields=[
            'reported_status', 'consecutive_errors', 'last_error_message',
            'last_error_at', 'last_heartbeat_at', 'frames_error_count',
            'health_status', 'updated_at',
        ])
        derived = camera.derive_health_state(now=now)
        result['health_status'] = camera.health_status
        result['derived_health_state'] = derived['state']
        result['health_reason'] = derived['reason']
        result['tested_at'] = now.isoformat()
        return Response(result)


class CameraClassroomMappingView(APIView):
    """
    GET  /api/v1/cameras/classroom-mapping/ — multi-camera classroom mapping & dedup notes
    POST /api/v1/cameras/classroom-mapping/ — assign cameras to a classroom with dedup priority/notes
    """
    def get_permissions(self):
        if self.request.method == 'POST':
            return [_CAN_MANAGE_DEVICES]
        return [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]

    def get(self, request):
        institution = require_institution(request)
        return Response(CameraHealthService.build_classroom_mapping(institution, user=request.user))

    def post(self, request):
        institution = require_institution(request)
        classroom_id = request.data.get('classroom_id')
        assignments = request.data.get('assignments')
        if not classroom_id or assignments is None:
            return Response(
                {'detail': 'classroom_id and assignments are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            parsed_cid = _parse_optional_uuid(classroom_id, 'classroom_id')
            result = CameraHealthService.apply_classroom_mapping(
                institution=institution,
                classroom_id=parsed_cid,
                assignments=assignments,
                user=request.user,
                request=request,
            )
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class CameraFleetDiagnosticsView(APIView):
    """
    GET /api/v1/cameras/diagnostics/
    Institution-scoped fleet health, classroom overlap summary, and scoped recognition/logs/.
    """
    permission_classes = [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]

    def get(self, request):
        institution = require_institution(request)
        try:
            camera_id = _parse_optional_uuid(request.query_params.get('camera_id'), 'camera_id')
            classroom_id = _parse_optional_uuid(request.query_params.get('classroom_id'), 'classroom_id')
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        rec_status = (request.query_params.get('recognition_status') or '').strip() or None
        data = CameraHealthService.build_fleet_diagnostics(
            institution=institution,
            camera_id=camera_id,
            classroom_id=classroom_id,
            recognition_status=rec_status,
            user=request.user,
        )
        return Response(data)


class CameraDetailDiagnosticsView(APIView):
    """
    GET /api/v1/cameras/<pk>/diagnostics/
    Single-camera health, dual-key status, peer classroom cameras + dedup notes, and scoped logs.
    """
    permission_classes = [AnyOf(IsAdminOrLecturer, _CAN_MANAGE_DEVICES)]

    def get(self, request, pk):
        try:
            camera = get_institution_queryset(
                request.user, CameraSource
            ).select_related('classroom', 'institution', 'institution__settings').get(pk=pk)
        except (CameraSource.DoesNotExist, ValueError):
            return Response({'detail': 'Camera not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CameraHealthService.build_camera_diagnostics(camera))


# ---------------------------------------------------------------------------
# Edge-agent endpoints — Phase C6 + Phase 5 (dual-key grace rotation + 5-state telemetry)
# ---------------------------------------------------------------------------

class CameraHeartbeatView(APIView):
    """
    POST /api/v1/cameras/<id>/heartbeat/   header: X-Camera-Key: <token>

    Accepts both the primary key and an active unexpired grace key during
    dual-key rotation without dropping live sessions. Updates 5-state health
    telemetry and reports key_mode so edge agents know when to switch keys.
    """
    permission_classes = [AllowAny]
    authentication_classes = []   # bypass JWT — key auth only

    def post(self, request, pk):
        key = request.headers.get('X-Camera-Key', '')
        reported_status = str(request.data.get('status', '') or '').strip().lower()
        error_message = str(request.data.get('error_message', '') or '').strip()

        camera = CameraSource.authenticate(
            pk, key, reported_status=reported_status, error_message=error_message
        )
        if camera is None:
            return Response({'detail': 'Invalid camera credentials.'},
                            status=status.HTTP_403_FORBIDDEN)

        # Edge-agent telemetry (frames/min throughput + agent version)
        try:
            fpm = int(request.data.get('frames_per_minute', 0) or 0)
        except (TypeError, ValueError):
            fpm = 0
        agent_version = str(request.data.get('agent_version', '') or '').strip()[:32]
        camera.frames_per_minute = max(0, min(fpm, 3600))
        if agent_version:
            camera.agent_version = agent_version
        camera.save(update_fields=['frames_per_minute', 'agent_version', 'updated_at'])

        key_mode = getattr(camera, '_authenticated_key_mode', 'primary')
        derived = camera.derive_health_state()
        return Response({
            'camera_id': str(camera.id),
            'status': derived['state'],
            'derived_health_state': derived['state'],
            'health_label': derived['label'],
            'health_reason': derived['reason'],
            'heartbeat_at': camera.last_heartbeat_at.isoformat(),
            'key_mode': key_mode,
            'rotation_in_progress': key_mode == 'grace',
            'grace_expires_at': (
                camera.previous_api_key_expires_at.isoformat()
                if key_mode == 'grace' and camera.previous_api_key_expires_at else None
            ),
        })


class CameraSubmitFrameView(APIView):
    """
    POST /api/v1/cameras/submit-frame/
    header: X-Camera-Key: <token>
    body:   { "camera_id": "<uuid>", "frame": "<base64 jpeg>",
              "timestamp": "<iso8601, optional>" }

    Authenticates via primary OR active grace key (strict institution_id scope),
    resolves the ACTIVE session assigned to that camera, stamps frame telemetry
    (processing state), and queues recognition on the 'recognition' queue.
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

        camera = CameraSource.authenticate(camera_id, key, reported_status='processing')
        if camera is None:
            return Response({'detail': 'Invalid camera credentials.'},
                            status=status.HTTP_403_FORBIDDEN)

        key_mode = getattr(camera, '_authenticated_key_mode', 'primary')
        session = self._active_session_for_camera(camera)
        if session is None:
            return Response({
                'camera_id': str(camera.id),
                'status': 'no_active_session',
                'derived_health_state': camera.derive_health_state()['state'],
                'key_mode': key_mode,
                'rotation_in_progress': key_mode == 'grace',
                'detail': 'No active session is assigned to this camera.',
            })

        camera.record_frame_submitted()
        from apps.recognition.tasks import process_camera_frame
        task = process_camera_frame.delay(
            str(session.id), frame_b64, str(camera.id))

        return Response({
            'camera_id': str(camera.id),
            'session_id': str(session.id),
            'task_id': task.id if hasattr(task, 'id') else None,
            'status': 'queued',
            'derived_health_state': camera.derive_health_state()['state'],
            'key_mode': key_mode,
            'rotation_in_progress': key_mode == 'grace',
        }, status=status.HTTP_202_ACCEPTED)

    @staticmethod
    def _active_session_for_camera(camera):
        """Prefer the session explicitly bound to this camera; otherwise any
        active session in the camera's classroom (strictly same institution)."""
        return CameraHealthService.active_session_for_camera(camera)
