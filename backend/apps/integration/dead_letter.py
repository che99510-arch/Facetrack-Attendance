"""
Dead-letter webhook & failed delivery monitor service (Phase 6).

Captures failed outbound webhooks, attendance pushes, and SMS sync failures
into ``DeadLetterWebhook`` with credentials strictly redacted.
"""
from __future__ import annotations

import logging
from django.utils import timezone

logger = logging.getLogger('facetrack')

_SENSITIVE_HEADER_KEYS = {
    'authorization', 'x-api-key', 'api-key', 'x-webhook-signature',
    'x-signature', 'secret', 'webhook-secret', 'token', 'cookie',
}


def sanitize_headers(headers: dict | None) -> dict:
    """Strip or redact any credential-bearing header before persistence."""
    if not isinstance(headers, dict):
        return {}
    clean = {}
    for k, v in headers.items():
        if str(k).strip().lower() in _SENSITIVE_HEADER_KEYS:
            clean[str(k)] = '[REDACTED]'
        else:
            clean[str(k)] = str(v)[:200]
    return clean


def record_dead_letter_webhook(
    *,
    institution,
    source_type: str = 'webhook',
    endpoint: str = '',
    event_type: str = '',
    payload: dict | None = None,
    headers: dict | None = None,
    error_message: str = '',
    response_code: int | None = None,
    connection=None,
    sync_log=None,
):
    """
    Create or update an open ``DeadLetterWebhook`` entry (idempotent on ``sync_log``).
    Never raises.
    """
    from .models import DeadLetterWebhook

    try:
        now = timezone.now()
        if sync_log is not None:
            existing = DeadLetterWebhook.objects.filter(
                sync_log=sync_log,
                status=DeadLetterWebhook.Status.DEAD_LETTER,
            ).first()
            if existing:
                existing.attempt_count += 1
                existing.error_message = (error_message or '')[:2000]
                existing.response_code = response_code
                existing.last_failed_at = now
                existing.save(update_fields=[
                    'attempt_count', 'error_message', 'response_code',
                    'last_failed_at', 'updated_at',
                ])
                return existing

        return DeadLetterWebhook.objects.create(
            institution=institution,
            connection=connection,
            sync_log=sync_log,
            source_type=source_type,
            endpoint=(endpoint or '')[:500],
            event_type=(event_type or '')[:120],
            payload=payload or {},
            headers_meta=sanitize_headers(headers),
            error_message=(error_message or '')[:2000],
            response_code=response_code,
            status=DeadLetterWebhook.Status.DEAD_LETTER,
            last_failed_at=now,
        )
    except Exception:
        logger.exception('record_dead_letter_webhook failed')
        return None
