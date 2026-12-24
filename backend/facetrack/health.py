"""
Health check endpoint
"""
from django.urls import path
from django.http import JsonResponse
from django.db import connection
from django.core.cache import cache
import redis
from django.conf import settings


def health_check(request):
    health = {
        'status': 'healthy',
        'services': {}
    }

    # Database check
    try:
        connection.ensure_connection()
        health['services']['database'] = 'ok'
    except Exception as e:
        health['services']['database'] = f'error: {str(e)}'
        health['status'] = 'degraded'

    # Cache check (Redis when configured, local memory otherwise)
    try:
        cache.set('health_check', 'ok', 10)
        val = cache.get('health_check')
        health['services']['cache'] = 'ok' if val == 'ok' else 'error'
    except Exception as e:
        health['services']['cache'] = f'error: {str(e)}'
        health['status'] = 'degraded'

    health['services']['cache_backend'] = (
        'redis' if settings.USE_REDIS else 'local-memory'
    )

    status_code = 200 if health['status'] == 'healthy' else 503
    return JsonResponse(health, status=status_code)


urlpatterns = [
    path('', health_check, name='health-check'),
]
