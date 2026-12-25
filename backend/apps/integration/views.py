"""
Integration management views — per-institution SMS connections (M5, Stage 6).

Stage 4: connector management is gated by ``can_manage_integrations``
(school_admin, technical_operator, platform super_admin by default) rather
than the role name, so a school admin can delegate to a technical operator.

Stage 6 adds connector lifecycle (create/update/delete), adapter selection
with validation, field mapping, a diagnostics endpoint (health + failure
reason), per-record sync logs with filters, and connection-scoped sync runs.
"""
from django.db.models import Q
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from facetrack.permissions import IsAdminOrLecturer, HasPermission
from facetrack.tenancy import (
    get_institution_queryset, require_institution, resolve_institution,
)
from .models import SMSConnection, SynchronizationLog, SyncRun
from .serializers import (
    SMSConnectionSerializer, SyncLogSerializer, SyncRunSerializer,
    ConnectorCSVFileSerializer,
)
from .adapter import get_adapter_for_connection

_CAN_MANAGE_INTEGRATIONS = HasPermission.require('can_manage_integrations')


class SMSConnectionListCreateView(generics.ListCreateAPIView):
    """Manage SMS connections for the institution."""
    serializer_class = SMSConnectionSerializer
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]
    pagination_class = None

    def get_queryset(self):
        return get_institution_queryset(self.request.user, SMSConnection)

    def perform_create(self, serializer):
        institution = require_institution(self.request)
        connection = serializer.save(institution=institution)
        from apps.audit.services import AuditService
        AuditService.log(
            user=self.request.user, action='SMS_CONNECTION_CREATED',
            resource_type='sms_connection', resource_id=str(connection.id),
            request=self.request,
            extra_data={'adapter_type': connection.adapter_type,
                        'name': connection.name})


class SMSConnectionDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SMSConnectionSerializer
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def get_queryset(self):
        return get_institution_queryset(self.request.user, SMSConnection)

    def perform_update(self, serializer):
        connection = serializer.save()
        from apps.audit.services import AuditService
        AuditService.log(
            user=self.request.user, action='SMS_CONNECTION_UPDATED',
            resource_type='sms_connection', resource_id=str(connection.id),
            request=self.request,
            extra_data={'adapter_type': connection.adapter_type,
                        'is_active': connection.is_active})

    def perform_destroy(self, instance):
        from apps.audit.services import AuditService
        AuditService.log(
            user=self.request.user, action='SMS_CONNECTION_DELETED',
            resource_type='sms_connection', resource_id=str(instance.id),
            request=self.request, extra_data={'name': instance.name})
        instance.delete()


class SMSConnectionHealthView(APIView):
    """Test connectivity to the configured SMS."""
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def get(self, request, pk):
        connection = get_institution_queryset(
            request.user, SMSConnection).filter(pk=pk).first()
        if not connection:
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        adapter = get_adapter_for_connection(connection)
        is_healthy = adapter.health_check()
        connection.connection_status = 'active' if is_healthy else 'error'
        connection.last_checked_at = timezone.now()
        connection.save(update_fields=['connection_status', 'last_checked_at'])
        return Response({
            'connected': is_healthy,
            'adapter_type': connection.adapter_type,
            'connection_status': connection.connection_status,
            'error': None if is_healthy else getattr(adapter, 'last_error', None),
        })


class SMSConnectionDiagnosticsView(APIView):
    """
    GET /api/v1/integration/connections/<pk>/diagnostics/

    Runs a live health check and returns everything needed to debug a
    failing connector: adapter type, configuration completeness, last error
    reason, recent sync runs and recent per-record failures.
    """
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def get(self, request, pk):
        connection = get_institution_queryset(
            request.user, SMSConnection).filter(pk=pk).first()
        if not connection:
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)

        adapter = get_adapter_for_connection(connection)
        healthy = adapter.health_check()
        connection.connection_status = 'active' if healthy else 'error'
        connection.last_checked_at = timezone.now()
        connection.save(update_fields=['connection_status', 'last_checked_at'])

        recent_runs = list(
            SyncRun.objects.filter(connection=connection)
            .order_by('-started_at')[:5])
        recent_logs = list(
            SynchronizationLog.objects.filter(
                attendance_record__session__institution=connection.institution)
            .select_related('attendance_record__student',
                            'attendance_record__course')
            .order_by('-updated_at')[:20])

        failed_logs = [log for log in recent_logs if log.sync_status == 'failed']
        checks = [
            {'key': 'reachable', 'ok': healthy,
             'detail': 'Health endpoint responded' if healthy
             else (getattr(adapter, 'last_error', None) or 'No response')},
            {'key': 'adapter_configured', 'ok': connection.adapter_type in
             ('rest', 'simulated', 'mock', 'csv'),
             'detail': f'Adapter: {connection.adapter_type}'},
            {'key': 'api_key_present', 'ok': bool(connection.get_api_key())
             if connection.adapter_type == 'rest' else True,
             'detail': 'API key stored' if connection.get_api_key()
             else ('No API key issued yet' if connection.adapter_type == 'rest'
                   else 'Not required for this adapter')},
            {'key': 'base_url_present', 'ok': bool(connection.base_url)
             if connection.adapter_type in ('rest', 'simulated') else True,
             'detail': connection.base_url or 'Not required for this adapter'},
            {'key': 'active', 'ok': connection.is_active,
             'detail': 'Connection enabled' if connection.is_active
             else 'Connection is disabled'},
        ]
        return Response({
            'connection': SMSConnectionSerializer(connection).data,
            'healthy': healthy,
            'error': None if healthy else getattr(adapter, 'last_error', None),
            'checks': checks,
            'recent_runs': SyncRunSerializer(recent_runs, many=True).data,
            'recent_failures': SyncLogSerializer(failed_logs, many=True).data,
            'failed_log_count': len(failed_logs),
        })


class SMSConnectionRotateKeyView(APIView):
    """
    POST /api/v1/integration/connections/<pk>/rotate-key/
    body: {credential: "api_key" | "webhook_secret"}

    Rotates the SMS connection credential. Requires a **recent
    authentication** (step-up): the JWT must have been issued within
    ``STEP_UP_MAX_AGE_SECONDS``. Returns the new plaintext credential once;
    only its encrypted form is stored.
    """
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def post(self, request, pk):
        from apps.authentication.stepup import require_recent_auth
        import secrets

        connection = get_institution_queryset(
            request.user, SMSConnection).filter(pk=pk).first()
        if not connection:
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)

        require_recent_auth(request)

        credential = (request.data.get('credential') or 'api_key').strip()
        if credential not in ('api_key', 'webhook_secret'):
            return Response(
                {'detail': 'credential must be "api_key" or "webhook_secret".'},
                status=status.HTTP_400_BAD_REQUEST)

        new_value = secrets.token_urlsafe(32)
        if credential == 'api_key':
            connection.set_api_key(new_value)
            connection.api_key_rotated_at = timezone.now()
            connection.save(update_fields=['_api_key_encrypted',
                                           'api_key_rotated_at', 'updated_at'])
        else:
            connection.set_webhook_secret(new_value)
            connection.webhook_secret_rotated_at = timezone.now()
            connection.save(update_fields=['_webhook_secret_encrypted',
                                           'webhook_secret_rotated_at', 'updated_at'])

        from apps.audit.services import AuditService
        AuditService.log(
            user=request.user, action='SMS_CREDENTIAL_ROTATED',
            resource_type='sms_connection', resource_id=str(connection.id),
            request=request, extra_data={'credential': credential})

        return Response({
            'credential': credential,
            'value': new_value,
            'rotated_at': (connection.api_key_rotated_at
                           if credential == 'api_key'
                           else connection.webhook_secret_rotated_at).isoformat(),
            'message': 'Credential rotated. Store the new value securely — it '
                       'will not be shown again.',
        })


class SMSInboundWebhookView(APIView):
    """
    POST /api/v1/integration/connections/<pk>/inbound-webhook/

    Receives real-time events from the school's system. Authenticated ONLY by
    HMAC-SHA256 signature (see apps.integration.webhooks) — no JWT required.

    Headers:
      X-FaceTrack-Timestamp: <unix seconds>
      X-FaceTrack-Signature: sha256=<hex hmac of "<timestamp>.<raw_body>">
    Body: {"event": "student.upserted", "data": {...}}
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, pk):
        from apps.audit.services import AuditService
        from .dead_letter import record_dead_letter_webhook
        from .webhooks import (
            SIGNATURE_HEADER, SUPPORTED_EVENTS, TIMESTAMP_HEADER,
            apply_inbound_event, verify_webhook_signature,
        )

        connection = SMSConnection.objects.filter(
            pk=pk, is_active=True).select_related('institution').first()
        if not connection or connection.adapter_type != 'rest':
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)

        secret = connection.get_webhook_secret()
        error = verify_webhook_signature(
            secret,
            request.headers.get(TIMESTAMP_HEADER, ''),
            request.headers.get(SIGNATURE_HEADER, ''),
            request.body,
        )
        if error:
            code = (status.HTTP_409_CONFLICT
                    if 'not configured' in error
                    else status.HTTP_401_UNAUTHORIZED)
            return Response({'detail': error}, status=code)

        body = request.data if isinstance(request.data, dict) else {}
        event = body.get('event', '')
        data = body.get('data') or {}

        try:
            handled, result = apply_inbound_event(
                connection.institution, event, data,
                connection.field_mapping or {})
        except ValueError as exc:
            record_dead_letter_webhook(
                institution=connection.institution,
                source_type='webhook',
                endpoint=f'inbound-webhook:{connection.id}',
                event_type=str(event),
                payload={'event': event, 'data': data},
                error_message=str(exc),
                connection=connection,
            )
            return Response({'detail': str(exc)},
                            status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            record_dead_letter_webhook(
                institution=connection.institution,
                source_type='webhook',
                endpoint=f'inbound-webhook:{connection.id}',
                event_type=str(event),
                payload={'event': event, 'data': data},
                error_message=f'{type(exc).__name__}: {exc}',
                connection=connection,
            )
            return Response({'detail': 'Webhook processing failed.'},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        if not handled:
            AuditService.log(
                user=None, action='SMS_INBOUND_WEBHOOK_IGNORED',
                resource_type='sms_connection', resource_id=str(connection.id),
                request=request, extra_data={'event': event})
            return Response({'status': 'ignored', 'event': event,
                             'supported_events': list(SUPPORTED_EVENTS)})

        AuditService.log(
            user=None, action='SMS_INBOUND_WEBHOOK_APPLIED',
            resource_type='sms_connection', resource_id=str(connection.id),
            request=request,
            extra_data={'event': event, 'result': result})
        return Response({'status': 'applied', 'event': event, 'result': result})


class RunFullSyncView(APIView):
    """
    POST /api/v1/integration/connections/<pk>/sync/

    Supports:
      - Legacy queued sync (empty body / no dry_run/guard options) -> 202 queued
      - Synchronous dry-run diff preview (``dry_run: true``) -> 200 diff preview
      - Guarded canonical sync (``dry_run: false, max_enrollment_drop_pct?, force_override_hold?``)
        -> 200 applied OR 409 Conflict when held by max_enrollment_drop_pct guard.
    """
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def post(self, request, pk):
        from .tasks import run_full_sync
        from .sync_engine import execute_canonical_sync

        connection = get_institution_queryset(
            request.user, SMSConnection).filter(pk=pk).first()
        if not connection:
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if not connection.is_active:
            return Response(
                {'detail': 'Connection is disabled. Enable it before syncing.'},
                status=status.HTTP_400_BAD_REQUEST)

        body = request.data if isinstance(request.data, dict) else {}
        dry_run = bool(body.get('dry_run', False))
        has_guard_opts = any(
            k in body for k in ('dry_run', 'max_enrollment_drop_pct', 'force_override_hold', 'mapping_override', 'synchronous')
        )

        if dry_run or body.get('synchronous') or ('max_enrollment_drop_pct' in body) or body.get('force_override_hold'):
            adapter = get_adapter_for_connection(connection)
            res = execute_canonical_sync(
                institution=connection.institution,
                adapter=adapter,
                connection=connection,
                dry_run=dry_run,
                force_override_hold=bool(body.get('force_override_hold', False)),
                mapping_override=body.get('mapping_override'),
                max_enrollment_drop_pct=body.get('max_enrollment_drop_pct'),
                actor=request.user,
                request=request,
            )
            if res['status'] == 'held':
                return Response(res, status=status.HTTP_409_CONFLICT)
            return Response(res, status=status.HTTP_200_OK)

        task = run_full_sync.delay(str(connection.id))
        return Response({
            'task_id': task.id,
            'connection_id': str(connection.id),
            'status': 'queued',
        }, status=status.HTTP_202_ACCEPTED)


class DryRunSyncView(APIView):
    """
    POST /api/v1/integration/connections/<pk>/dry-run/

    Zero-mutation dry-run diff preview across all 5 canonical DTOs
    (OrgNode, Person, Course, SectionSlot, Enrollment) + max_enrollment_drop_pct
    hold guard evaluation.
    """
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def post(self, request, pk):
        from .sync_engine import execute_canonical_sync
        from .canonical import validate_mapping_config

        connection = get_institution_queryset(
            request.user, SMSConnection).filter(pk=pk).first()
        if not connection:
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)

        body = request.data if isinstance(request.data, dict) else {}
        mapping_override = body.get('mapping_override')
        if mapping_override is not None:
            try:
                mapping_override = validate_mapping_config(mapping_override)
            except ValueError as exc:
                return Response({'field_mapping': [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)

        adapter = get_adapter_for_connection(connection)
        res = execute_canonical_sync(
            institution=connection.institution,
            adapter=adapter,
            connection=connection,
            dry_run=True,
            mapping_override=mapping_override,
            max_enrollment_drop_pct=body.get('max_enrollment_drop_pct'),
            actor=request.user,
            request=request,
        )
        return Response(res, status=status.HTTP_200_OK)


class ValidateMappingView(APIView):
    """
    POST /api/v1/integration/connections/<pk>/validate-mapping/

    Validates a canonical JSON mapping config (either from request body or the
    stored connection config) and dry-run maps sample SMS records into the 5
    canonical DTOs.
    """
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def post(self, request, pk):
        from .canonical import (
            CANONICAL_ENTITIES,
            map_raw_to_course,
            map_raw_to_enrollment,
            map_raw_to_org_node,
            map_raw_to_person,
            map_raw_to_section_slot,
            validate_mapping_config,
        )

        connection = get_institution_queryset(
            request.user, SMSConnection).filter(pk=pk).first()
        if not connection:
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)

        raw_mapping = request.data.get('field_mapping', connection.field_mapping or {})
        try:
            cleaned = validate_mapping_config(raw_mapping)
        except ValueError as exc:
            return Response({'valid': False, 'errors': [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)

        adapter = get_adapter_for_connection(connection)
        sample_limit = 3
        sample_dtos = {
            'OrgNode': [map_raw_to_org_node(r, cleaned).to_dict() for r in (adapter.fetch_org_nodes() or [])[:sample_limit] if isinstance(r, dict)],
            'Person': [map_raw_to_person(r, cleaned).to_dict() for r in (adapter.fetch_students() or [])[:sample_limit] if isinstance(r, dict)],
            'Course': [map_raw_to_course(r, cleaned).to_dict() for r in (adapter.fetch_courses() or [])[:sample_limit] if isinstance(r, dict)],
            'SectionSlot': [map_raw_to_section_slot(r, cleaned).to_dict() for r in (adapter.fetch_section_slots() or [])[:sample_limit] if isinstance(r, dict)],
            'Enrollment': [map_raw_to_enrollment(r, cleaned).to_dict() for r in (adapter.fetch_course_registrations() or [])[:sample_limit] if isinstance(r, dict)],
        }
        return Response({
            'valid': True,
            'connection_id': str(connection.id),
            'mapping_mode': 'canonical' if any(k in cleaned for k in CANONICAL_ENTITIES) else ('flat' if cleaned else 'default'),
            'cleaned_mapping': cleaned,
            'sample_mapped': sample_dtos,
        })


class IntegrationCanonicalSchemaView(APIView):
    """GET /api/v1/integration/canonical-schema/ — canonical 5-DTO schema & JSON mapping config."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        from .academic_views import CanonicalSchemaView
        return CanonicalSchemaView().get(request)


class SyncRunListView(generics.ListAPIView):
    """List sync run history for the institution (filter by connection/status)."""
    serializer_class = SyncRunSerializer
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def get_queryset(self):
        connections = get_institution_queryset(self.request.user, SMSConnection)
        qs = SyncRun.objects.filter(connection__in=connections).select_related(
            'connection').order_by('-started_at')
        connection_id = self.request.query_params.get('connection')
        if connection_id:
            qs = qs.filter(connection_id=connection_id)
        run_status = self.request.query_params.get('status')
        if run_status:
            qs = qs.filter(status=run_status)
        return qs


class SyncStatusView(APIView):
    """Attendance push sync status summary."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        institution = resolve_institution(request)
        qs = SynchronizationLog.objects.all()
        if institution:
            qs = qs.filter(attendance_record__session__institution=institution)

        total = qs.count()
        success = qs.filter(sync_status='success').count()
        failed = qs.filter(sync_status='failed').count()
        pending = qs.filter(sync_status__in=['pending', 'retrying']).count()
        recent_failures = qs.filter(sync_status='failed').order_by(
            '-updated_at').select_related(
                'attendance_record__student', 'attendance_record__course')[:10]

        return Response({
            'total': total,
            'success': success,
            'failed': failed,
            'pending': pending,
            'success_rate': round((success / total * 100) if total > 0 else 0, 1),
            'recent_failures': SyncLogSerializer(recent_failures, many=True).data,
        })


class SyncLogListView(generics.ListAPIView):
    """
    GET /api/v1/integration/sync-logs/?status=failed&search=<student>

    Per-record attendance push logs for the institution. Filterable by
    status (pending/success/failed/retrying) and student/course text.
    """
    serializer_class = SyncLogSerializer
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def get_queryset(self):
        institution = resolve_institution(self.request)
        qs = SynchronizationLog.objects.select_related(
            'attendance_record__student', 'attendance_record__course',
        ).order_by('-updated_at')
        if institution:
            qs = qs.filter(attendance_record__session__institution=institution)
        else:
            qs = qs.none()
        log_status = self.request.query_params.get('status')
        if log_status:
            qs = qs.filter(sync_status=log_status)
        search = self.request.query_params.get('search')
        if search:
            qs = qs.filter(
                Q(attendance_record__student__student_id__icontains=search) |
                Q(attendance_record__course__course_code__icontains=search))
        return qs


class PushAttendanceView(APIView):
    """Manually trigger sync for all finalized-but-unsynced records."""
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def post(self, request):
        from apps.attendance.models import AttendanceRecord
        from .tasks import sync_attendance_record

        institution = resolve_institution(request)
        qs = AttendanceRecord.objects.filter(
            sync_status=AttendanceRecord.SyncStatus.PENDING)
        if institution:
            qs = qs.filter(session__institution=institution)

        queued = 0
        for record_id in qs.values_list('id', flat=True):
            sync_attendance_record.delay(str(record_id))
            queued += 1
        return Response({'queued': queued,
                         'message': f'{queued} records queued for sync.'})


class ConnectorCSVFileListUploadView(APIView):
    """
    GET/POST /api/v1/integration/connections/<pk>/csv-files/

    Manages the roster CSV uploads backing a ``csv``-type connection.
    POST is multipart: {entity: students|courses|..., file: <students.csv>}.
    Files are capped at 10 MB / 20,000 rows and headers are validated.
    """
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    MAX_BYTES = 10 * 1024 * 1024
    MAX_ROWS = 20000

    def _connection(self, request, pk):
        return get_institution_queryset(
            request.user, SMSConnection).filter(pk=pk).first()

    def get(self, request, pk):
        from .models import ConnectorCSVFile
        connection = self._connection(request, pk)
        if not connection:
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        files = ConnectorCSVFile.objects.filter(
            connection=connection).select_related('uploaded_by')
        return Response({
            'count': files.count(),
            'results': ConnectorCSVFileSerializer(files, many=True).data,
        })

    def post(self, request, pk):
        import csv as csv_module
        from .models import ConnectorCSVFile

        connection = self._connection(request, pk)
        if not connection:
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if connection.adapter_type != 'csv':
            return Response(
                {'detail': 'CSV upload is only available for csv-type connections.'},
                status=status.HTTP_400_BAD_REQUEST)

        entity = str(request.data.get('entity', '') or '').strip()
        valid_entities = [c for c, _ in ConnectorCSVFile.Entity.choices]
        if entity not in valid_entities:
            return Response(
                {'detail': f'entity must be one of {valid_entities}.'},
                status=status.HTTP_400_BAD_REQUEST)

        upload = request.FILES.get('file')
        if upload is None:
            return Response({'detail': 'A CSV file is required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        filename = (getattr(upload, 'name', '') or '').strip()
        if not filename.lower().endswith('.csv'):
            return Response({'detail': 'Only .csv files are accepted.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if upload.size > self.MAX_BYTES:
            return Response(
                {'detail': 'File exceeds the 10 MB limit.'},
                status=status.HTTP_400_BAD_REQUEST)
        try:
            raw = upload.read().decode('utf-8-sig')
        except (UnicodeDecodeError, ValueError):
            return Response(
                {'detail': 'File must be UTF-8 encoded CSV.'},
                status=status.HTTP_400_BAD_REQUEST)
        reader = csv_module.DictReader(raw.splitlines())
        headers = [(h or '').strip() for h in (reader.fieldnames or [])]
        headers = [h for h in headers if h]
        if not headers:
            return Response({'detail': 'CSV must contain a header row.'},
                            status=status.HTTP_400_BAD_REQUEST)
        row_count = 0
        for row in reader:
            if row and any((v or '').strip() for v in row.values()):
                row_count += 1
                if row_count > self.MAX_ROWS:
                    return Response(
                        {'detail': 'CSV exceeds the 20,000 row limit.'},
                        status=status.HTTP_400_BAD_REQUEST)

        upload.seek(0)
        csv_file = ConnectorCSVFile.objects.create(
            connection=connection,
            entity=entity,
            file=upload,
            original_filename=filename[:255],
            headers=headers,
            row_count=row_count,
            uploaded_by=request.user,
        )
        from apps.audit.services import AuditService
        AuditService.log(
            user=request.user, action='SMS_CSV_UPLOADED',
            resource_type='sms_connection', resource_id=str(connection.id),
            request=request,
            extra_data={'entity': entity, 'row_count': row_count,
                        'filename': filename[:255]})
        return Response(ConnectorCSVFileSerializer(csv_file).data,
                        status=status.HTTP_201_CREATED)


class ConnectorCSVFileDetailView(APIView):
    """DELETE /api/v1/integration/connections/<pk>/csv-files/<file_id>/."""

    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def delete(self, request, pk, file_id):
        from .models import ConnectorCSVFile
        connection = get_institution_queryset(
            request.user, SMSConnection).filter(pk=pk).first()
        if not connection:
            return Response({'detail': 'Connection not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        csv_file = ConnectorCSVFile.objects.filter(
            connection=connection, pk=file_id).first()
        if not csv_file:
            return Response({'detail': 'CSV file not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        entity = csv_file.entity
        csv_file.file.delete(save=False)
        csv_file.delete()
        from apps.audit.services import AuditService
        AuditService.log(
            user=request.user, action='SMS_CSV_DELETED',
            resource_type='sms_connection', resource_id=str(connection.id),
            request=request, extra_data={'entity': entity})
        return Response(status=status.HTTP_204_NO_CONTENT)


# ── Legacy views (kept for existing frontend) ───────────────────────────────

class IntegrationHealthView(APIView):
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def get(self, request):
        from .adapter import get_school_adapter
        adapter = get_school_adapter()
        return Response({
            'school_system_connected': adapter.health_check(),
            'adapter_type': type(adapter).__name__,
        })


class SyncStudentsView(APIView):
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def post(self, request):
        from .tasks import sync_students_from_school
        task = sync_students_from_school.delay()
        return Response({'task_id': task.id, 'status': 'queued'},
                        status=status.HTTP_202_ACCEPTED)


class SyncCoursesView(APIView):
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def post(self, request):
        from .tasks import sync_courses_from_school
        task = sync_courses_from_school.delay()
        return Response({'task_id': task.id, 'status': 'queued'},
                        status=status.HTTP_202_ACCEPTED)


class SyncTimetablesView(APIView):
    permission_classes = [_CAN_MANAGE_INTEGRATIONS]

    def post(self, request):
        from .tasks import sync_timetables_from_school
        task = sync_timetables_from_school.delay()
        return Response({'task_id': task.id, 'status': 'queued'},
                        status=status.HTTP_202_ACCEPTED)
