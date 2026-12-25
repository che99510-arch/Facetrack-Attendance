"""
Camera health tasks — Phase C6 & Phase 5 (5-state TTL health derivation).
"""
import logging
from celery import shared_task
from django.utils import timezone

logger = logging.getLogger('facetrack')

# Legacy constant kept for backward compatibility with tests/callers
STALE_SECONDS = 95


def sweep_camera_health_states(institution=None):
    """Synchronize persisted camera health_status with live TTL-derived 5-state values."""
    from .models import CameraSource

    now = timezone.now()
    qs = CameraSource.objects.select_related('institution', 'institution__settings')
    if institution is not None:
        qs = qs.filter(institution=institution)

    marked_offline = 0
    marked_degraded = 0
    total = 0
    for cam in qs:
        total += 1
        derived = cam.derive_health_state(now=now)['state']
        if derived == 'offline' and cam.health_status != 'offline':
            cam.health_status = 'offline'
            cam.save(update_fields=['health_status', 'updated_at'])
            marked_offline += 1
        elif derived == 'degraded' and cam.health_status in ('online', 'connecting', 'processing', 'unknown'):
            cam.health_status = 'degraded'
            cam.save(update_fields=['health_status', 'updated_at'])
            marked_degraded += 1

    return {'total': total, 'marked_offline': marked_offline, 'marked_degraded': marked_degraded}


@shared_task(queue='default')
def mark_stale_cameras_offline():
    """
    Periodic task: derive 5-state camera health from heartbeat TTLs across
    active cameras and persist degraded / offline transitions.
    """
    res = sweep_camera_health_states()
    if res['marked_offline'] or res['marked_degraded']:
        logger.info(
            f"Camera TTL sweep: marked {res['marked_offline']} OFFLINE, {res['marked_degraded']} DEGRADED"
        )
    return {'marked_offline': res['marked_offline'], 'marked_degraded': res['marked_degraded']}
