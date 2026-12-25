"""
Platform Super Admin Console endpoints (/api/v1/platform/*).

Strictly restricted to ``IsPlatformAdmin`` (``user.role == 'super_admin'``).
Enforces explicit auditing on every privileged action and NO SILENT IMPERSONATION.
"""
from __future__ import annotations

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import SystemAuditLog
from apps.audit.services import AuditService
from apps.integration.models import DeadLetterWebhook, SynchronizationLog
from apps.users.models import User
from facetrack.permissions import IsPlatformAdmin
from .models import Institution, InstitutionApplication, ProofCode


def _dead_letter_payload(d: DeadLetterWebhook) -> dict:
    return {
        'id': str(d.id),
        'institution_id': str(d.institution_id),
        'institution_name': d.institution.name if d.institution else '',
        'institution_code': d.institution.code if d.institution else '',
        'connection_id': str(d.connection_id) if d.connection_id else None,
        'sync_log_id': str(d.sync_log_id) if d.sync_log_id else None,
        'source_type': d.source_type,
        'endpoint': d.endpoint,
        'event_type': d.event_type,
        'payload': d.payload or {},
        'headers_meta': d.headers_meta or {},
        'error_message': d.error_message,
        'response_code': d.response_code,
        'attempt_count': d.attempt_count,
        'status': d.status,
        'last_failed_at': d.last_failed_at.isoformat() if d.last_failed_at else None,
        'resolved_at': d.resolved_at.isoformat() if d.resolved_at else None,
        'resolved_by': d.resolved_by.email if d.resolved_by else None,
        'resolution_note': d.resolution_note,
        'created_at': d.created_at.isoformat() if d.created_at else None,
    }


class PlatformGlobalHealthView(APIView):
    """GET /api/v1/platform/health/ — global platform health & tenant KPIs (super_admin only)."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        services = {}
        overall = 'healthy'

        # Database (SQLite / PostgreSQL parity)
        try:
            connection.ensure_connection()
            vendor = getattr(connection, 'vendor', 'unknown')
            engine = {'postgresql': 'PostgreSQL', 'sqlite': 'SQLite'}.get(vendor, vendor)
            services['database'] = {'status': 'ok', 'engine': engine, 'vendor': vendor}
        except Exception as exc:
            services['database'] = {'status': 'error', 'detail': str(exc)}
            overall = 'degraded'

        # Cache
        try:
            cache.set('platform_health_probe', 'ok', 10)
            ok = cache.get('platform_health_probe') == 'ok'
            services['cache'] = {
                'status': 'ok' if ok else 'error',
                'backend': 'redis' if settings.USE_REDIS else 'local-memory',
            }
            if not ok:
                overall = 'degraded'
        except Exception as exc:
            services['cache'] = {'status': 'error', 'detail': str(exc)}
            overall = 'degraded'

        # Celery
        if not settings.USE_REDIS:
            services['celery'] = {
                'status': 'local_mode',
                'active_workers': 0,
                'detail': 'Redis disabled (local mode)',
            }
        else:
            try:
                from facetrack.celery import app
                active = app.control.inspect(timeout=1).active()
                services['celery'] = {
                    'status': 'ok' if active else 'no_workers',
                    'active_workers': len(active) if active else 0,
                }
            except Exception as exc:
                services['celery'] = {'status': 'error', 'detail': str(exc)}

        by_status = dict(
            Institution.objects.values_list('status').annotate(c=Count('id'))
        )
        pending_apps = InstitutionApplication.objects.filter(
            status__in=[
                InstitutionApplication.Status.SUBMITTED,
                InstitutionApplication.Status.PENDING_APPROVAL,
                InstitutionApplication.Status.PROOF_VERIFIED,
            ]
        ).count()
        open_dead_letters = DeadLetterWebhook.objects.filter(
            status=DeadLetterWebhook.Status.DEAD_LETTER
        ).count()
        resolved_dead_letters = DeadLetterWebhook.objects.filter(
            status=DeadLetterWebhook.Status.RESOLVED
        ).count()
        failed_syncs = SynchronizationLog.objects.filter(sync_status='failed').count()
        active_proof_codes = sum(1 for p in ProofCode.objects.all() if p.is_valid)
        pending_invitations = User.objects.filter(is_active=True).count()

        if open_dead_letters > 0 or failed_syncs > 0:
            overall = 'degraded' if overall == 'healthy' else overall

        services['dead_letter_webhooks'] = {
            'status': 'warning' if open_dead_letters > 0 else 'ok',
            'open_count': open_dead_letters,
            'resolved_count': resolved_dead_letters,
        }
        services['sms_sync'] = {
            'status': 'warning' if failed_syncs > 0 else 'ok',
            'failed_pushes': failed_syncs,
        }

        # Backups — latest verified run (recorded via `manage.py record_backup`)
        from apps.audit.models import BackupLog
        latest_backup = BackupLog.objects.order_by('-created_at').first()
        backup_max_age_hours = getattr(
            settings, 'BACKUP_MAX_AGE_HOURS', 24)
        if latest_backup is None:
            services['backups'] = {
                'status': 'warning',
                'detail': 'No backup run recorded yet.',
            }
            overall = 'degraded' if overall == 'healthy' else overall
        else:
            age_hours = (timezone.now() - latest_backup.created_at).total_seconds() / 3600
            stale = (latest_backup.status != BackupLog.Status.VERIFIED
                     or age_hours > backup_max_age_hours)
            services['backups'] = {
                'status': 'warning' if stale else 'ok',
                'scope': latest_backup.scope,
                'backup_status': latest_backup.status,
                'recorded_at': latest_backup.created_at.isoformat(),
                'age_hours': round(age_hours, 1),
                'max_age_hours': backup_max_age_hours,
                'size_bytes': latest_backup.size_bytes,
            }
            if stale:
                overall = 'degraded' if overall == 'healthy' else overall

        return Response({
            'status': overall,
            'checked_at': timezone.now().isoformat(),
            'services': services,
            'impersonation_enabled': False,
            'security_policy': (
                'No silent impersonation: Super Admin operates through explicit, '
                'audited institution lifecycle, approval, invite-code, and health controls.'
            ),
            'metrics': {
                'institutions_total': Institution.objects.count(),
                'institutions_by_status': by_status,
                'pending_applications': pending_apps,
                'active_hashed_invite_codes': active_proof_codes,
                'active_users_total': pending_invitations,
                'open_dead_letters': open_dead_letters,
                'resolved_dead_letters': resolved_dead_letters,
                'failed_sync_pushes': failed_syncs,
            },
        })


class PlatformDeadLetterListView(APIView):
    """GET /api/v1/platform/dead-letter/ — global dead-letter webhook monitor across all tenants."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = DeadLetterWebhook.objects.select_related(
            'institution', 'resolved_by', 'connection', 'sync_log'
        ).order_by('-last_failed_at', '-created_at')

        all_qs = DeadLetterWebhook.objects.all()
        status_filter = (request.query_params.get('status') or '').strip()
        if status_filter:
            qs = qs.filter(status=status_filter)
        institution_id = (request.query_params.get('institution_id') or '').strip()
        if institution_id:
            qs = qs.filter(institution_id=institution_id)
        source_type = (request.query_params.get('source_type') or '').strip()
        if source_type:
            qs = qs.filter(source_type=source_type)
        search = (request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(event_type__icontains=search)
                | Q(endpoint__icontains=search)
                | Q(error_message__icontains=search)
                | Q(institution__name__icontains=search)
            )

        summary = {
            'total': all_qs.count(),
            'dead_letter': all_qs.filter(status='dead_letter').count(),
            'retrying': all_qs.filter(status='retrying').count(),
            'resolved': all_qs.filter(status='resolved').count(),
            'affected_institutions': all_qs.filter(status='dead_letter')
                .values('institution_id').distinct().count(),
        }
        rows = [_dead_letter_payload(d) for d in qs[:200]]
        return Response({
            'count': qs.count(),
            'summary': summary,
            'results': rows,
        })


class PlatformDeadLetterRetryView(APIView):
    """POST /api/v1/platform/dead-letter/<uuid:pk>/retry/ — retry a failed webhook / sync delivery."""
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        entry = DeadLetterWebhook.objects.select_related(
            'institution', 'sync_log', 'connection'
        ).filter(pk=pk).first()
        if entry is None:
            return Response({'detail': 'Dead-letter entry not found.'}, status=status.HTTP_404_NOT_FOUND)

        entry.attempt_count += 1
        now = timezone.now()
        retried_live = False

        if entry.sync_log_id and entry.sync_log and entry.sync_log.attendance_record_id:
            from apps.integration.models import SMSConnection
            conn = entry.connection or SMSConnection.objects.filter(
                institution=entry.institution, is_active=True
            ).first()
            if conn is not None:
                from apps.integration.adapter import get_adapter_for_connection
                rec = entry.sync_log.attendance_record
                payload = entry.payload or {
                    'institution_id': str(entry.institution_id),
                    'facetrack_record_id': str(rec.id),
                    'attendance_status': rec.status,
                }
                try:
                    res = get_adapter_for_connection(conn).push_attendance(payload)
                    retried_live = True
                    if res.get('status') in ('success', 'skipped'):
                        entry.status = DeadLetterWebhook.Status.RESOLVED
                        entry.resolved_at = now
                        entry.resolved_by = request.user
                        entry.resolution_note = 'Delivered successfully on Super Admin retry.'
                        entry.error_message = ''
                        entry.response_code = res.get('code', 200)
                        entry.sync_log.sync_status = 'success'
                        entry.sync_log.last_attempt_at = now
                        entry.sync_log.attempt_count += 1
                        entry.sync_log.error_message = ''
                        entry.sync_log.save(update_fields=['sync_status', 'last_attempt_at', 'attempt_count', 'error_message'])
                        rec.sync_status = 'synchronized'
                        rec.synchronized_at = now
                        rec.save(update_fields=['sync_status', 'synchronized_at'])
                    else:
                        entry.status = DeadLetterWebhook.Status.DEAD_LETTER
                        entry.last_failed_at = now
                        entry.error_message = str(res.get('error') or 'Retry delivery failed')[:2000]
                        entry.response_code = res.get('code')
                except Exception as exc:
                    retried_live = True
                    entry.status = DeadLetterWebhook.Status.DEAD_LETTER
                    entry.last_failed_at = now
                    entry.error_message = str(exc)[:2000]
            else:
                entry.status = DeadLetterWebhook.Status.RETRYING
                entry.last_failed_at = now
        else:
            entry.status = DeadLetterWebhook.Status.RETRYING
            entry.last_failed_at = now

        entry.save()

        AuditService.log(
            user=request.user,
            action='DEAD_LETTER_RETRIED',
            resource_type='dead_letter_webhook',
            resource_id=str(entry.id),
            request=request,
            extra_data={
                'institution_id': str(entry.institution_id),
                'attempt_count': entry.attempt_count,
                'status': entry.status,
                'retried_live': retried_live,
            },
        )
        return Response({
            'retried': True,
            'retried_live': retried_live,
            'dead_letter': _dead_letter_payload(entry),
        })


class PlatformDeadLetterResolveView(APIView):
    """POST /api/v1/platform/dead-letter/<uuid:pk>/resolve/ — mark a dead-letter entry resolved."""
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        entry = DeadLetterWebhook.objects.select_related('institution').filter(pk=pk).first()
        if entry is None:
            return Response({'detail': 'Dead-letter entry not found.'}, status=status.HTTP_404_NOT_FOUND)

        note = (request.data.get('resolution_note') or request.data.get('note') or '').strip()
        if len(note) < 3:
            return Response(
                {'detail': 'A resolution_note (min 3 characters) is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        entry.status = DeadLetterWebhook.Status.RESOLVED
        entry.resolved_at = timezone.now()
        entry.resolved_by = request.user
        entry.resolution_note = note[:1000]
        entry.save(update_fields=['status', 'resolved_at', 'resolved_by', 'resolution_note', 'updated_at'])

        AuditService.log(
            user=request.user,
            action='DEAD_LETTER_RESOLVED',
            resource_type='dead_letter_webhook',
            resource_id=str(entry.id),
            request=request,
            extra_data={'institution_id': str(entry.institution_id), 'resolution_note': note[:200]},
        )
        return Response({
            'resolved': True,
            'dead_letter': _dead_letter_payload(entry),
        })


class PlatformInstitutionStatusView(APIView):
    """
    POST /api/v1/platform/institutions/<uuid:pk>/status/
    Explicitly updates an institution's platform lifecycle status (active,
    trial_active, suspended, archived) with required audit reason — zero impersonation.
    """
    permission_classes = [IsPlatformAdmin]

    ALLOWED = {
        Institution.Status.ACTIVE,
        Institution.Status.TRIAL_ACTIVE,
        Institution.Status.SUSPENDED,
        Institution.Status.ARCHIVED,
    }

    def post(self, request, pk):
        inst = Institution.objects.filter(pk=pk).first()
        if inst is None:
            return Response({'detail': 'Institution not found.'}, status=status.HTTP_404_NOT_FOUND)

        new_status = (request.data.get('status') or '').strip()
        reason = (request.data.get('reason') or '').strip()
        if new_status not in self.ALLOWED:
            return Response(
                {'detail': f'status must be one of {sorted(self.ALLOWED)}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(reason) < 5:
            return Response(
                {'detail': 'A reason (min 5 characters) is required for institution status changes.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        old_status = inst.status
        inst.status = new_status
        inst.save(update_fields=['status', 'updated_at'])

        AuditService.log(
            user=request.user,
            action='INSTITUTION_STATUS_UPDATED',
            resource_type='institution',
            resource_id=str(inst.id),
            old_value={'status': old_status},
            new_value={'status': new_status, 'reason': reason[:500]},
            request=request,
        )
        return Response({
            'id': str(inst.id),
            'name': inst.name,
            'code': inst.code,
            'previous_status': old_status,
            'status': inst.status,
            'reason': reason,
        })


class PlatformAuditSummaryView(APIView):
    """GET /api/v1/platform/audit-summary/ — global Super Admin audit trail (no impersonation)."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = SystemAuditLog.objects.select_related('user').order_by('-created_at')
        action_filter = (request.query_params.get('action') or '').strip()
        if action_filter:
            qs = qs.filter(action__icontains=action_filter)

        recent = [{
            'id': str(log.id),
            'action': log.action,
            'resource_type': log.resource_type,
            'resource_id': log.resource_id,
            'actor_email': log.user.email if log.user_id else 'system',
            'actor_role': log.user.role if log.user_id else None,
            'ip_address': log.ip_address,
            'extra_data': log.extra_data,
            'created_at': log.created_at.isoformat() if log.created_at else None,
        } for log in qs[:100]]

        return Response({
            'count': qs.count(),
            'impersonation_enabled': False,
            'recent_actions': recent,
        })
