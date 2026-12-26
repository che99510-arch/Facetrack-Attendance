"""
FaceTrack HTTP Email Backend — ESP adapter for Render Free.

Render's free tier blocks outbound SMTP ports (25/465/587), so production
email goes through an HTTP email API (ESP) instead of Django's SMTP
backend. Set::

    EMAIL_BACKEND=facetrack.email_backend.ESPEmailBackend
    FACETRACK_EMAIL_PROVIDER=resend        # or brevo
    FACETRACK_EMAIL_API_KEY=...            # re_... / xkeysib-...
    DEFAULT_FROM_EMAIL=noreply@yourdomain  # must be a verified sender

All ESP calls use plain ``urllib`` (stdlib) so no SDK dependency is added.
Timeouts are bounded (EMAIL_TIMEOUT, default 30 s) and the API key is
never logged — failures log the provider name, HTTP status, and a
truncated, key-redacted snippet of the ESP error body.
"""
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger('facetrack')


def _safe_error_body(exc, api_key):
    """Return a log-safe snippet of an ESP HTTP error body.

    Providers explain rejections in the body (e.g. Resend's 403 tells you
    whether the FROM domain is unverified or the TO address breaks test
    mode). The snippet is whitespace-collapsed, truncated, and scrubbed of
    the API key in case the provider echoes config back.
    """
    try:
        raw = exc.read().decode('utf-8', 'replace')
    except Exception:
        return ''
    if api_key and api_key in raw:
        raw = raw.replace(api_key, '[REDACTED]')
    raw = ' '.join(raw.split())
    if len(raw) > 300:
        raw = raw[:300] + '…'
    return f' — {raw}' if raw else ''


PROVIDERS = {
    'resend': 'https://api.resend.com/emails',
    'brevo': 'https://api.brevo.com/v3/smtp/email',
}


class ESPEmailBackend(BaseEmailBackend):
    """Django email backend that delivers via Resend or Brevo HTTPS APIs."""

    def send_messages(self, email_messages):
        provider = getattr(settings, 'FACETRACK_EMAIL_PROVIDER', 'resend').lower()
        api_key = getattr(settings, 'FACETRACK_EMAIL_API_KEY', '')
        if provider not in PROVIDERS:
            if not self.fail_silently:
                raise ValueError(
                    f'Unsupported FACETRACK_EMAIL_PROVIDER: {provider!r} '
                    f'(expected one of {sorted(PROVIDERS)})')
            return 0
        if not api_key:
            if not self.fail_silently:
                raise ValueError('FACETRACK_EMAIL_API_KEY is not configured')
            return 0

        sent = 0
        for message in email_messages:
            try:
                self._deliver(provider, api_key, message)
            except Exception:
                if not self.fail_silently:
                    raise
            else:
                sent += 1
        return sent

    # ── providers ────────────────────────────────────────────────────────────

    def _deliver(self, provider, api_key, message):
        to_addrs = [str(a) for a in (message.to or [])]
        if not to_addrs:
            raise ValueError('Email has no recipients')
        html_body = None
        for content, mimetype in getattr(message, 'alternatives', None) or []:
            if mimetype == 'text/html':
                html_body = content
                break

        if provider == 'resend':
            payload = {
                'from': str(message.from_email),
                'to': to_addrs,
                'subject': str(message.subject),
                'text': str(message.body or ''),
            }
            if html_body:
                payload['html'] = html_body
            if message.cc:
                payload['cc'] = [str(a) for a in message.cc]
            if message.reply_to:
                payload['reply_to'] = [str(a) for a in message.reply_to]
            headers = {
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
                'Accept': 'application/json',
                # api.resend.com sits behind Cloudflare, which 403s (error
                # 1010) requests carrying urllib's default
                # "Python-urllib/x.y" bot signature. Identify as FaceTrack.
                'User-Agent': 'FaceTrack/1.0 (+transactional-email)',
            }
        else:  # brevo
            payload = {
                'sender': {'email': str(message.from_email)},
                'to': [{'email': addr} for addr in to_addrs],
                'subject': str(message.subject),
                'textContent': str(message.body or ''),
            }
            if html_body:
                payload['htmlContent'] = html_body
            if message.cc:
                payload['cc'] = [{'email': str(a)} for a in message.cc]
            if message.reply_to:
                payload['replyTo'] = {'email': str(message.reply_to[0])}
            headers = {
                'api-key': api_key,
                'Content-Type': 'application/json',
                'Accept': 'application/json',
                # Same Cloudflare rationale as the Resend branch above.
                'User-Agent': 'FaceTrack/1.0 (+transactional-email)',
            }

        timeout = getattr(settings, 'EMAIL_TIMEOUT', 30)
        request = urllib.request.Request(
            PROVIDERS[provider],
            data=json.dumps(payload).encode('utf-8'),
            headers=headers,
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            logger.error('ESP email failed (%s): HTTP %s%s', provider,
                         exc.code, _safe_error_body(exc, api_key))
            raise
        except OSError as exc:
            logger.error('ESP email failed (%s): %s', provider, exc)
            raise
        if status >= 400:
            logger.error('ESP email failed (%s): HTTP %s', provider, status)
            raise RuntimeError(f'{provider} email API returned HTTP {status}')
        logger.info('ESP email sent (%s) → %s', provider, to_addrs)
