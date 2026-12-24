"""
Audit logging service
"""
import logging
from .models import SystemAuditLog

logger = logging.getLogger('facetrack')


class AuditService:
    @staticmethod
    def log(user=None, action: str = '', resource_type: str = '',
            resource_id: str = '', old_value=None, new_value=None,
            request=None, extra_data: dict = None):
        """Create an audit log entry."""
        try:
            ip = None
            user_agent = ''
            if request:
                ip = AuditService._get_client_ip(request)
                user_agent = request.META.get('HTTP_USER_AGENT', '')[:500]

            SystemAuditLog.objects.create(
                user=user,
                action=action,
                resource_type=resource_type,
                resource_id=str(resource_id) if resource_id else '',
                old_value=old_value,
                new_value=new_value,
                ip_address=ip,
                user_agent=user_agent,
                extra_data=extra_data or {},
            )
        except Exception as e:
            logger.error(f'Audit log failed: {e}')

    @staticmethod
    def _get_client_ip(request):
        x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded:
            return x_forwarded.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR')
