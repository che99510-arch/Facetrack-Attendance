"""
Custom JSON renderer for consistent API response format
"""
from rest_framework.renderers import JSONRenderer
from django.utils import timezone
import json


class FaceTrackJSONRenderer(JSONRenderer):
    """
    Wraps all API responses in a standard envelope:
    {
        "status": "success" | "error",
        "data": { ... },
        "message": "...",
        "timestamp": "..."
    }
    """

    def render(self, data, accepted_media_type=None, renderer_context=None):
        response = renderer_context.get('response') if renderer_context else None
        status_code = response.status_code if response else 200

        if status_code >= 400:
            # Error responses are handled by custom_exception_handler
            envelope = data
        else:
            envelope = {
                'status': 'success',
                'data': data,
                'timestamp': timezone.now().isoformat(),
            }

        return super().render(envelope, accepted_media_type, renderer_context)
