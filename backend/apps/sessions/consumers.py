"""
WebSocket consumer for live attendance session updates
"""
import asyncio
import json
import logging
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async

logger = logging.getLogger('facetrack')


class AttendanceSessionConsumer(AsyncWebsocketConsumer):
    """
    WebSocket consumer for the lecturer's live session dashboard.
    Broadcasts:
    - recognition_update: new face recognized
    - session_status_update: session started/stopped/closed
    - unknown_face_alert: unknown face detected
    - attendance_update: attendance record created/updated
    """

    async def connect(self):
        self.session_id = self.scope['url_route']['kwargs']['session_id']
        self.group_name = f'session_{self.session_id}'
        user = self.scope.get('user')

        if not user or not user.is_authenticated:
            await self.close(code=4001)
            return

        # Verify user has access to this session
        has_access = await self._check_session_access(user, self.session_id)
        if not has_access:
            await self.close(code=4003)
            return

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        logger.info(f'WS connected: user={user.id} session={self.session_id}')

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive(self, text_data):
        """Handle messages from the client (e.g., frame submission)."""
        try:
            data = json.loads(text_data)
            msg_type = data.get('type')

            if msg_type == 'submit_frame':
                await self._handle_frame_submission(data)
            elif msg_type == 'ping':
                await self.send(text_data=json.dumps({'type': 'pong'}))
        except json.JSONDecodeError:
            pass

    async def _handle_frame_submission(self, data):
        """Queue a frame for recognition processing.

        Dispatch runs in a worker thread, fire-and-forget: on eager
        deployments (no broker) .delay() executes the task inline, and
        sync ORM is forbidden in the event loop (every frame died with
        SynchronousOnlyOperation). Failures surface via the done callback.
        """
        from asgiref.sync import sync_to_async
        frame_b64 = data.get('frame')
        if not frame_b64:
            return
        future = asyncio.ensure_future(
            sync_to_async(self._dispatch_frame, thread_sensitive=False)(
                self.session_id, frame_b64, data.get('timestamp', ''))
        )
        future.add_done_callback(self._log_frame_failure)

    @staticmethod
    def _dispatch_frame(session_id, frame_b64, timestamp):
        from django.db import close_old_connections
        from apps.recognition.tasks import process_recognition_frame
        try:
            return process_recognition_frame.delay(
                session_id, frame_b64, timestamp)
        finally:
            # Worker-pool threads are reused: never hand the next frame a
            # stale connection (post-sleep/wake this raises on first use).
            close_old_connections()

    def _log_frame_failure(self, future):
        try:
            future.result()
        except Exception:
            logger.exception(
                f'Frame processing failed for session {self.session_id}')

    # --- Group message handlers ---

    async def recognition_update(self, event):
        await self.send(text_data=json.dumps({
            'type': 'recognition_update',
            **event['data']
        }))

    async def session_status_update(self, event):
        await self.send(text_data=json.dumps({
            'type': 'session_status_update',
            **event['data']
        }))

    async def unknown_face_alert(self, event):
        await self.send(text_data=json.dumps({
            'type': 'unknown_face_alert',
            **event['data']
        }))

    async def unenrolled_face_alert(self, event):
        await self.send(text_data=json.dumps({
            'type': 'unenrolled_face_alert',
            **event['data']
        }))

    async def attendance_update(self, event):
        await self.send(text_data=json.dumps({
            'type': 'attendance_update',
            **event['data']
        }))

    @database_sync_to_async
    def _check_session_access(self, user, session_id):
        """Stage 4: session-level access for live dashboards.

        - super_admin: any session
        - school_admin / department_admin / attendance_officer: sessions
          inside their own institution (department admins additionally
          restricted to their department)
        - lecturer: only sessions they own
        - everyone else (incl. students, technical operators): denied
        """
        from apps.sessions.models import AttendanceSession
        from facetrack.tenancy import get_user_department

        if user.role == 'super_admin':
            return True
        if user.role in ('school_admin', 'department_admin', 'attendance_officer'):
            qs = AttendanceSession.objects.filter(
                id=session_id, institution_id=user.institution_id)
            if user.role == 'department_admin':
                dept_id = get_user_department(user)
                if not dept_id:
                    return False
                qs = qs.filter(course__department_id=dept_id)
            return qs.exists()
        if user.role == 'lecturer':
            return AttendanceSession.objects.filter(
                id=session_id, lecturer=user
            ).exists()
        return False
