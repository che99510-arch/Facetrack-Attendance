"""
Edge-agent tests — Phase C6 gate.

Covers:
- POST /cameras/submit-frame/: valid key → 202 + task queued;
  invalid key → 403; unknown camera → 403 (authenticate returns None);
  no active session → 200 no_active_session; malformed payload → 400
- Session routing prefers explicit camera assignment, falls back to classroom
- Heartbeat endpoint marks camera ONLINE and stamps last_heartbeat_at
- mark_stale_cameras_offline flips stale heartbeats to OFFLINE
- Recognition task routing: high/low/unknown results call the right services
  with policy thresholds passed to the engine
- Browser-demo gate rejects frames when institution disables the setting
- Pure agent helpers: encode/decode round trip, payload shape, source mapping
"""
import base64
from datetime import timedelta
from unittest.mock import patch, MagicMock

import pytest
import numpy as np
import cv2
from django.utils import timezone
from rest_framework.test import APIClient

from apps.users.models import User
from apps.institutions.models import Institution, Faculty, Department
from apps.students.models import Student
from apps.courses.models import Course, CourseRegistration
from apps.sessions.models import AttendanceSession, Classroom
from apps.cameras.models import CameraSource
from apps.attendance.models import AttendancePolicy

from edge_agent.capture import (
    encode_frame, build_submit_payload, build_heartbeat_payload,
    source_to_capture_arg, AgentConfig, AGENT_VERSION,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def edge_institution(db):
    return Institution.objects.create(name='Edge Uni', code='EDGE')


@pytest.fixture
def edge_dept(edge_institution):
    fac = Faculty.objects.create(institution=edge_institution, name='Eng')
    return Department.objects.create(
        institution=edge_institution, faculty=fac, name='CS')


@pytest.fixture
def edge_admin(edge_institution):
    return User.objects.create_user(
        email='a@edge.edu', username='edgea', password='p',
        role='school_admin', institution=edge_institution)


@pytest.fixture
def edge_lecturer(edge_institution):
    return User.objects.create_user(
        email='l@edge.edu', username='edgel', password='p',
        role='lecturer', institution=edge_institution)


@pytest.fixture
def edge_course(edge_institution, edge_dept):
    return Course.objects.create(
        institution=edge_institution, department=edge_dept,
        course_code='CS310', course_title='Edge Systems', credits=3)


@pytest.fixture
def edge_classroom(edge_institution):
    return Classroom.objects.create(
        institution=edge_institution, code='EDGE-LT1')


@pytest.fixture
def edge_camera(edge_institution, edge_classroom):
    camera = CameraSource.objects.create(
        institution=edge_institution, name='Edge Cam',
        source_type='edge_device', classroom=edge_classroom,
        connection_string='0', is_active=True)
    camera._token = camera.issue_api_key()   # capture plaintext once
    return camera


@pytest.fixture
def edge_student(edge_institution, edge_dept):
    return Student.objects.create(
        institution=edge_institution, department=edge_dept,
        student_id='EDGE001', first_name='Ed', last_name='Student',
        email='ed@edge.edu')


@pytest.fixture
def edge_policy(edge_institution):
    return AttendancePolicy.objects.create(
        institution=edge_institution,
        high_confidence_threshold=0.50,
        low_confidence_threshold=0.35,
    )


@pytest.fixture
def edge_session(edge_institution, edge_course, edge_lecturer,
                 edge_classroom, edge_camera):
    return AttendanceSession.objects.create(
        institution=edge_institution, course=edge_course,
        lecturer=edge_lecturer, classroom=edge_classroom,
        camera_source=edge_camera,
        session_date=timezone.localdate(),
        start_time=timezone.now(), status='active',
        trigger_type='manual', total_registered=1)


@pytest.fixture
def api():
    return APIClient()


def _b64_jpeg():
    frame = np.zeros((48, 48, 3), dtype=np.uint8)
    ok, buf = cv2.imencode('.jpg', frame)
    return base64.b64encode(buf.tobytes()).decode('ascii')


# ---------------------------------------------------------------------------
# Frame submission endpoint
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCameraSubmitFrame:

    def test_valid_key_queues_recognition_task(self, api, edge_camera,
                                                 edge_session):
        with patch('apps.recognition.tasks.process_camera_frame.delay') as d:
            d.return_value = MagicMock(id='task-1')
            r = api.post(
                '/api/v1/cameras/submit-frame/',
                {'camera_id': str(edge_camera.id), 'frame': _b64_jpeg()},
                format='json',
                HTTP_X_CAMERA_KEY=edge_camera._token)
        assert r.status_code == 202
        assert r.data['status'] == 'queued'
        assert r.data['session_id'] == str(edge_session.id)
        d.assert_called_once()

    def test_invalid_key_rejected(self, api, edge_camera, edge_session):
        with patch('apps.recognition.tasks.process_camera_frame.delay') as d:
            r = api.post(
                '/api/v1/cameras/submit-frame/',
                {'camera_id': str(edge_camera.id), 'frame': _b64_jpeg()},
                format='json',
                HTTP_X_CAMERA_KEY='ftcam_wrong_key')
        assert r.status_code == 403
        d.assert_not_called()

    def test_missing_payload_fields_rejected(self, api, edge_camera):
        r = api.post('/api/v1/cameras/submit-frame/', {},
                     format='json',
                     HTTP_X_CAMERA_KEY=edge_camera._token)
        assert r.status_code == 400

    def test_inactive_or_unknown_camera_rejected(self, api):
        r = api.post(
            '/api/v1/cameras/submit-frame/',
            {'camera_id': '00000000-0000-0000-0000-000000000000',
             'frame': _b64_jpeg()},
            format='json',
            HTTP_X_CAMERA_KEY='anything')
        assert r.status_code == 403

    def test_authenticated_camera_without_active_session(self, api, edge_camera):
        r = api.post(
            '/api/v1/cameras/submit-frame/',
            {'camera_id': str(edge_camera.id), 'frame': _b64_jpeg()},
            format='json',
            HTTP_X_CAMERA_KEY=edge_camera._token)
        assert r.status_code == 200
        assert r.data['status'] == 'no_active_session'

    def test_routing_falls_back_to_classroom_session(
            self, api, edge_camera, edge_classroom, edge_institution,
            edge_course, edge_lecturer):
        # Session in the same classroom but NOT explicitly bound to the camera
        session = AttendanceSession.objects.create(
            institution=edge_institution, course=edge_course,
            lecturer=edge_lecturer, classroom=edge_classroom,
            session_date=timezone.localdate(),
            start_time=timezone.now(), status='active',
            trigger_type='manual', total_registered=1)
        with patch('apps.recognition.tasks.process_camera_frame.delay') as d:
            d.return_value = MagicMock(id='task-2')
            r = api.post(
                '/api/v1/cameras/submit-frame/',
                {'camera_id': str(edge_camera.id), 'frame': _b64_jpeg()},
                format='json',
                HTTP_X_CAMERA_KEY=edge_camera._token)
        assert r.status_code == 202
        assert r.data['session_id'] == str(session.id)


# ---------------------------------------------------------------------------
# Heartbeat endpoint + staleness task
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCameraHeartbeat:

    def test_heartbeat_marks_camera_online(self, api, edge_camera):
        edge_camera.health_status = 'offline'
        edge_camera.save()
        r = api.post(
            f'/api/v1/cameras/{edge_camera.id}/heartbeat/', {},
            format='json', HTTP_X_CAMERA_KEY=edge_camera._token)
        assert r.status_code == 200
        edge_camera.refresh_from_db()
        assert edge_camera.health_status == 'online'
        assert edge_camera.last_heartbeat_at is not None

    def test_heartbeat_invalid_key_rejected(self, api, edge_camera):
        r = api.post(
            f'/api/v1/cameras/{edge_camera.id}/heartbeat/', {},
            format='json', HTTP_X_CAMERA_KEY='ftcam_no')
        assert r.status_code == 403

    def test_stale_cameras_marked_offline(self, edge_camera):
        from apps.cameras.tasks import mark_stale_cameras_offline
        edge_camera.health_status = 'online'
        edge_camera.last_heartbeat_at = timezone.now() - timedelta(minutes=10)
        edge_camera.save()
        result = mark_stale_cameras_offline()
        edge_camera.refresh_from_db()
        assert edge_camera.health_status == 'offline'
        assert result['marked_offline'] >= 1

    def test_fresh_heartbeat_stays_online(self, edge_camera):
        from apps.cameras.tasks import mark_stale_cameras_offline
        edge_camera.health_status = 'online'
        edge_camera.last_heartbeat_at = timezone.now()
        edge_camera.save()
        mark_stale_cameras_offline()
        edge_camera.refresh_from_db()
        assert edge_camera.health_status == 'online'


# ---------------------------------------------------------------------------
# Recognition task routing (engine mocked — no model download)
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestFrameProcessingRouting:

    def _fake_result(self, status, student_id=None, conf=0.9):
        from apps.recognition.engine import RecognitionResult
        return RecognitionResult(
            student_id=student_id, confidence=conf, status=status,
            face_bbox=[1, 2, 3, 4])

    def test_routes_high_low_unknown(self, edge_session, edge_camera,
                                      edge_institution, edge_dept,
                                      edge_student):
        from apps.recognition.tasks import process_camera_frame

        with patch('apps.recognition.engine.RecognitionEngine'
                   '.recognize_faces_in_frame') as run, \
             patch('apps.recognition.services.RecognitionLogService.log'), \
             patch('apps.attendance.services.AttendanceService'
                   '.record_observation') as rec_obs, \
             patch('apps.notifications.services.NotificationService'
                   '.alert_unknown_face') as alert:
            run.return_value = [
                self._fake_result('high_confidence', student_id=str(edge_student.id)),
                self._fake_result('low_confidence', student_id=str(edge_student.id),
                                   conf=0.4),
                self._fake_result('unknown', conf=0.1),
            ]
            result = process_camera_frame(
                str(edge_session.id), _b64_jpeg(), str(edge_camera.id))

        assert result['status'] == 'processed'
        assert result['recognized'] == 2
        assert result['unknown'] == 1
        assert rec_obs.call_count == 2
        sources = [c.kwargs.get('source') for c in rec_obs.call_args_list]
        assert 'auto_high' in sources and 'auto_low' in sources
        alert.assert_called_once()
        # Engine received the policy thresholds
        assert 'high_threshold' in run.call_args.kwargs
        assert 'low_threshold' in run.call_args.kwargs
        assert run.call_args.kwargs['high_threshold'] == pytest.approx(0.50)

    def test_browser_demo_disabled_rejects_frame(
            self, edge_session, edge_institution):
        from apps.recognition.tasks import process_recognition_frame
        from apps.institutions.models import InstitutionSettings

        InstitutionSettings.objects.update_or_create(
            institution=edge_institution,
            defaults={'browser_demo_camera_enabled': False})

        result = process_recognition_frame(
            str(edge_session.id), _b64_jpeg(), '')
        assert result['status'] == 'rejected'
        assert result['reason'] == 'browser_demo_disabled'

    def test_inactive_session_frame_dropped(self, edge_session, edge_camera):
        from apps.recognition.tasks import process_camera_frame
        edge_session.status = 'closed'
        edge_session.save()
        result = process_camera_frame(
            str(edge_session.id), _b64_jpeg(), str(edge_camera.id))
        assert result['status'] == 'dropped'


# ---------------------------------------------------------------------------
# Pure edge-agent helpers (no Django, no network)
# ---------------------------------------------------------------------------

class TestEdgeAgentHelpers:

    def test_encode_frame_round_trip(self):
        frame = (np.random.rand(24, 32, 3) * 255).astype('uint8')
        b64 = encode_frame(frame)
        buf = np.frombuffer(base64.b64decode(b64), dtype='uint8')
        decoded = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        assert decoded is not None
        assert decoded.shape == frame.shape

    def test_submit_payload_shape(self):
        payload = build_submit_payload('cam-1', 'AAAA')
        assert payload['camera_id'] == 'cam-1'
        assert payload['frame'] == 'AAAA'
        assert 'timestamp' in payload

    def test_heartbeat_payload_shape(self):
        payload = build_heartbeat_payload('cam-1')
        assert payload['camera_id'] == 'cam-1'
        assert payload['frames_per_minute'] == 0
        assert payload['agent_version'] == AGENT_VERSION
        payload = build_heartbeat_payload('cam-1', frames_per_minute=28,
                                          agent_version='1.1.0-test')
        assert payload['frames_per_minute'] == 28
        assert payload['agent_version'] == '1.1.0-test'

    def test_source_mapping(self):
        assert source_to_capture_arg('0') == 0
        assert source_to_capture_arg(
            'rtsp://u:p@1.2.3.4/stream') == 'rtsp://u:p@1.2.3.4/stream'

    def test_agent_config_defaults(self):
        cfg = AgentConfig(backend_url='http://x/', camera_id='c',
                          api_key='k')
        assert cfg.backend_url == 'http://x'
        assert cfg.interval == 2.0
        assert cfg.heartbeat_interval == 30.0
