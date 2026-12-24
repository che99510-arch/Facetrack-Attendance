from rest_framework import generics
from rest_framework.views import APIView
from rest_framework.response import Response
from django.db.models import Count, Avg
from django.utils import timezone
from datetime import timedelta
from facetrack.permissions import IsSuperAdmin, IsAdminOrLecturer, HasPermission
from facetrack.tenancy import resolve_institution, get_user_department
from .models import SystemAuditLog
from .serializers import AuditLogSerializer

_CAN_MANAGE_COMPLIANCE = HasPermission.require('can_manage_compliance')


class AuditLogListView(generics.ListAPIView):
    serializer_class = AuditLogSerializer
    permission_classes = [_CAN_MANAGE_COMPLIANCE]
    filterset_fields = ['action', 'resource_type', 'user']

    def get_queryset(self):
        qs = SystemAuditLog.objects.select_related('user').order_by('-created_at')
        # Tenant isolation: platform admins see everything; institution-scoped
        # admins only see rows whose actor belongs to their own institution.
        user = self.request.user
        if user.role != 'super_admin':
            institution = resolve_institution(self.request)
            if institution:
                qs = qs.filter(user__institution_id=institution.id)
            else:
                qs = qs.none()
        return qs


class AdminDashboardView(APIView):
    """Institution-scoped system statistics for administrators."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        from apps.sessions.models import AttendanceSession
        from apps.attendance.models import AttendanceRecord
        from apps.students.models import Student
        from apps.recognition.models import UnknownFace
        from apps.integration.models import SynchronizationLog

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

        if institution_id:
            sessions = sessions.filter(institution_id=institution_id)
            records = records.filter(session__institution_id=institution_id)
            students = students.filter(institution_id=institution_id)
            unknown_faces = unknown_faces.filter(session__institution_id=institution_id)
            sync_logs = sync_logs.filter(
                attendance_record__session__institution_id=institution_id)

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
            'total_students': total_students,
            'trained_students': trained_students,
            'embedding_coverage': round((trained_students / total_students * 100) if total_students else 0, 1),
            'weekly_approved_attendance': weekly_attendance,
        })


class SystemHealthView(APIView):
    """System health metrics."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        from django.db import connection
        from django.core.cache import cache
        from django.conf import settings as s

        health = {'status': 'healthy', 'components': {}}

        # DB
        try:
            connection.ensure_connection()
            health['components']['database'] = {'status': 'ok'}
        except Exception as e:
            health['components']['database'] = {'status': 'error', 'detail': str(e)}
            health['status'] = 'degraded'

        # Cache (Redis or LocMem)
        try:
            cache.set('health', '1', 5)
            from django.conf import settings as s
            health['components']['cache'] = {
                'status': 'ok',
                'backend': 'redis' if s.USE_REDIS else 'local-memory',
            }
        except Exception as e:
            health['components']['cache'] = {'status': 'error', 'detail': str(e)}
            health['status'] = 'degraded'

        # Celery (check via Redis)
        try:
            from facetrack.celery import app
            inspect = app.control.inspect(timeout=2)
            active = inspect.active()
            health['components']['celery'] = {
                'status': 'ok' if active else 'no_workers',
                'active_workers': len(active) if active else 0
            }
        except Exception as e:
            health['components']['celery'] = {'status': 'error', 'detail': str(e)}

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
        from django.utils import timezone
        from datetime import timedelta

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
