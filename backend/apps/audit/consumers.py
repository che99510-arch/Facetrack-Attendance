"""
WebSocket consumer for admin system monitoring
"""
import json
import logging
from channels.generic.websocket import AsyncWebsocketConsumer

logger = logging.getLogger('facetrack')


class AdminMonitorConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        user = self.scope.get('user')
        if not user or not user.is_authenticated or user.role != 'super_admin':
            await self.close(code=4003)
            return

        self.group_name = 'admin_monitor'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def system_event(self, event):
        await self.send(text_data=json.dumps({
            'type': 'system_event',
            **event['data']
        }))

    async def queue_update(self, event):
        await self.send(text_data=json.dumps({
            'type': 'queue_update',
            **event['data']
        }))
