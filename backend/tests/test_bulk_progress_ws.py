"""
Bulk-enrollment progress WebSocket tests — Phase C5.3.

Verifies:
  * The progress payload carries the right counters and pending count.
  * The bulk_progress event reaches the institution's channel group
    (InMemoryChannelLayer in dev).
  * The consumer resolves the user's institution group from membership and
    rejects unauthenticated / non-staff connections.
"""
import pytest
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

from apps.embeddings.bulk import (
    _bulk_progress_group, _bulk_progress_payload, _bulk_progress_event,
)
from apps.embeddings.consumers import BulkEnrollProgressConsumer
from apps.embeddings.models import BulkEnrollmentJob


class TestProgressPayload:

    def test_payload_counters(self, institution, admin_user, db):
        job = BulkEnrollmentJob.objects.create(
            institution=institution, created_by=admin_user,
            csv_filename='students.csv', students_total=10,
            embeddings_trained=4, failures_count=1, status='running')

        payload = _bulk_progress_payload(job)

        assert payload['type'] == 'bulk_progress'
        assert payload['job_id'] == str(job.id)
        assert payload['status'] == 'running'
        assert payload['students_total'] == 10
        assert payload['embeddings_trained'] == 4
        assert payload['failures_count'] == 1
        assert payload['pending'] == 5
        assert payload['final'] is False

    def test_payload_final_flag(self, institution, admin_user, db):
        job = BulkEnrollmentJob.objects.create(
            institution=institution, created_by=admin_user,
            students_total=1, status='completed')
        assert _bulk_progress_payload(job, final=True)['final'] is True

    def test_event_envelope(self, institution, admin_user, db):
        job = BulkEnrollmentJob.objects.create(
            institution=institution, created_by=admin_user,
            students_total=3, status='pending')
        event = _bulk_progress_event(job)
        assert event['type'] == 'bulk_progress'
        assert event['data']['job_id'] == str(job.id)


class TestProgressChannelDelivery:

    def test_event_reaches_institution_group(self, institution, db):
        group = _bulk_progress_group(institution.id)

        async def _run():
            layer = get_channel_layer()
            channel = await layer.new_channel()
            await layer.group_add(group, channel)
            try:
                await layer.group_send(group, {
                    'type': 'bulk_progress',
                    'data': {'job_id': 'j1', 'pending': 2},
                })
                return await layer.receive(channel)
            finally:
                await layer.group_discard(group, channel)

        msg = async_to_sync(_run)()
        assert msg['type'] == 'bulk_progress'
        assert msg['data']['job_id'] == 'j1'
        assert msg['data']['pending'] == 2


class TestProgressConsumer:

    @pytest.mark.django_db(transaction=True)
    def test_unauthenticated_is_closed(self):
        async def _run():
            communicator = WebsocketCommunicator(
                BulkEnrollProgressConsumer.as_asgi(),
                '/ws/bulk-enroll/')
            connected, _ = await communicator.connect()
            return connected

        assert async_to_sync(_run)() is False

    @pytest.mark.django_db(transaction=True)
    def test_non_staff_role_is_closed(self, student_user):
        async def _run():
            communicator = WebsocketCommunicator(
                BulkEnrollProgressConsumer.as_asgi(),
                '/ws/bulk-enroll/')
            communicator.scope['user'] = student_user
            connected, _ = await communicator.connect()
            return connected

        assert async_to_sync(_run)() is False

    @pytest.mark.django_db(transaction=True)
    def test_staff_with_membership_is_accepted(self, institution, db):
        # The consumer only subscribes institution-bound staff; super_admin
        # has no single institution, so use a school_admin with membership.
        from apps.users.models import User
        from apps.institutions.models import InstitutionMembership

        staff = User.objects.create_user(
            email='ws-staff@test.com', username='ws_staff', password='p',
            role='school_admin', institution=institution)
        InstitutionMembership.objects.create(
            user=staff, institution=institution, role='school_admin',
            is_default=True)

        async def _run():
            communicator = WebsocketCommunicator(
                BulkEnrollProgressConsumer.as_asgi(),
                '/ws/bulk-enroll/')
            communicator.scope['user'] = staff
            connected, _ = await communicator.connect()
            if connected:
                await communicator.disconnect()
            return connected

        assert async_to_sync(_run)() is True
