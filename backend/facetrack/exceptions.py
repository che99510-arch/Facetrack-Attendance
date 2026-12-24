"""
Custom exception handler for consistent error responses
"""
from rest_framework.views import exception_handler
from rest_framework.response import Response
from django.utils import timezone
import logging

logger = logging.getLogger('facetrack')


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)

    if response is not None:
        error_data = {
            'status': 'error',
            'error': {
                'code': _get_error_code(response.status_code, exc),
                'message': _get_error_message(response.data),
                'details': response.data if isinstance(response.data, dict) else {'non_field_errors': response.data},
            },
            'timestamp': timezone.now().isoformat(),
        }
        response.data = error_data

    return response


def _get_error_code(status_code, exc=None):
    """Map an HTTP status to the stable error code the frontend branches on.

    Exceptions that carry a more specific machine-readable code (e.g.
    ``StepUpRequired`` with ``step_up_required``) keep it, so clients can
    tell "re-authenticate and retry" apart from a plain permission denial.
    """
    # A subclass of APIException exposes ``default_code`` (e.g. the
    # step-up marker). Prefer it over the generic status mapping, but skip
    # DRF's built-in generic codes so 400/403 still read as
    # VALIDATION_ERROR / PERMISSION_DENIED.
    specific = getattr(exc, 'default_code', None) or getattr(exc, 'code', None)
    if specific and specific not in {
            'invalid', 'permission_denied', 'authentication_failed',
            'not_found', 'method_not_allowed', 'throttled', 'parse_error',
            'not_authenticated', 'unsupported_media_type',
            'throttled_wait', 'error'}:
        return specific
    codes = {
        400: 'VALIDATION_ERROR',
        401: 'AUTHENTICATION_FAILED',
        403: 'PERMISSION_DENIED',
        404: 'NOT_FOUND',
        405: 'METHOD_NOT_ALLOWED',
        409: 'CONFLICT',
        429: 'RATE_LIMIT_EXCEEDED',
        500: 'INTERNAL_SERVER_ERROR',
    }
    return codes.get(status_code, 'ERROR')


def _get_error_message(data):
    if isinstance(data, dict):
        if 'detail' in data:
            return str(data['detail'])
        return 'Validation failed'
    if isinstance(data, list):
        return str(data[0]) if data else 'An error occurred'
    return str(data)
