"""
FaceTrack WebSocket URL Routing
"""
from django.urls import re_path
from apps.sessions.consumers import AttendanceSessionConsumer
from apps.notifications.consumers import NotificationConsumer
from apps.audit.consumers import AdminMonitorConsumer
from apps.embeddings.consumers import BulkEnrollProgressConsumer

websocket_urlpatterns = [
    # Live attendance session updates (lecturer dashboard)
    re_path(r'ws/session/(?P<session_id>[0-9a-f-]+)/$', AttendanceSessionConsumer.as_asgi()),

    # Real-time notifications
    re_path(r'ws/notifications/$', NotificationConsumer.as_asgi()),

    # Admin system monitor
    re_path(r'ws/admin/monitor/$', AdminMonitorConsumer.as_asgi()),

    # Bulk-enrollment progress (Phase C5.3)
    re_path(r'ws/bulk-enroll/$', BulkEnrollProgressConsumer.as_asgi()),
]
