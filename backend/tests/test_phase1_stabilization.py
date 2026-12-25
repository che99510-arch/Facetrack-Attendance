"""
Phase 1 (Gate 1) stabilization regression tests.

Covers:
- UserSerializer exposes institution_status & institution_name
- AttendanceSessionSerializer exposes classroom_detail
- AttendanceRecordSerializer exposes session_date & course_code
- Student attendance history, course breakdown & per-session status use real
  AttendanceRecord.Status choices & fields (previously broken: always [] / 500)
- FinalizationService & override_record keep AttendanceSession.total_approved in sync
- Live session WS payloads carry non-null id / observation_id / unknown_face_id
"""
from datetime import timedelta
from unittest.mock import patch, MagicMock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.institutions.models import Institution, InstitutionMembership
from apps.users.models import User
from apps.students.models import Student
from apps.courses.models import Course, CourseRegistration
from apps.sessions.models import AttendanceSession, Classroom
from apps.attendance.models import AttendanceRecord, AttendanceObservation
from apps.attendance.services import AttendanceService


@pytest.fixture
def api():
    return APIClient()


@pytest.mark.django_db
class TestPhase1BackendStabilization:

    def test_users_me_exposes_institution_status_pending_and_suspended(self, api):
        pending_inst = Institution.objects.create(
            name='Pending College', code='PENDC', status=Institution.Status.PENDING_APPROVAL
        )
        pending_admin = User.objects.create_user(
            email='pending@college.edu', username='pendingadmin',
            password='StrongPass123!', role='school_admin', institution=pending_inst,
        )
        api.force_authenticate(user=pending_admin)
        r = api.get('/api/v1/users/me/')
        assert r.status_code == 200
        body = r.json()['data']
        assert body['institution_status'] == 'pending_approval'
        assert body['institution_name'] == 'Pending College'

        suspended_inst = Institution.objects.create(
            name='Suspended Uni', code='SUSPU1', status=Institution.Status.SUSPENDED
        )
        suspended_admin = User.objects.create_user(
            email='susp@uni.edu', username='suspadmin',
            password='StrongPass123!', role='school_admin', institution=suspended_inst,
        )
        api.force_authenticate(user=suspended_admin)
        r2 = api.get('/api/v1/users/me/')
        assert r2.status_code == 200
        body2 = r2.json()['data']
        assert body2['institution_status'] == 'suspended'
        assert body2['institution_name'] == 'Suspended Uni'

    def test_session_serializer_includes_classroom_detail(self, api, institution, course_fixture, lecturer_fixture, classroom_fixture, session_fixture):
        lecturer_fixture.institution = institution
        lecturer_fixture.save(update_fields=['institution'])
        InstitutionMembership.objects.create(
            user=lecturer_fixture, institution=institution, role='lecturer', is_default=True
        )
        api.force_authenticate(user=lecturer_fixture)
        r = api.get(f'/api/v1/sessions/{session_fixture.id}/')
        assert r.status_code == 200
        data = r.json()['data']
        assert data['classroom'] == str(classroom_fixture.id)
        assert data['classroom_detail'] is not None
        assert data['classroom_detail']['code'] == 'ROOM-101'

    def test_student_attendance_endpoints_use_valid_statuses_and_fields(
        self, api, institution, department, course_fixture, lecturer_fixture,
        classroom_fixture
    ):
        lecturer_fixture.institution = institution
        lecturer_fixture.save(update_fields=['institution'])
        student_user = User.objects.create_user(
            email='stu1@test.edu', username='stu1', password='StrongPass123!',
            role='student', institution=institution,
        )
        student = Student.objects.create(
            institution=institution, user=student_user, student_id='STU9001',
            first_name='Ada', last_name='Lovelace', email='stu1@test.edu',
            department=department,
        )
        CourseRegistration.objects.create(
            institution=institution, student=student, course=course_fixture,
            semester='First', academic_year='2025/2026',
        )
        today = timezone.localdate()
        now = timezone.now()
        session = AttendanceSession.objects.create(
            institution=institution, course=course_fixture, lecturer=lecturer_fixture,
            classroom=classroom_fixture, session_date=today, start_time=now - timedelta(minutes=30),
            end_time=now, status=AttendanceSession.Status.FINALIZED,
            total_registered=1, total_approved=1,
        )
        rec = AttendanceRecord.objects.create(
            session=session, student=student, course=course_fixture,
            status=AttendanceRecord.Status.PRESENT,
            attended_seconds=1800.0, eligible_seconds=1800.0,
            attendance_percentage=100.0,
            first_seen_at=now - timedelta(minutes=29),
            last_seen_at=now,
        )

        api.force_authenticate(user=student_user)

        # 1. Full history returns present record with session_date & course_code
        r_hist = api.get('/api/v1/student/attendance/')
        assert r_hist.status_code == 200
        rows = r_hist.json()['data']
        assert len(rows) == 1
        assert rows[0]['id'] == str(rec.id)
        assert rows[0]['status'] == 'present'
        assert rows[0]['course_code'] == 'CS101'
        assert rows[0]['session_date'] == str(today)

        # 2. Per-course attendance returns summary + records
        r_course = api.get(f'/api/v1/student/attendance/{course_fixture.id}/')
        assert r_course.status_code == 200
        cdata = r_course.json()['data']
        assert cdata['total_sessions'] == 1
        assert cdata['attended'] == 1
        assert cdata['attendance_rate'] == 100.0
        assert len(cdata['records']) == 1

        # 3. Per-session status returns 200 (previously 500 AttributeError)
        r_status = api.get(f'/api/v1/student/attendance-status/{session.id}/')
        assert r_status.status_code == 200
        sdata = r_status.json()['data']
        assert sdata['status'] == 'present'
        assert sdata['attendance_percentage'] == 100.0
        assert 'first_seen_at' in sdata
        assert 'is_overridden' in sdata

    def test_override_updates_session_total_approved(
        self, api, institution, department, course_fixture, lecturer_fixture,
        classroom_fixture, student_fixture, session_fixture, pending_record_fixture
    ):
        institution.status = 'active'
        institution.save(update_fields=['status'])
        admin = User.objects.create_user(
            email='sa@test.edu', username='sa1', password='StrongPass123!',
            role='school_admin', institution=institution,
        )
        InstitutionMembership.objects.create(
            user=admin, institution=institution, role='school_admin', is_default=True
        )
        session_fixture.status = AttendanceSession.Status.FINALIZED
        session_fixture.total_approved = 0
        session_fixture.save(update_fields=['status', 'total_approved'])

        api.force_authenticate(user=admin)
        r = api.post(
            f'/api/v1/attendance/records/{pending_record_fixture.id}/override/',
            {'new_status': 'present', 'reason': 'Verified student attended in person'},
            format='json',
        )
        assert r.status_code == 200
        session_fixture.refresh_from_db()
        assert session_fixture.total_approved == 1

    def test_broadcast_observation_includes_id_and_observation_id(
        self, institution, student_fixture, course_fixture, lecturer_fixture, session_fixture
    ):
        rec = AttendanceRecord.objects.create(
            session=session_fixture, student=student_fixture, course=course_fixture,
            status=AttendanceRecord.Status.PENDING_VERIFICATION,
        )
        obs = AttendanceObservation.objects.create(
            session=session_fixture, student=student_fixture,
            observed_at=timezone.now(), confidence_score=0.42, source='auto_low',
            verification_state='unverified',
        )
        mock_layer = MagicMock()
        with patch('apps.attendance.services.get_channel_layer', return_value=mock_layer), \
             patch('apps.attendance.services.async_to_sync', side_effect=lambda fn: fn):
            AttendanceService._broadcast_observation(session_fixture, obs, student_fixture)

        mock_layer.group_send.assert_called_once()
        payload = mock_layer.group_send.call_args[0][1]['data']
        assert payload['id'] == str(rec.id)
        assert payload['observation_id'] == str(obs.id)
        assert payload['record_id'] == str(rec.id)
        assert payload['requires_review'] is True

    def test_alert_unknown_face_includes_id_and_unknown_face_id(
        self, student_fixture, session_fixture
    ):
        from apps.notifications.services import NotificationService
        from apps.recognition.models import UnknownFace

        result = MagicMock(unknown_face_id=None, confidence=0.25)
        mock_layer = MagicMock()
        with patch('apps.recognition.services.RecognitionLogService._save_snapshot', return_value='unknown/test.jpg'), \
             patch('apps.notifications.services.get_channel_layer', return_value=mock_layer), \
             patch('apps.notifications.services.async_to_sync', side_effect=lambda fn: fn), \
             patch.object(NotificationService, 'create'):
            NotificationService.alert_unknown_face(session_fixture, None, result)

        created = UnknownFace.objects.filter(session=session_fixture).latest('created_at')
        mock_layer.group_send.assert_called_once()
        payload = mock_layer.group_send.call_args[0][1]['data']
        assert payload['id'] == str(created.id)
        assert payload['unknown_face_id'] == str(created.id)
        assert payload['session_id'] == str(session_fixture.id)

    def test_finalize_session_syncs_total_approved(
        self, institution, student_fixture, course_fixture, session_fixture
    ):
        from apps.attendance.finalization import FinalizationService
        from apps.attendance.models import AttendanceRecord

        now = timezone.now()
        session_fixture.start_time = now - timedelta(minutes=20)
        session_fixture.end_time = now
        session_fixture.total_approved = 0
        session_fixture.save(update_fields=['start_time', 'end_time', 'total_approved'])

        CourseRegistration.objects.create(
            institution=institution,
            student=student_fixture,
            course=course_fixture,
            semester='First',
            academic_year='2025/2026',
        )
        for mins_ago in range(19, -1, -1):
            AttendanceObservation.objects.create(
                session=session_fixture,
                student=student_fixture,
                observed_at=now - timedelta(minutes=mins_ago),
                confidence_score=0.92,
                source='auto_high',
                verification_state='accepted',
            )
        FinalizationService.finalize_session(session_fixture)
        session_fixture.refresh_from_db()
        rec = AttendanceRecord.objects.get(session=session_fixture, student=student_fixture)
        assert rec.status == AttendanceRecord.Status.PRESENT
        assert session_fixture.status == AttendanceSession.Status.FINALIZED
        assert session_fixture.total_approved == 1

