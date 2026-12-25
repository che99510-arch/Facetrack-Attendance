import csv
import io
import json
from datetime import timedelta

from django.db.models import Avg, Count, Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from facetrack.permissions import HasPermission, IsAdminOrLecturer, IsSuperAdmin
from facetrack.tenancy import get_user_department, resolve_institution
from .models import AttendanceOverride, SessionReceipt, SystemAuditLog
from .receipts import SessionReceiptService
from .serializers import AuditLogSerializer, SessionReceiptSerializer
from .services import AuditService

_CAN_MANAGE_COMPLIANCE = HasPermission.require('can_manage_compliance')


def _scoped_receipts_queryset(request):
    """Return institution- and (if applicable) department-scoped SessionReceipts."""
    user = request.user
    qs = SessionReceipt.objects.select_related(
        'session', 'session__course', 'issued_by', 'supersedes_receipt'
    ).prefetch_related('superseded_by')

    if user.role == 'super_admin':
        inst_param = request.query_params.get('institution_id')
        if inst_param:
            qs = qs.filter(institution_id=inst_param)
        return qs

    institution = resolve_institution(request)
    if not institution:
        return qs.none()
    qs = qs.filter(institution_id=institution.id)
    dept_id = get_user_department(user)
    if dept_id:
        qs = qs.filter(session__course__department_id=dept_id)
    return qs


def _scoped_audit_logs_queryset(request):
    qs = SystemAuditLog.objects.select_related('user').order_by('-created_at')
    user = request.user
    if user.role != 'super_admin':
        institution = resolve_institution(request)
        if institution:
            qs = qs.filter(user__institution_id=institution.id)
        else:
            return qs.none()
    elif request.query_params.get('institution_id'):
        qs = qs.filter(user__institution_id=request.query_params.get('institution_id'))

    action = (request.query_params.get('action') or '').strip()
    if action:
        qs = qs.filter(action__icontains=action)
    resource_type = (request.query_params.get('resource_type') or '').strip()
    if resource_type:
        qs = qs.filter(resource_type=resource_type)
    user_q = (request.query_params.get('user') or '').strip()
    if user_q:
        qs = qs.filter(user__email__icontains=user_q)
    search = (request.query_params.get('search') or '').strip()
    if search:
        qs = qs.filter(
            Q(action__icontains=search)
            | Q(resource_type__icontains=search)
            | Q(resource_id__icontains=search)
            | Q(user__email__icontains=search)
        )
    date_from = (request.query_params.get('date_from') or '').strip()
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    date_to = (request.query_params.get('date_to') or '').strip()
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)
    return qs


class AuditLogListView(generics.ListAPIView):
    serializer_class = AuditLogSerializer
    permission_classes = [_CAN_MANAGE_COMPLIANCE]
    filterset_fields = ['action', 'resource_type', 'user']

    def get_queryset(self):
        return _scoped_audit_logs_queryset(self.request)


class AuditLogExportCSVView(APIView):
    """GET /api/v1/admin-monitor/audit-logs/export/ — authenticated CSV blob export."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request):
        qs = _scoped_audit_logs_queryset(request)[:2000]
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            'id', 'created_at', 'user_email', 'action', 'resource_type',
            'resource_id', 'ip_address',
        ])
        for row in qs:
            writer.writerow([
                str(row.id),
                row.created_at.isoformat() if row.created_at else '',
                row.user.email if row.user_id else 'system',
                row.action,
                row.resource_type,
                row.resource_id,
                row.ip_address or '',
            ])
        resp = HttpResponse(buf.getvalue().encode('utf-8'), content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = 'attachment; filename="facetrack-audit-logs.csv"'
        return resp


class ComplianceSessionReceiptListView(APIView):
    """GET /api/v1/admin-monitor/session-receipts/ — list & filter HMAC/Ed25519 session receipts."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request):
        qs = _scoped_receipts_queryset(request)

        session_id = (request.query_params.get('session_id') or '').strip()
        if session_id:
            qs = qs.filter(session_id=session_id)
        receipt_type = (request.query_params.get('receipt_type') or '').strip()
        if receipt_type:
            qs = qs.filter(receipt_type=receipt_type)
        algorithm = (request.query_params.get('algorithm') or '').strip()
        if algorithm:
            qs = qs.filter(signature_algorithm__iexact=algorithm)
        is_current = (request.query_params.get('is_current') or '').strip().lower()
        if is_current in ('true', '1'):
            qs = qs.filter(is_current=True)
        elif is_current in ('false', '0'):
            qs = qs.filter(is_current=False)
        search = (request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(receipt_number__icontains=search)
                | Q(session__session_code__icontains=search)
                | Q(session__course__course_code__icontains=search)
                | Q(reason__icontains=search)
            )

        all_in_scope = _scoped_receipts_queryset(request)
        summary = {
            'total': all_in_scope.count(),
            'current_count': all_in_scope.filter(is_current=True).count(),
            'ed25519_count': all_in_scope.filter(signature_algorithm__iexact='Ed25519').count(),
            'hmac_count': all_in_scope.filter(signature_algorithm__iexact='HMAC-SHA256').count(),
            'override_revisions': all_in_scope.filter(receipt_type='override_revision').count(),
        }

        limit = min(int(request.query_params.get('limit') or 100), 200)
        rows = list(qs.order_by('-created_at', '-version')[:limit])
        return Response({
            'count': qs.count(),
            'summary': summary,
            'supported_algorithms': ['Ed25519', 'HMAC-SHA256'],
            'results': SessionReceiptSerializer(rows, many=True).data,
        })


class ComplianceSessionReceiptDetailView(APIView):
    """GET /api/v1/admin-monitor/session-receipts/<uuid:pk>/ — full receipt + lineage + crypto verification."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request, pk):
        receipt = _scoped_receipts_queryset(request).filter(pk=pk).first()
        if receipt is None:
            return Response({'detail': 'Session receipt not found.'}, status=status.HTTP_404_NOT_FOUND)

        data = SessionReceiptSerializer(receipt).data
        data['canonical_payload'] = receipt.canonical_payload or {}
        data['verification'] = SessionReceiptService.verify_receipt(receipt)
        data['chain'] = SessionReceiptService.verify_chain(receipt)
        return Response(data)


class ComplianceSessionReceiptVerifyView(APIView):
    """POST /api/v1/admin-monitor/session-receipts/<uuid:pk>/verify/ — on-demand cryptographic verification."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def post(self, request, pk):
        receipt = _scoped_receipts_queryset(request).filter(pk=pk).first()
        if receipt is None:
            return Response({'detail': 'Session receipt not found.'}, status=status.HTTP_404_NOT_FOUND)

        verification = SessionReceiptService.verify_receipt(receipt)
        chain = SessionReceiptService.verify_chain(receipt)
        AuditService.log(
            user=request.user,
            action='SESSION_RECEIPT_VERIFIED',
            resource_type='session_receipt',
            resource_id=str(receipt.id),
            request=request,
            extra_data={
                'receipt_number': receipt.receipt_number,
                'algorithm': receipt.signature_algorithm,
                'verified': verification['verified'],
                'chain_valid': chain['chain_valid'],
            },
        )
        return Response({
            'receipt_id': str(receipt.id),
            'receipt_number': receipt.receipt_number,
            'verification': verification,
            'chain': chain,
        })


class ComplianceSessionReceiptExportView(APIView):
    """GET /api/v1/admin-monitor/session-receipts/<uuid:pk>/export/ — authenticated JSON blob export."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request, pk):
        receipt = _scoped_receipts_queryset(request).filter(pk=pk).first()
        if receipt is None:
            return Response({'detail': 'Session receipt not found.'}, status=status.HTTP_404_NOT_FOUND)

        export_payload = {
            'receipt': SessionReceiptSerializer(receipt).data,
            'canonical_payload': receipt.canonical_payload or {},
            'verification': SessionReceiptService.verify_receipt(receipt),
            'chain': SessionReceiptService.verify_chain(receipt),
            'exported_at': timezone.now().isoformat(),
        }
        body = json.dumps(export_payload, indent=2, sort_keys=True, default=str).encode('utf-8')
        resp = HttpResponse(body, content_type='application/json; charset=utf-8')
        resp['Content-Disposition'] = f'attachment; filename="{receipt.receipt_number}.json"'
        return resp


class InstitutionDeadLetterListView(APIView):
    """GET /api/v1/admin-monitor/dead-letter/ — institution-scoped dead-letter webhook & sync monitor."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request):
        from apps.integration.models import DeadLetterWebhook

        user = request.user
        qs = DeadLetterWebhook.objects.select_related('institution', 'resolved_by')
        if user.role != 'super_admin':
            institution = resolve_institution(request)
            if not institution:
                return Response({'detail': 'Institution context required.'},
                                status=status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(institution_id=institution.id)
        elif request.query_params.get('institution_id'):
            qs = qs.filter(institution_id=request.query_params.get('institution_id'))

        status_filter = (request.query_params.get('status') or '').strip()
        if status_filter:
            qs = qs.filter(status=status_filter)
        source_type = (request.query_params.get('source_type') or '').strip()
        if source_type:
            qs = qs.filter(source_type=source_type)

        all_scoped = DeadLetterWebhook.objects.all()
        if user.role != 'super_admin':
            institution = resolve_institution(request)
            all_scoped = all_scoped.filter(institution_id=institution.id) if institution else all_scoped.none()

        summary = {
            'total': all_scoped.count(),
            'dead_letter': all_scoped.filter(status='dead_letter').count(),
            'retrying': all_scoped.filter(status='retrying').count(),
            'resolved': all_scoped.filter(status='resolved').count(),
        }
        items = [{
            'id': str(d.id),
            'institution_id': str(d.institution_id),
            'institution_name': d.institution.name if d.institution else '',
            'source_type': d.source_type,
            'endpoint': d.endpoint,
            'event_type': d.event_type,
            'error_message': d.error_message,
            'response_code': d.response_code,
            'attempt_count': d.attempt_count,
            'status': d.status,
            'last_failed_at': d.last_failed_at.isoformat() if d.last_failed_at else None,
            'resolved_at': d.resolved_at.isoformat() if d.resolved_at else None,
            'resolved_by': d.resolved_by.email if d.resolved_by else None,
            'resolution_note': d.resolution_note,
            'created_at': d.created_at.isoformat() if d.created_at else None,
        } for d in qs[:100]]
        return Response({'count': qs.count(), 'summary': summary, 'results': items})


class AdminDashboardView(APIView):
    """Institution-scoped system statistics for administrators."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        from apps.sessions.models import AttendanceSession
        from apps.attendance.models import AttendanceRecord
        from apps.students.models import Student
        from apps.recognition.models import UnknownFace
        from apps.integration.models import DeadLetterWebhook, SynchronizationLog

        now = timezone.now()
        today = now.date()
        last_7_days = now - timedelta(days=7)

        institution = resolve_institution(request)

        institution_id = institution.id if institution else None
        sessions = AttendanceSession.objects.all()
        records = AttendanceRecord.objects.all()
        students = Student.objects.all()
        unknown_faces = UnknownFace.objects.all()
        sync_logs = SynchronizationLog.objects.all()
        dead_letters = DeadLetterWebhook.objects.filter(status='dead_letter')

        if institution_id:
            sessions = sessions.filter(institution_id=institution_id)
            records = records.filter(session__institution_id=institution_id)
            students = students.filter(institution_id=institution_id)
            unknown_faces = unknown_faces.filter(session__institution_id=institution_id)
            sync_logs = sync_logs.filter(
                attendance_record__session__institution_id=institution_id)
            dead_letters = dead_letters.filter(institution_id=institution_id)

        # Stage 4: department-scoped admins see only their department.
        dept_id = get_user_department(request.user)
        if dept_id:
            sessions = sessions.filter(course__department_id=dept_id)
            records = records.filter(course__department_id=dept_id)
            students = students.filter(department_id=dept_id)
            unknown_faces = unknown_faces.filter(
                session__course__department_id=dept_id)
            sync_logs = sync_logs.filter(
                attendance_record__course__department_id=dept_id)

        active_sessions = sessions.filter(status='active').count()
        today_sessions = sessions.filter(session_date=today).count()
        pending_approvals = records.filter(
            status='pending_verification'
        ).count()
        unreviewed_unknown = unknown_faces.filter(reviewed=False).count()
        sync_failures = sync_logs.filter(sync_status='failed').count()
        dead_letter_count = dead_letters.count()
        total_students = students.filter(is_active=True).count()
        trained_students = students.filter(is_active=True, embedding_trained=True).count()

        weekly_attendance = records.filter(
            created_at__gte=last_7_days,
            status__in=('present', 'late')
        ).count()

        return Response({
            'active_sessions': active_sessions,
            'today_sessions': today_sessions,
            'pending_approvals': pending_approvals,
            'unreviewed_unknown_faces': unreviewed_unknown,
            'sync_failures': sync_failures,
            'dead_letter_webhooks': dead_letter_count,
            'total_students': total_students,
            'trained_students': trained_students,
            'embedding_coverage': round((trained_students / total_students * 100) if total_students else 0, 1),
            'weekly_approved_attendance': weekly_attendance,
        })


class SystemHealthView(APIView):
    """System health metrics."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        from django.conf import settings as s
        from django.core.cache import cache
        from django.db import connection

        health = {'status': 'healthy', 'components': {}}

        # DB (SQLite / PostgreSQL parity)
        try:
            connection.ensure_connection()
            vendor = getattr(connection, 'vendor', 'unknown')
            db_label = {'postgresql': 'PostgreSQL', 'sqlite': 'SQLite'}.get(vendor, vendor)
            health['components']['database'] = {'status': 'ok', 'engine': db_label, 'vendor': vendor}
        except Exception as e:
            health['components']['database'] = {'status': 'error', 'detail': str(e)}
            health['status'] = 'degraded'

        # Cache (Redis or LocMem)
        try:
            cache.set('health', '1', 5)
            val = cache.get('health')
            health['components']['cache'] = {
                'status': 'ok' if val == '1' else 'error',
                'backend': 'redis' if s.USE_REDIS else 'local-memory',
            }
            if val != '1':
                health['status'] = 'degraded'
        except Exception as e:
            health['components']['cache'] = {'status': 'error', 'detail': str(e)}
            health['status'] = 'degraded'

        # Celery (check via Redis — guard safely so local/Redis-less mode degrades cleanly without error)
        if not s.USE_REDIS:
            health['components']['celery'] = {
                'status': 'local_mode',
                'active_workers': 0,
                'detail': 'Redis disabled (local mode)',
            }
        else:
            try:
                from facetrack.celery import app
                inspect = app.control.inspect(timeout=1)
                active = inspect.active()
                health['components']['celery'] = {
                    'status': 'ok' if active else 'no_workers',
                    'active_workers': len(active) if active else 0,
                }
            except Exception as e:
                health['components']['celery'] = {'status': 'error', 'detail': str(e)}

        # Dead-letter webhook summary (institution-scoped for non-super-admin)
        try:
            from apps.integration.models import DeadLetterWebhook
            dl_qs = DeadLetterWebhook.objects.filter(status='dead_letter')
            if request.user.role != 'super_admin':
                inst = resolve_institution(request)
                dl_qs = dl_qs.filter(institution_id=inst.id) if inst else dl_qs.none()
            dl_count = dl_qs.count()
            health['components']['dead_letter_webhooks'] = {
                'status': 'warning' if dl_count > 0 else 'ok',
                'open_count': dl_count,
            }
        except Exception:
            pass

        return Response(health)


class QueueStatusView(APIView):
    """Monitor Celery queue depths."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request):
        from django.conf import settings
        if not settings.USE_REDIS:
            return Response({'queues': {}, 'note': 'Redis not configured — running in local mode'})
        try:
            import redis
            r = redis.from_url(settings.REDIS_URL)
            queues = ['recognition', 'sync', 'notifications', 'retention', 'default']
            queue_info = {q: {'pending_tasks': r.llen(q)} for q in queues}
            return Response({'queues': queue_info})
        except Exception as e:
            return Response({'error': str(e)}, status=500)


class RecognitionAnalyticsView(APIView):
    """Recognition performance analytics."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request):
        from apps.recognition.models import RecognitionLog

        last_7_days = timezone.now() - timedelta(days=7)
        logs = RecognitionLog.objects.filter(created_at__gte=last_7_days)

        # Tenant isolation + department scoping for recognition analytics.
        institution = resolve_institution(request)
        if institution:
            logs = logs.filter(session__institution_id=institution.id)
        dept_id = get_user_department(request.user)
        if dept_id:
            logs = logs.filter(session__course__department_id=dept_id)

        total = logs.count()
        high_conf = logs.filter(recognition_status='high_confidence').count()
        low_conf = logs.filter(recognition_status='low_confidence').count()
        unknown = logs.filter(recognition_status='unknown').count()
        avg_processing = logs.aggregate(avg=Avg('processing_time_ms'))['avg'] or 0

        return Response({
            'period': '7_days',
            'total_recognitions': total,
            'high_confidence': high_conf,
            'low_confidence': low_conf,
            'unknown_faces': unknown,
            'recognition_rate': round((high_conf / total * 100) if total else 0, 1),
            'avg_processing_ms': round(avg_processing, 1),
        })


class ActiveClassroomsView(APIView):
    """
    GET /api/v1/admin-monitor/active-classrooms/ — classrooms with a live
    session right now (active or paused), with the live session attached.
    Institution-scoped; department-scoped for department_admin.
    """
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        from apps.sessions.models import AttendanceSession, Classroom

        institution = resolve_institution(request)
        if not institution:
            return Response({'detail': 'Institution required.'},
                            status=status.HTTP_400_BAD_REQUEST)

        live = AttendanceSession.objects.filter(
            institution=institution,
            status__in=(AttendanceSession.Status.ACTIVE,
                        AttendanceSession.Status.PAUSED),
            classroom__isnull=False,
        ).select_related('classroom', 'course', 'lecturer')
        dept_id = get_user_department(request.user)
        if dept_id:
            live = live.filter(course__department_id=dept_id)

        results = []
        for session in live.order_by('classroom__code'):
            room = session.classroom
            results.append({
                'classroom_id': str(room.id),
                'classroom_code': room.code,
                'classroom_name': room.name,
                'building': room.building,
                'session_id': str(session.id),
                'session_status': session.status,
                'course_code': session.course.course_code,
                'course_title': session.course.course_title,
                'lecturer_name': session.lecturer.full_name
                if session.lecturer_id else '',
                'started_at': (session.start_time.isoformat()
                               if session.start_time else None),
            })
        return Response({'count': len(results), 'results': results})
