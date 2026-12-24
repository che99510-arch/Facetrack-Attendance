"""
WebSocket consumer for bulk-enrollment progress — Phase C5.3.

Staff (admins / lecturers / technical operators) connect to
``ws/bulk-enroll/`` and receive ``bulk_progress`` snapshots while a
BulkEnrollmentJob is running for their institution. Reuses the existing
Channels infrastructure and the notifications channel-layer config.

The group name is derived from the authenticated user's resolved institution,
so a user can only ever receive progress for their own institution.
"""
import json
import logging

from channels.generic.websocket import AsyncWebsocketConsumer

logger = logging.getLogger('facetrack')

ALLOWED_ROLES = {
    'super_admin', 'school_admin', 'department_admin',
    'lecturer', 'attendance_officer', 'technical_operator',
}


class BulkEnrollProgressConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        user = self.scope.get('user')
        if not user or not user.is_authenticated:
            await self.close(code=4001)
            return
        if getattr(user, 'role', None) not in ALLOWED_ROLES:
            await self.close(code=4003)
            return

        institution_id = await self._resolve_institution(user)
        if not institution_id:
            await self.close(code=4003)
            return

        self.group_name = f'bulk_enroll_{institution_id}'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        group = getattr(self, 'group_name', None)
        if group:
            await self.channel_layer.group_discard(group, self.channel_name)

    async def bulk_progress(self, event):
        await self.send(text_data=json.dumps({
            'type': 'bulk_progress',
            **event['data'],
        }))

    @staticmethod
    async def _resolve_institution(user):
        """Resolve the user's active institution without blocking the loop.

        Mirrors facetrack.tenancy.resolve_institution for a bare user (no
        HTTP request): platform super admins have no single institution, so
        they are not subscribed to any group.
        """
        from asgiref.sync import sync_to_async

        def _resolve():
            try:
                if getattr(user, 'role', None) == 'super_admin':
                    return None
                from apps.institutions.models import InstitutionMembership
                memberships = InstitutionMembership.objects.filter(user=user)
                if memberships.exists():
                    target = memberships.filter(is_default=True).first() \
                        or memberships.first()
                    return str(target.institution_id)
                if getattr(user, 'institution_id', None):
                    return str(user.institution_id)
                return None
            except Exception:
                return None

        return await sync_to_async(_resolve)()
