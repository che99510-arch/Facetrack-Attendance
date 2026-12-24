"""
Camera health tasks — Phase C6.
"""
import logging
from celery import shared_task
from django.utils import timezone

logger = logging.getLogger('facetrack')

# 3 × the agent's 30 s heartbeat interval, plus slack
STALE_SECONDS = 95


@shared_task(queue='default')
def mark_stale_cameras_offline():
    """
    Periodic task: flip cameras to OFFLINE when their heartbeat has not
    arrived within the staleness window.
    """
    from datetime import timedelta
    from django.db.models import Q
    from apps.cameras.models import CameraSource

    cutoff = timezone.now() - timedelta(seconds=STALE_SECONDS)
    stale = CameraSource.objects.filter(
        is_active=True,
        health_status='online',
    ).filter(
        Q(last_heartbeat_at__lt=cutoff) | Q(last_heartbeat_at__isnull=True),
    )
    count = stale.update(health_status='offline')
    if count:
        logger.info(f'Marked {count} camera(s) OFFLINE (heartbeat stale)')
    return {'marked_offline': count}
