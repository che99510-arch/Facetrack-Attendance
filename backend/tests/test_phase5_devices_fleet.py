"""
Phase 5 — Devices, Camera Fleet, 5-State Health, Dual-Key Grace Rotation,
Multi-Camera Classroom Mapping, Classroom CRUD & Scoped Diagnostics Tests.
"""
import base64
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.attendance.models import AttendanceRecord
from apps.cameras.models import CameraSource
from apps.cameras.tasks import sweep_camera_health_states
from apps.courses.models import Course
from apps.institutions.models import Institution, InstitutionSettings
from apps.recognition.models import RecognitionLog
from apps.sessions.models import AttendanceSession, Classroom
from apps.students.models import Student
from apps.users.models import User


def _client_for(user, fresh_auth_time=False):
    """Return an authenticated APIClient for user.

    If fresh_auth_time=True, embeds a fresh `auth_time` claim in the JWT so
    StepUpAuth (`require_recent_auth`) recognizes recent authentication.
    """
    client = APIClient()
    refresh = RefreshToken.for_user(user)
    if fresh_auth_time:
        now_ts = int(timezone.now().timestamp())
        refresh['auth_time'] = now_ts
        refresh.access_token['auth_time'] = now_ts
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
    return client


def _make_user(username, email, first_name, last_name, role, institution):
    return User.objects.create_user(
        username=username, email=email, password='StrongPass123!',
        first_name=first_name, last_name=last_name,
        role=role, institution=institution, is_active=True, is_verified=True,
    )


class Phase5DevicesFleetTests(TestCase):
    def setUp(self):
        self.inst_a = Institution.objects.create(
            name='Phase5 Alpha University', code='P5ALPHA', contact_email='info@alpha.p5.test', status='active'
        )
        self.inst_b = Institution.objects.create(
            name='Phase5 Beta College', code='P5BETA', contact_email='info@beta.p5.test', status='active'
        )
        self.settings_a, _ = InstitutionSettings.objects.get_or_create(institution=self.inst_a)
        self.settings_a.camera_connecting_ttl_seconds = 60
        self.settings_a.camera_degraded_ttl_seconds = 45
        self.settings_a.camera_heartbeat_ttl_seconds = 95
        self.settings_a.save()

        self.admin_a = _make_user('admin_a', 'admin@alpha.p5.test', 'Admin', 'Alpha', 'school_admin', self.inst_a)
        self.tech_a = _make_user('tech_a', 'tech@alpha.p5.test', 'Tech', 'Alpha', 'technical_operator', self.inst_a)
        self.lecturer_a = _make_user('lec_a', 'lec@alpha.p5.test', 'Lecturer', 'Alpha', 'lecturer', self.inst_a)
        self.student_user_a = _make_user('stu_a', 'stu@alpha.p5.test', 'Student', 'Alpha', 'student', self.inst_a)
        self.student_a = Student.objects.create(
            institution=self.inst_a, user=self.student_user_a,
            student_id='P5-STU-001', first_name='Student', last_name='Alpha',
        )
        self.admin_b = _make_user('admin_b', 'admin@beta.p5.test', 'Admin', 'Beta', 'school_admin', self.inst_b)
        self.tech_b = _make_user('tech_b', 'tech@beta.p5.test', 'Tech', 'Beta', 'technical_operator', self.inst_b)
        self.lecturer_b = _make_user('lec_b', 'lec@beta.p5.test', 'Lecturer', 'Beta', 'lecturer', self.inst_b)

        self.course_a = Course.objects.create(
            institution=self.inst_a, course_code='CSC301', course_title='Systems Programming'
        )
        self.course_b = Course.objects.create(
            institution=self.inst_b, course_code='CSC301', course_title='Beta Systems'
        )
        self.room_a = Classroom.objects.create(
            institution=self.inst_a, code='ENG-101', name='Engineering Hall 101',
            building='Science Block', floor='1', capacity=80,
        )
        self.room_b = Classroom.objects.create(
            institution=self.inst_b, code='ENG-101', name='Beta Hall 101', capacity=40,
        )

    def test_01_five_state_health_derivation_and_ttls(self):
        """Derives CONNECTING, ONLINE, PROCESSING, DEGRADED, and OFFLINE states from heartbeat TTLs."""
        now = timezone.now()

        cam_connecting = CameraSource.objects.create(
            institution=self.inst_a, name='Cam Connecting', source_type='ip_camera', is_active=True,
        )
        cam_online = CameraSource.objects.create(
            institution=self.inst_a, name='Cam Online', source_type='ip_camera', is_active=True,
            last_heartbeat_at=now - timedelta(seconds=10), last_frame_at=now - timedelta(seconds=40),
            frames_submitted_count=12, reported_status='online',
        )
        cam_processing = CameraSource.objects.create(
            institution=self.inst_a, name='Cam Processing', source_type='edge_device', is_active=True,
            last_heartbeat_at=now - timedelta(seconds=5), last_frame_at=now - timedelta(seconds=3),
            reported_status='processing',
        )
        cam_degraded = CameraSource.objects.create(
            institution=self.inst_a, name='Cam Degraded', source_type='ip_camera', is_active=True,
            last_heartbeat_at=now - timedelta(seconds=60),  # > 45s degraded TTL, < 95s offline TTL
        )
        cam_error = CameraSource.objects.create(
            institution=self.inst_a, name='Cam Error', source_type='ip_camera', is_active=True,
            last_heartbeat_at=now - timedelta(seconds=5),
            last_error_message='RTSP stream timeout', consecutive_errors=3,
        )
        cam_stale_offline = CameraSource.objects.create(
            institution=self.inst_a, name='Cam Stale Offline', source_type='ip_camera', is_active=True,
            last_heartbeat_at=now - timedelta(seconds=130),  # > 95s offline TTL
        )
        cam_disabled = CameraSource.objects.create(
            institution=self.inst_a, name='Cam Disabled', source_type='webcam', is_active=False,
            last_heartbeat_at=now - timedelta(seconds=2),
        )

        self.assertEqual(cam_connecting.derive_health_state(now=now)['state'], CameraSource.HealthStatus.CONNECTING)
        self.assertEqual(cam_online.derive_health_state(now=now)['state'], CameraSource.HealthStatus.ONLINE)
        self.assertEqual(cam_processing.derive_health_state(now=now)['state'], CameraSource.HealthStatus.PROCESSING)
        self.assertEqual(cam_degraded.derive_health_state(now=now)['state'], CameraSource.HealthStatus.DEGRADED)
        self.assertEqual(cam_error.derive_health_state(now=now)['state'], CameraSource.HealthStatus.DEGRADED)
        self.assertEqual(cam_stale_offline.derive_health_state(now=now)['state'], CameraSource.HealthStatus.OFFLINE)
        self.assertEqual(cam_disabled.derive_health_state(now=now)['state'], CameraSource.HealthStatus.OFFLINE)

        # Sweep task synchronizes cached health_status with TTL-derived state
        sweep_res = sweep_camera_health_states(self.inst_a)
        self.assertEqual(sweep_res['total'], 7)
        cam_stale_offline.refresh_from_db()
        self.assertEqual(cam_stale_offline.health_status, CameraSource.HealthStatus.OFFLINE)

        # Health summary endpoint returns all 5 state counts + TTL config
        tech_client = _client_for(self.tech_a)
        r = tech_client.get('/api/v1/cameras/health/')
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        data = r.json()['data']
        self.assertEqual(data['total'], 7)
        self.assertEqual(data['online'], 1)
        self.assertEqual(data['connecting'], 1)
        self.assertEqual(data['processing'], 1)
        self.assertEqual(data['degraded'], 2)
        self.assertEqual(data['offline'], 2)
        self.assertEqual(data['ttl_config']['degraded_ttl_seconds'], 45)
        self.assertEqual(data['ttl_config']['offline_ttl_seconds'], 95)

    def test_02_activate_deactivate_controls_and_edge_enforcement(self):
        """Activate/deactivate transitions camera health and gates edge auth with strict tenancy."""
        tech_a = _client_for(self.tech_a)
        tech_b = _client_for(self.tech_b)

        create_res = tech_a.post('/api/v1/cameras/', {
            'name': 'Hall East Cam', 'source_type': 'ip_camera', 'connection_string': 'rtsp://10.0.0.10/live',
        }, format='json')
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        cam_id = create_res.json()['data']['id']

        key_res = tech_a.post(f'/api/v1/cameras/{cam_id}/api-key/', {}, format='json')
        self.assertEqual(key_res.status_code, status.HTTP_200_OK)
        api_key = key_res.json()['data']['api_key']

        # Edge heartbeat succeeds while active
        edge = APIClient()
        hb1 = edge.post(
            f'/api/v1/cameras/{cam_id}/heartbeat/',
            {'reported_status': 'online'},
            format='json',
            HTTP_X_CAMERA_KEY=api_key,
        )
        self.assertEqual(hb1.status_code, status.HTTP_200_OK)
        self.assertEqual(hb1.json()['data']['status'], 'online')

        # School B cannot toggle School A's camera
        cross_toggle = tech_b.post(f'/api/v1/cameras/{cam_id}/toggle-active/', {'is_active': False}, format='json')
        self.assertEqual(cross_toggle.status_code, status.HTTP_404_NOT_FOUND)

        # Deactivate camera -> transitions to offline and rejects edge heartbeat
        deact = tech_a.post(f'/api/v1/cameras/{cam_id}/toggle-active/', {'is_active': False}, format='json')
        self.assertEqual(deact.status_code, status.HTTP_200_OK)
        payload = deact.json()['data']
        self.assertFalse(payload['is_active'])
        self.assertEqual(payload['derived_health_state'], 'offline')

        hb_blocked = edge.post(
            f'/api/v1/cameras/{cam_id}/heartbeat/',
            {'reported_status': 'online'},
            format='json',
            HTTP_X_CAMERA_KEY=api_key,
        )
        self.assertEqual(hb_blocked.status_code, status.HTTP_403_FORBIDDEN)

        # Re-activate camera -> transitions to connecting and restores edge heartbeat
        react = tech_a.post(f'/api/v1/cameras/{cam_id}/toggle-active/', {'is_active': True}, format='json')
        self.assertEqual(react.status_code, status.HTTP_200_OK)
        rpayload = react.json()['data']
        self.assertTrue(rpayload['is_active'])
        self.assertEqual(rpayload['derived_health_state'], 'connecting')

        hb_restored = edge.post(
            f'/api/v1/cameras/{cam_id}/heartbeat/',
            {},
            format='json',
            HTTP_X_CAMERA_KEY=api_key,
        )
        self.assertEqual(hb_restored.status_code, status.HTTP_200_OK)
        self.assertEqual(hb_restored.json()['data']['status'], 'online')

    def test_03_dual_key_grace_rotation_preserves_active_live_session(self):
        """Dual-key grace rotation accepts old & new keys concurrently without dropping active live sessions."""
        tech_a = _client_for(self.tech_a, fresh_auth_time=True)

        cam = CameraSource.objects.create(
            institution=self.inst_a, name='Live Hall Cam', source_type='ip_camera',
            classroom=self.room_a, is_active=True, last_heartbeat_at=timezone.now(),
        )
        # Issue first key (no step-up needed)
        k1_res = tech_a.post(f'/api/v1/cameras/{cam.id}/api-key/', {}, format='json')
        self.assertEqual(k1_res.status_code, status.HTTP_200_OK)
        k1_data = k1_res.json()['data']
        self.assertFalse(k1_data['rotated'])
        old_key = k1_data['api_key']

        # Create an active live session using this camera
        now = timezone.now()
        sess = AttendanceSession.objects.create(
            institution=self.inst_a, classroom=self.room_a, course=self.course_a,
            lecturer=self.lecturer_a, camera_source=cam, session_date=now.date(),
            start_time=now, status=AttendanceSession.Status.ACTIVE,
        )

        # Rotate key with 300s grace window (recent auth_time passes step-up)
        k2_res = tech_a.post(f'/api/v1/cameras/{cam.id}/api-key/', {'grace_period_seconds': 300}, format='json')
        self.assertEqual(k2_res.status_code, status.HTTP_200_OK)
        k2_data = k2_res.json()['data']
        self.assertTrue(k2_data['rotated'])
        self.assertTrue(k2_data['grace_key_active'])
        self.assertEqual(k2_data['key_generation'], 2)
        new_key = k2_data['api_key']
        self.assertNotEqual(old_key, new_key)

        # Active live session is untouched
        sess.refresh_from_db()
        self.assertEqual(sess.status, AttendanceSession.Status.ACTIVE)
        self.assertEqual(sess.camera_source_id, cam.id)

        # BOTH old_key and new_key authenticate on heartbeat & submit-frame during grace window
        edge = APIClient()
        hb_old = edge.post(f'/api/v1/cameras/{cam.id}/heartbeat/', {'status': 'processing'}, format='json', HTTP_X_CAMERA_KEY=old_key)
        hb_new = edge.post(f'/api/v1/cameras/{cam.id}/heartbeat/', {'status': 'online'}, format='json', HTTP_X_CAMERA_KEY=new_key)
        self.assertEqual(hb_old.status_code, status.HTTP_200_OK)
        self.assertEqual(hb_old.json()['data']['key_mode'], 'grace')
        self.assertTrue(hb_old.json()['data']['rotation_in_progress'])
        self.assertEqual(hb_new.status_code, status.HTTP_200_OK)
        self.assertEqual(hb_new.json()['data']['key_mode'], 'primary')

        fake_b64 = base64.b64encode(b'fake-jpeg-frame').decode('ascii')
        with patch('apps.recognition.tasks.process_camera_frame.delay', return_value=MagicMock(id='task-1')):
            frame_old = edge.post('/api/v1/cameras/submit-frame/', {'camera_id': str(cam.id), 'frame': fake_b64}, format='json', HTTP_X_CAMERA_KEY=old_key)
            frame_new = edge.post('/api/v1/cameras/submit-frame/', {'camera_id': str(cam.id), 'frame': fake_b64}, format='json', HTTP_X_CAMERA_KEY=new_key)
        self.assertEqual(frame_old.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(frame_old.json()['data']['key_mode'], 'grace')
        self.assertEqual(frame_new.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(frame_new.json()['data']['key_mode'], 'primary')
        self.assertEqual(frame_new.json()['data']['session_id'], str(sess.id))

        # Secrets NEVER appear in list/detail/diagnostics payloads
        for path in ['/api/v1/cameras/', f'/api/v1/cameras/{cam.id}/', f'/api/v1/cameras/{cam.id}/diagnostics/', '/api/v1/cameras/diagnostics/']:
            resp = tech_a.get(path)
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            raw = resp.content.decode('utf-8')
            self.assertNotIn(old_key, raw)
            self.assertNotIn(new_key, raw)
            self.assertNotIn('ftcam_', raw)
            self.assertNotIn('api_key_hash', raw)

        # Explicit revoke-grace-key immediately invalidates old_key while preserving new_key
        rev = tech_a.post(f'/api/v1/cameras/{cam.id}/revoke-grace-key/', {}, format='json')
        self.assertEqual(rev.status_code, status.HTTP_200_OK)
        self.assertFalse(rev.json()['data']['grace_key_active'])

        hb_old_revoked = edge.post(f'/api/v1/cameras/{cam.id}/heartbeat/', {}, format='json', HTTP_X_CAMERA_KEY=old_key)
        hb_new_still_ok = edge.post(f'/api/v1/cameras/{cam.id}/heartbeat/', {}, format='json', HTTP_X_CAMERA_KEY=new_key)
        self.assertEqual(hb_old_revoked.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(hb_new_still_ok.status_code, status.HTTP_200_OK)

        # Rotating again with grace window, then letting grace window expire invalidates old key automatically
        k3_res = tech_a.post(f'/api/v1/cameras/{cam.id}/api-key/', {'grace_period_seconds': 300}, format='json')
        self.assertEqual(k3_res.status_code, status.HTTP_200_OK)
        k3_key = k3_res.json()['data']['api_key']
        cam.refresh_from_db()
        cam.previous_api_key_expires_at = timezone.now() - timedelta(seconds=5)
        cam.save(update_fields=['previous_api_key_expires_at'])

        hb_expired = edge.post(f'/api/v1/cameras/{cam.id}/heartbeat/', {}, format='json', HTTP_X_CAMERA_KEY=new_key)
        hb_k3_ok = edge.post(f'/api/v1/cameras/{cam.id}/heartbeat/', {}, format='json', HTTP_X_CAMERA_KEY=k3_key)
        self.assertEqual(hb_expired.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(hb_k3_ok.status_code, status.HTTP_200_OK)

        # School B cannot revoke grace key on School A's camera
        tech_b = _client_for(self.tech_b, fresh_auth_time=True)
        self.assertEqual(tech_b.post(f'/api/v1/cameras/{cam.id}/revoke-grace-key/', {}, format='json').status_code, status.HTTP_404_NOT_FOUND)

    def test_04_classroom_crud_and_multi_camera_mapping_with_dedup_notes(self):
        """Full classroom CRUD (create/read/update/delete + 409 active-session guard) & multi-camera mapping."""
        tech_a = _client_for(self.tech_a)
        admin_a = _client_for(self.admin_a)

        # Create classroom (technical_operator can manage classrooms inside /devices workspace)
        c_res = tech_a.post('/api/v1/sessions/classrooms/', {
            'code': 'SCI-204', 'name': 'Physics Lab 204', 'building': 'North Wing', 'floor': '2', 'capacity': 60, 'notes': 'Dual cam mounted',
        }, format='json')
        self.assertEqual(c_res.status_code, status.HTTP_201_CREATED)
        room_id = c_res.json()['data']['id']

        # Duplicate code in same institution rejected (400)
        dup = tech_a.post('/api/v1/sessions/classrooms/', {'code': 'SCI-204', 'name': 'Dup'}, format='json')
        self.assertEqual(dup.status_code, status.HTTP_400_BAD_REQUEST)

        # Edit classroom (PATCH)
        patch_res = tech_a.patch(f'/api/v1/sessions/classrooms/{room_id}/', {'floor': '3', 'capacity': 75}, format='json')
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.json()['data']['floor'], '3')
        self.assertEqual(patch_res.json()['data']['capacity'], 75)

        # Create 2 cameras and map both to SCI-204 with dedup priorities and dedup notes
        cam1 = CameraSource.objects.create(institution=self.inst_a, name='SCI-204 Front', source_type='ip_camera', is_active=True)
        cam2 = CameraSource.objects.create(institution=self.inst_a, name='SCI-204 Rear', source_type='ip_camera', is_active=True)

        map_res = tech_a.post('/api/v1/cameras/classroom-mapping/', {
            'classroom_id': room_id,
            'assignments': [
                {'camera_id': str(cam1.id), 'dedup_priority': 1, 'dedup_notes': 'Primary stage view; merges duplicate sightings with rear cam'},
                {'camera_id': str(cam2.id), 'dedup_priority': 2, 'dedup_notes': 'Rear view covering back rows; overlaps with front cam'},
            ],
        }, format='json')
        self.assertEqual(map_res.status_code, status.HTTP_200_OK)
        mapping = map_res.json()['data']['mapping']
        self.assertGreaterEqual(mapping['multi_camera_classrooms'], 1)
        mapped_entry = next(r for r in mapping['classrooms'] if r['classroom_id'] == room_id)
        self.assertTrue(mapped_entry['has_multi_camera'])
        self.assertEqual(mapped_entry['camera_count'], 2)
        self.assertEqual(mapped_entry['cameras'][0]['dedup_notes'], 'Primary stage view; merges duplicate sightings with rear cam')

        # Classroom detail exposes camera_count and cameras_summary
        detail_res = tech_a.get(f'/api/v1/sessions/classrooms/{room_id}/')
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.json()['data']['camera_count'], 2)
        self.assertEqual(len(detail_res.json()['data']['cameras_summary']), 2)

        # Active/paused session blocks classroom deletion with 409 Conflict
        now = timezone.now()
        sess = AttendanceSession.objects.create(
            institution=self.inst_a, classroom_id=room_id, course=self.course_a,
            lecturer=self.lecturer_a, camera_source=cam1, session_date=now.date(),
            start_time=now, status=AttendanceSession.Status.ACTIVE,
        )
        del_blocked = admin_a.delete(f'/api/v1/sessions/classrooms/{room_id}/')
        self.assertEqual(del_blocked.status_code, status.HTTP_409_CONFLICT)

        # Once session closes, deletion succeeds (200 with deleted=True)
        sess.status = AttendanceSession.Status.CLOSED
        sess.save(update_fields=['status'])
        del_ok = admin_a.delete(f'/api/v1/sessions/classrooms/{room_id}/')
        self.assertEqual(del_ok.status_code, status.HTTP_200_OK)
        self.assertTrue(del_ok.json()['data']['deleted'])

        # Cross-tenant classroom assignment rejected (400)
        cam_b = CameraSource.objects.create(institution=self.inst_b, name='Beta Cam', source_type='ip_camera', is_active=True)
        bad_map = tech_a.post('/api/v1/cameras/classroom-mapping/', {
            'classroom_id': str(self.room_a.id),
            'assignments': [{'camera_id': str(cam_b.id), 'dedup_priority': 1, 'dedup_notes': 'cross-tenant'}],
        }, format='json')
        self.assertEqual(bad_map.status_code, status.HTTP_400_BAD_REQUEST)

    def test_05_scoped_diagnostics_recognition_logs_and_strict_tech_operator_rbac(self):
        """Scoped diagnostics & recognition/logs/ enforce institution_id tenancy; technical_operator strictly blocked from grading/lecturer routes."""
        now = timezone.now()
        cam_a = CameraSource.objects.create(
            institution=self.inst_a, name='Diag Cam A', source_type='ip_camera',
            classroom=self.room_a, is_active=True, last_heartbeat_at=now,
        )
        cam_b = CameraSource.objects.create(
            institution=self.inst_b, name='Secret Beta Cam', source_type='ip_camera',
            classroom=self.room_b, is_active=True, last_heartbeat_at=now,
        )
        sess_a = AttendanceSession.objects.create(
            institution=self.inst_a, classroom=self.room_a, course=self.course_a,
            lecturer=self.lecturer_a, camera_source=cam_a, session_date=now.date(),
            start_time=now, status=AttendanceSession.Status.ACTIVE,
        )
        sess_b = AttendanceSession.objects.create(
            institution=self.inst_b, classroom=self.room_b, course=self.course_b,
            lecturer=self.lecturer_b, camera_source=cam_b, session_date=now.date(),
            start_time=now, status=AttendanceSession.Status.ACTIVE,
        )
        rec_a = AttendanceRecord.objects.create(
            session=sess_a, course=self.course_a, student=self.student_a,
            status=AttendanceRecord.Status.PRESENT,
            recognition_method=AttendanceRecord.RecognitionMethod.AUTO_HIGH_CONFIDENCE,
        )
        RecognitionLog.objects.create(
            session=sess_a, student=self.student_a, camera_source=cam_a,
            frame_timestamp=now, recognition_status='high_confidence', match_tier='tier1_roster',
            confidence_score=0.92, processing_time_ms=42,
        )
        RecognitionLog.objects.create(
            session=sess_b, camera_source=cam_b,
            frame_timestamp=now, recognition_status='unknown', match_tier='tier3_unknown',
            confidence_score=0.21, processing_time_ms=55,
        )

        tech_a = _client_for(self.tech_a)

        # Fleet diagnostics scoped strictly to inst_a
        fleet_diag = tech_a.get('/api/v1/cameras/diagnostics/')
        self.assertEqual(fleet_diag.status_code, status.HTTP_200_OK)
        fd = fleet_diag.json()['data']
        self.assertEqual(fd['institution_id'], str(self.inst_a.id))
        self.assertEqual(fd['fleet_health']['total'], 1)
        self.assertEqual(fd['recognition_logs_summary']['total'], 1)
        self.assertNotIn('Secret Beta Cam', fleet_diag.content.decode('utf-8'))

        # Per-camera diagnostics returns full dual-key + TTL + peer info, and 404 on inst_b camera
        cam_diag = tech_a.get(f'/api/v1/cameras/{cam_a.id}/diagnostics/')
        self.assertEqual(cam_diag.status_code, status.HTTP_200_OK)
        cd = cam_diag.json()['data']
        self.assertEqual(cd['camera']['id'], str(cam_a.id))
        self.assertEqual(cd['health']['state'], 'online')
        self.assertIn('dual_key_status', cd)
        self.assertEqual(len(cd['recognition_diagnostics']['recent_logs']), 1)
        self.assertEqual(tech_a.get(f'/api/v1/cameras/{cam_b.id}/diagnostics/').status_code, status.HTTP_404_NOT_FOUND)

        # Scoped recognition/logs/ readable by technical_operator, strictly institution-scoped
        logs_res = tech_a.get('/api/v1/recognition/logs/')
        self.assertEqual(logs_res.status_code, status.HTTP_200_OK)
        raw_logs = logs_res.json()['data']
        logs = raw_logs['results'] if isinstance(raw_logs, dict) and 'results' in raw_logs else raw_logs
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]['camera_name'], 'Diag Cam A')
        self.assertNotIn('Secret Beta Cam', logs_res.content.decode('utf-8'))

        # Filtered recognition/logs/
        filtered_logs = tech_a.get(f'/api/v1/recognition/logs/?camera_source={cam_a.id}&recognition_status=high_confidence')
        self.assertEqual(filtered_logs.status_code, status.HTTP_200_OK)
        raw_flogs = filtered_logs.json()['data']
        flogs = raw_flogs['results'] if isinstance(raw_flogs, dict) and 'results' in raw_flogs else raw_flogs
        self.assertEqual(len(flogs), 1)

        # Student cannot access camera fleet or recognition/logs/
        stu_client = _client_for(self.student_user_a)
        self.assertEqual(stu_client.get('/api/v1/cameras/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(stu_client.get('/api/v1/recognition/logs/').status_code, status.HTTP_403_FORBIDDEN)

        # STRICT INVARIANT: technical_operator is 403 on grading, override, lecturer/session studio & unknown faces!
        self.assertEqual(tech_a.get(f'/api/v1/sessions/{sess_a.id}/roster-snapshot/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(tech_a.get(f'/api/v1/sessions/{sess_a.id}/clock/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(tech_a.get(f'/api/v1/sessions/{sess_a.id}/receipts/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(tech_a.get('/api/v1/recognition/unknown-faces/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(tech_a.get('/api/v1/reporting/analytics/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            tech_a.post(
                f'/api/v1/attendance/records/{rec_a.id}/override/',
                {'status': 'present', 'reason': 'unauthorized tech override'},
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            tech_a.post('/api/v1/sessions/', {'classroom': str(self.room_a.id)}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
