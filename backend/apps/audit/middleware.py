"""
Audit middleware — logs write operations automatically
"""
import logging

logger = logging.getLogger('facetrack')

AUDITED_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}
EXCLUDED_PATHS = {'/api/v1/auth/refresh/', '/api/v1/health/'}


class AuditLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if (request.method in AUDITED_METHODS and
                request.path not in EXCLUDED_PATHS and
                hasattr(request, 'user') and
                request.user.is_authenticated and
                response.status_code < 400):
            try:
                from .services import AuditService
                AuditService.log(
                    user=request.user,
                    action=f'{request.method} {request.path}',
                    resource_type=self._extract_resource_type(request.path),
                    request=request,
                )
            except Exception as e:
                logger.error(f'Audit middleware error: {e}')

        return response

    @staticmethod
    def _extract_resource_type(path: str) -> str:
        parts = [p for p in path.split('/') if p and p != 'api']
        return parts[1] if len(parts) > 1 else parts[0] if parts else 'unknown'
