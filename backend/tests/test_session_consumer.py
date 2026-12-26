"""
Session WebSocket consumer tests (live frame dispatch):
- submit_frame dispatches recognition in a worker thread, never the event
  loop. On eager deployments (no broker) .delay() runs the task inline,
  and sync ORM in the loop thread kills every frame with
  SynchronousOnlyOperation.
- Empty frames are dropped without dispatching.
"""
import asyncio
import pytest
from unittest.mock import patch
from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator

from apps.sessions.consumers import AttendanceSessionConsumer


def _make_active_session(institution, course, lecturer):
    from django.utils import timezone
    from apps.sessions.models import AttendanceSession
    now = timezone.now()
    return AttendanceSession.objects.create(
        institution=institution, course=course, lecturer=lecturer,
        session_date=now.date(), start_time=now, status='active')


@pytest.mark.django_db(transaction=True)
class TestFrameSubmissionDispatch:
    async def _connected(self, session, user):
        communicator = WebsocketCommunicator(
            AttendanceSessionConsumer.as_asgi(),
            f'/ws/session/{session.id}/')
        communicator.scope['url_route'] = {
            'kwargs': {'session_id': str(session.id)}}
        communicator.scope['user'] = user
        connected, _ = await communicator.connect()
        assert connected
        return communicator

    def test_submit_frame_dispatches_in_worker_thread(
            self, institution, course_fixture, lecturer_fixture):
        session = _make_active_session(
            institution, course_fixture, lecturer_fixture)
        calls = []

        def fake_delay(session_id, frame_b64, timestamp=''):
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                # No running loop: we are in a worker thread. Correct.
                calls.append((session_id, frame_b64, timestamp))
                return None
            raise AssertionError('recognition dispatched inside the event loop!')

        async def scenario():
            communicator = await self._connected(session, lecturer_fixture)
            with patch('apps.recognition.tasks.process_recognition_frame.delay',
                       side_effect=fake_delay):
                await communicator.send_json_to({
                    'type': 'submit_frame',
                    'frame': 'aGk=',
                    'timestamp': '2026-12-26T22:11:27Z',
                })
                for _ in range(100):
                    if calls:
                        break
                    await asyncio.sleep(0.05)
            await communicator.disconnect()

        async_to_sync(scenario)()
        assert len(calls) == 1
        assert calls[0][0] == str(session.id)
        assert calls[0][1] == 'aGk='

    def test_empty_frame_dropped_without_dispatch(
            self, institution, course_fixture, lecturer_fixture):
        session = _make_active_session(
            institution, course_fixture, lecturer_fixture)

        async def scenario():
            communicator = await self._connected(session, lecturer_fixture)
            with patch('apps.recognition.tasks.process_recognition_frame.delay') as delay_mock:
                await communicator.send_json_to({'type': 'submit_frame'})
                await communicator.send_json_to({'type': 'submit_frame', 'frame': ''})
                await asyncio.sleep(0.5)
            await communicator.disconnect()
            return delay_mock.call_count

        assert async_to_sync(scenario)() == 0
