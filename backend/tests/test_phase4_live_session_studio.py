"""
Phase 4 Backend Tests — Live Session Studio (/sessions/:id):
  - Authoritative server timer, sessions/<id>/clock/, sessions/<id>/extend/ (+15m/+30m/custom), stop/finalize
  - Roster-scoped 3-tier InsightFace matching (Tier 1 enrolled frozen roster -> Tier 2 unenrolled flag -> Tier 3 unknown)
  - L2 cosine + top-1/top-2 margin check, deduplication window, interval merge against frozen SessionRosterSnapshot
  - Inline verification queue + manual override drawer (POST /attendance/records/{id}/override/ w/ required reason, AuditLog, receipt re-versioning)
  - Unknown-face review (POST /recognition/unknown-faces/{id}/review/)
  - Role capability flags & strict technical_operator exclusion from grading
"""
from datetime import timedelta
from unittest.mock import patch, MagicMock
import numpy as np
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.attendance.models import (
    AttendancePolicy, AttendanceObservation, PresenceInterval, AttendanceRecord,
)
from apps.attendance.interval_engine import IntervalEngine, IntervalResult
from apps.audit.models import AttendanceOverride, SystemAuditLog, SessionReceipt
from apps.audit.receipts import SessionReceiptService
from apps.courses.models import Course, CourseRegistration
from apps.embeddings.models import FaceEmbedding
from apps.institutions.models import Institution, InstitutionMembership
from apps.recognition.engine import RecognitionEngine, RecognitionResult
from apps.recognition.models import RecognitionLog, UnknownFace
from apps.recognition.services import SessionRecognitionPipeline
from apps.sessions.models import AttendanceSession, SessionRosterSnapshot
from apps.sessions.services import SessionService, SessionRosterService
from apps.students.models import Student
from apps.users.models import User


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def inst_a(db):
    return Institution.objects.create(name='Studio Uni A', code='SUA', status='active')


@pytest.fixture
def inst_b(db):
    return Institution.objects.create(name='Studio Uni B', code='SUB', status='active')


@pytest.fixture
def school_admin(db, inst_a):
    u = User.objects.create_user(
        email='admin@sua.edu', username='admin_sua', password='pw12345',
        role='school_admin', institution=inst_a,
    )
    InstitutionMembership.objects.create(user=u, institution=inst_a, role='school_admin', is_default=True)
    return u


@pytest.fixture
def other_admin(db, inst_b):
    u = User.objects.create_user(
        email='admin@sub.edu', username='admin_sub', password='pw12345',
        role='school_admin', institution=inst_b,
    )
    InstitutionMembership.objects.create(user=u, institution=inst_b, role='school_admin', is_default=True)
    return u


@pytest.fixture
def lecturer(db, inst_a):
    u = User.objects.create_user(
        email='lec@sua.edu', username='lec_sua', password='pw12345',
        role='lecturer', institution=inst_a,
    )
    InstitutionMembership.objects.create(user=u, institution=inst_a, role='lecturer', is_default=True)
    return u


@pytest.fixture
def lecturer_no_verify(db, inst_a):
    u = User.objects.create_user(
        email='noverify@sua.edu', username='noverify_sua', password='pw12345',
        role='lecturer', institution=inst_a, can_verify_attendance=False,
    )
    InstitutionMembership.objects.create(user=u, institution=inst_a, role='lecturer', is_default=True)
    return u


@pytest.fixture
def attendance_officer(db, inst_a):
    u = User.objects.create_user(
        email='officer@sua.edu', username='officer_sua', password='pw12345',
        role='attendance_officer', institution=inst_a,
    )
    InstitutionMembership.objects.create(user=u, institution=inst_a, role='attendance_officer', is_default=True)
    return u


@pytest.fixture
def tech_operator(db, inst_a):
    u = User.objects.create_user(
        email='tech@sua.edu', username='tech_sua', password='pw12345',
        role='technical_operator', institution=inst_a,
    )
    InstitutionMembership.objects.create(user=u, institution=inst_a, role='technical_operator', is_default=True)
    return u


@pytest.fixture
def studio_setup(db, inst_a, lecturer):
    course = Course.objects.create(
        institution=inst_a, course_code='CS401', course_title='Distributed Systems'
    )
    enrolled_a = Student.objects.create(
        institution=inst_a, student_id='SUA-001', first_name='Ada', last_name='Njoya', email='ada@sua.edu'
    )
    enrolled_b = Student.objects.create(
        institution=inst_a, student_id='SUA-002', first_name='Blaise', last_name='Tabi', email='blaise@sua.edu'
    )
    unenrolled_c = Student.objects.create(
        institution=inst_a, student_id='SUA-099', first_name='Carine', last_name='Mbah', email='carine@sua.edu'
    )
    CourseRegistration.objects.create(institution=inst_a, student=enrolled_a, course=course, status='enrolled')
    CourseRegistration.objects.create(institution=inst_a, student=enrolled_b, course=course, status='enrolled')
    # unenrolled_c is in the same institution, NOT enrolled in CS401!

    now = timezone.now()
    session = AttendanceSession.objects.create(
        institution=inst_a,
        course=course,
        lecturer=lecturer,
        session_date=timezone.localdate(),
        start_time=now - timedelta(minutes=5),
        scheduled_end_time=now + timedelta(minutes=55),
        status=AttendanceSession.Status.ACTIVE,
        trigger_type=AttendanceSession.TriggerType.MANUAL,
    )
    SessionRosterService.freeze_roster(session)
    return {
        'course': course,
        'session': session,
        'enrolled_a': enrolled_a,
        'enrolled_b': enrolled_b,
        'unenrolled_c': unenrolled_c,
    }


# ── 1. Authoritative Server Timer, Extend (+15m/+30m/custom), Stop ───────────

@pytest.mark.django_db
class TestAuthoritativeServerTimerAndLifecycle:

    def test_clock_and_extend_by_15_30_and_custom_minutes(self, api, lecturer, studio_setup):
        session = studio_setup['session']
        api.force_authenticate(user=lecturer)

        # 1. Authoritative clock endpoint
        r = api.get(f'/api/v1/sessions/{session.id}/clock/')
        assert r.status_code == 200
        clk = r.json()['data']
        assert clk['status'] == 'active'
        assert clk['server_time'] is not None
        assert clk['remaining_seconds'] > 0
        assert clk['can_extend'] is True
        assert clk['can_stop'] is True
        assert clk['can_finalize'] is True

        orig_end = session.end_time or session.scheduled_end_time

        # 2. Extend +15m server-side (no client end_time required!)
        r15 = api.post(f'/api/v1/sessions/{session.id}/extend/', {'minutes': 15}, format='json')
        assert r15.status_code == 200
        d15 = r15.json()['data']
        assert d15['extension_count'] == 1
        assert d15['server_time'] is not None
        assert d15['remaining_seconds'] >= int((55 + 15) * 60) - 5
        end_after_15 = timezone.datetime.fromisoformat(d15['end_time'].replace('Z', '+00:00'))
        assert int((end_after_15 - orig_end).total_seconds()) == 900

        # 3. Extend +30m server-side
        r30 = api.post(f'/api/v1/sessions/{session.id}/extend/', {'minutes': 30}, format='json')
        assert r30.status_code == 200
        assert r30.json()['data']['extension_count'] == 2

        # 4. Custom extension (e.g. 20m) + AuditLog written
        r20 = api.post(f'/api/v1/sessions/{session.id}/extend/', {'minutes': 20}, format='json')
        assert r20.status_code == 200
        assert r20.json()['data']['extension_count'] == 3
        assert SystemAuditLog.objects.filter(
            action='SESSION_EXTENDED', resource_id=str(session.id)
        ).count() == 3

    def test_extend_still_accepts_absolute_end_time_and_rejects_invalid(self, api, lecturer, studio_setup):
        session = studio_setup['session']
        api.force_authenticate(user=lecturer)

        bad = api.post(f'/api/v1/sessions/{session.id}/extend/', {}, format='json')
        assert bad.status_code == 400

        bad_mins = api.post(f'/api/v1/sessions/{session.id}/extend/', {'minutes': 0}, format='json')
        assert bad_mins.status_code == 400

        future = timezone.now() + timedelta(hours=3)
        ok = api.post(f'/api/v1/sessions/{session.id}/extend/', {'end_time': future.isoformat()}, format='json')
        assert ok.status_code == 200
        assert ok.json()['data']['extension_count'] == 1

    def test_stop_transitions_session_and_logs_audit(self, api, lecturer, studio_setup):
        session = studio_setup['session']
        api.force_authenticate(user=lecturer)

        r = api.post(f'/api/v1/sessions/{session.id}/stop/')
        assert r.status_code == 200
        assert r.json()['data']['status'] == 'closed'
        assert SystemAuditLog.objects.filter(
            action='SESSION_STOPPED', resource_id=str(session.id)
        ).exists()


# ── 2. Roster-Scoped 3-Tier Matching, L2 Cosine + Margin, Dedup & Interval Merge ──

@pytest.mark.django_db
class TestThreeTierRecognitionAndFrozenRoster:

    def test_l2_cosine_and_margin_checks(self):
        # Un-normalised vectors produce identical cosine similarity to unit vectors
        v1 = np.zeros(512, dtype=np.float32)
        v1[0] = 5.0
        v2 = np.zeros(512, dtype=np.float32)
        v2[0] = 3.0
        res = RecognitionEngine._match(v1, None, ['S1'], np.vstack([v2]), 0.50, 0.35)
        assert res.status == 'high_confidence'
        assert res.confidence == pytest.approx(1.0, abs=1e-4)
        assert res.margin == pytest.approx(1.0, abs=1e-4)

        # Two near-identical twins (margin 0.004 < 0.05) -> severe ambiguity -> unknown
        q = np.zeros(512, dtype=np.float32)
        q[0] = 1.0
        c1 = np.zeros(512, dtype=np.float32); c1[0] = 0.99; c1[1] = np.sqrt(1 - 0.99 ** 2)
        c2 = np.zeros(512, dtype=np.float32); c2[0] = 0.985; c2[1] = np.sqrt(1 - 0.985 ** 2)
        res_ambig = RecognitionEngine._match(
            q, None, ['TWIN_A', 'TWIN_B'], np.vstack([c1, c2]),
            0.50, 0.35, margin_threshold=0.05,
        )
        assert res_ambig.status == 'unknown'
        assert res_ambig.student_id is None
        assert res_ambig.match_tier == 'tier3_unknown'

        # Moderate ambiguity (margin ~0.03 between 0.025 and 0.05) -> downgraded to low_confidence (never auto-accepted!)
        c3 = np.zeros(512, dtype=np.float32); c3[0] = 0.95; c3[1] = np.sqrt(1 - 0.95 ** 2)
        c4 = np.zeros(512, dtype=np.float32); c4[0] = 0.92; c4[1] = np.sqrt(1 - 0.92 ** 2)
        res_border = RecognitionEngine._match(
            q, None, ['A', 'B'], np.vstack([c3, c4]),
            0.50, 0.35, margin_threshold=0.05,
        )
        assert res_border.status == 'low_confidence'
        assert res_border.match_tier == 'tier1_enrolled'

    def test_three_tier_matching_against_frozen_snapshot_flags_unenrolled_and_unknown(
        self, studio_setup, inst_a
    ):
        session = studio_setup['session']
        enrolled_a = studio_setup['enrolled_a']
        enrolled_b = studio_setup['enrolled_b']
        unenrolled_c = studio_setup['unenrolled_c']

        # Post-freeze SMS addition: student added to CourseRegistration AFTER session started
        # must NOT become Tier 1 in the frozen SessionRosterSnapshot!
        late_added = Student.objects.create(
            institution=inst_a, student_id='SUA-777', first_name='Late', last_name='Add', email='late@sua.edu'
        )
        CourseRegistration.objects.create(
            institution=inst_a, student=late_added, course=studio_setup['course'], status='enrolled'
        )

        def unit_basis(idx):
            v = np.zeros(512, dtype=np.float32)
            v[idx] = 1.0
            return v

        for stu, basis_idx in ((enrolled_a, 0), (enrolled_b, 1), (unenrolled_c, 2), (late_added, 3)):
            emb = FaceEmbedding(student=stu, is_active=True)
            emb.set_vector(unit_basis(basis_idx))
            emb.save()

        def make_mock_face(vec):
            f = MagicMock()
            f.bbox = np.array([10.0, 10.0, 90.0, 90.0])
            f.normed_embedding = vec
            return f

        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_faces = [
            make_mock_face(unit_basis(0)),        # Tier 1: enrolled_a (in frozen snapshot)
            make_mock_face(unit_basis(2)),        # Tier 2: unenrolled_c (in institution, NOT in frozen snapshot)
            make_mock_face(unit_basis(3)),        # Tier 2: late_added (added after freeze -> NOT in frozen snapshot!)
            make_mock_face(unit_basis(50)),       # Tier 3: unknown face (orthogonal to everyone)
        ]

        with patch('apps.embeddings.engine._get_insight_app') as mock_app, \
             patch('apps.notifications.services.NotificationService.alert_unenrolled_face') as mock_unenr_ws, \
             patch('apps.notifications.services.NotificationService.alert_unknown_face') as mock_unk_ws:
            mock_app.return_value.get = MagicMock(return_value=mock_faces)
            summary = SessionRecognitionPipeline.process_frame(session, frame, source='camera_edge')

        assert summary['tier1_enrolled'] == 1
        assert summary['tier2_unenrolled'] == 2
        assert summary['unknown'] == 1
        assert mock_unenr_ws.call_count == 2
        assert mock_unk_ws.call_count == 1

        # Only enrolled_a got an AttendanceObservation; Tier 2 unenrolled students did NOT!
        obs_students = list(
            AttendanceObservation.objects.filter(session=session).values_list('student_id', flat=True)
        )
        assert obs_students == [enrolled_a.id]

        # Tier 2 unenrolled detections logged with status='unenrolled'
        unenrolled_logs = RecognitionLog.objects.filter(
            session=session, recognition_status=RecognitionLog.RecognitionStatus.UNENROLLED
        )
        assert unenrolled_logs.count() == 2
        assert set(unenrolled_logs.values_list('student_id', flat=True)) == {unenrolled_c.id, late_added.id}

        # Tier 3 unknown face alert invoked
        assert mock_unk_ws.call_count == 1

    def test_unknown_face_creates_db_row_when_not_mocked(self, studio_setup):
        session = studio_setup['session']
        policy = AttendancePolicy.objects.create(institution=session.institution, dedup_window_seconds=15)
        r_unk = RecognitionResult(student_id=None, confidence=0.12, status='unknown', match_tier='tier3_unknown')
        with patch('apps.notifications.services.NotificationService._push_websocket'), \
             patch('apps.notifications.tasks.send_unknown_face_alert_email.delay'), \
             patch('apps.notifications.services.get_channel_layer', return_value=None):
            res = SessionRecognitionPipeline.process_results(session, [r_unk], policy=policy)
        assert res['unknown'] == 1
        assert UnknownFace.objects.filter(session=session, reviewed=False).count() == 1

    def test_dedup_window_suppresses_duplicates_and_merges_intervals(self, studio_setup):
        session = studio_setup['session']
        enrolled_a = studio_setup['enrolled_a']
        policy = AttendancePolicy.objects.create(
            institution=session.institution,
            absence_gap_seconds=120,
            dedup_window_seconds=15,
        )
        t0 = timezone.now()
        r_high = RecognitionResult(
            student_id=str(enrolled_a.id), confidence=0.88, status='high_confidence',
            match_tier='tier1_enrolled', margin=0.25, enrolled_in_roster=True,
        )

        with patch('apps.attendance.services.AttendanceService._broadcast_observation'):
            # 1st detection at t0 -> creates observation + opens PresenceInterval
            res1 = SessionRecognitionPipeline.process_results(session, [r_high], observed_at=t0, policy=policy)
            assert res1['tier1_enrolled'] == 1
            assert res1['tier1_deduplicated'] == 0

            # 2nd detection 5s later (inside 15s dedup window) -> deduplicated, interval merged!
            res2 = SessionRecognitionPipeline.process_results(
                session, [r_high], observed_at=t0 + timedelta(seconds=5), policy=policy
            )
            assert res2['tier1_enrolled'] == 0
            assert res2['tier1_deduplicated'] == 1

            # 3rd detection 25s later (outside 15s dedup window, inside 120s absence_gap_seconds) -> merged into SAME interval!
            res3 = SessionRecognitionPipeline.process_results(
                session, [r_high], observed_at=t0 + timedelta(seconds=25), policy=policy
            )
            assert res3['tier1_enrolled'] == 1

            # 4th detection 300s later (exceeds 120s absence_gap_seconds) -> closes old interval & opens 2nd interval!
            res4 = SessionRecognitionPipeline.process_results(
                session, [r_high], observed_at=t0 + timedelta(seconds=325), policy=policy
            )
            assert res4['tier1_enrolled'] == 1

        assert AttendanceObservation.objects.filter(session=session, student=enrolled_a).count() == 3
        intervals = list(PresenceInterval.objects.filter(session=session, student=enrolled_a).order_by('arrived_at'))
        assert len(intervals) == 2
        assert intervals[0].last_seen_at == t0 + timedelta(seconds=25)
        assert intervals[1].arrived_at == t0 + timedelta(seconds=325)

    def test_interval_engine_merge_intervals_merges_adjacent_within_gap(self):
        base = timezone.now()
        iv1 = IntervalResult(arrived_at=base, last_seen_at=base + timedelta(seconds=30), closed_at=base + timedelta(seconds=30))
        iv2 = IntervalResult(arrived_at=base + timedelta(seconds=90), last_seen_at=base + timedelta(seconds=150), closed_at=base + timedelta(seconds=150))
        iv3 = IntervalResult(arrived_at=base + timedelta(seconds=400), last_seen_at=base + timedelta(seconds=450), closed_at=base + timedelta(seconds=450))
        merged = IntervalEngine.merge_intervals([iv1, iv2, iv3], absence_gap_seconds=120)
        assert len(merged) == 2
        assert merged[0].arrived_at == base
        assert merged[0].last_seen_at == base + timedelta(seconds=150)
        assert merged[1].arrived_at == base + timedelta(seconds=400)


# ── 3. Studio State, Inline Verification, Override + Receipt Re-Versioning, Unknown Review ──

@pytest.mark.django_db
class TestStudioStateVerificationOverrideAndReceipts:

    def test_full_studio_flow_finalize_override_receipt_reversion_and_unknown_review(
        self, api, school_admin, studio_setup
    ):
        session = studio_setup['session']
        enrolled_a = studio_setup['enrolled_a']
        enrolled_b = studio_setup['enrolled_b']
        unenrolled_c = studio_setup['unenrolled_c']

        # Create a pending low-confidence observation for enrolled_a
        obs = AttendanceObservation.objects.create(
            session=session, student=enrolled_a, observed_at=timezone.now(),
            confidence_score=0.42, source='auto_low',
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        )
        PresenceInterval.objects.create(
            session=session, student=enrolled_a, arrived_at=obs.observed_at,
            last_seen_at=obs.observed_at, is_open=True,
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        )
        # Create an unreviewed UnknownFace and a Tier-2 unenrolled flag
        uf = UnknownFace.objects.create(
            session=session, snapshot_path='snapshots/unk1.jpg',
            detected_at=timezone.now(), confidence_score=0.18,
        )
        RecognitionLog.objects.create(
            session=session, student=unenrolled_c, frame_timestamp=timezone.now(),
            confidence_score=0.76, recognition_status=RecognitionLog.RecognitionStatus.UNENROLLED,
            match_tier='tier2_unenrolled', margin_score=0.20,
        )

        api.force_authenticate(user=school_admin)

        # 1. GET /sessions/<id>/studio-state/
        st = api.get(f'/api/v1/sessions/{session.id}/studio-state/')
        assert st.status_code == 200
        sd = st.json()['data']
        assert sd['roster_snapshot']['frozen'] is True
        assert sd['roster_snapshot']['count'] == 2
        assert len(sd['pending_observations']) == 1
        assert len(sd['unknown_faces']) == 1
        assert len(sd['unenrolled_flags']) == 1
        assert sd['capabilities']['can_verify_attendance'] is True
        assert sd['capabilities']['can_override_attendance'] is True

        # 2. Inline verification Accept -> updates obs AND live PresenceInterval
        vr = api.post(f'/api/v1/attendance/observations/{obs.id}/verify/', {'accepted': True}, format='json')
        assert vr.status_code == 200
        obs.refresh_from_db()
        assert obs.verification_state == 'accepted'
        iv = PresenceInterval.objects.get(session=session, student=enrolled_a)
        assert iv.verification_state == 'accepted'

        # 3. Finalize session -> issues immutable Receipt v1 and grades ONLY frozen roster (2 records, NOT unenrolled_c!)
        fin = api.post(f'/api/v1/attendance/sessions/{session.id}/finalize/')
        assert fin.status_code == 200
        fin_data = fin.json()['data']
        assert fin_data['records_created'] == 2
        assert fin_data['receipt']['version'] == 1
        assert AttendanceRecord.objects.filter(session=session, student=unenrolled_c).count() == 0

        r_v1 = SessionReceipt.objects.get(session=session, version=1)
        assert r_v1.is_current is True
        assert SessionReceiptService.verify_receipt(r_v1)['verified'] is True

        # 4. Manual override requires reason (>= 5 chars) -> 400 when too short
        rec_b = AttendanceRecord.objects.get(session=session, student=enrolled_b)
        bad_ov = api.post(
            f'/api/v1/attendance/records/{rec_b.id}/override/',
            {'new_status': 'present', 'reason': 'no'},
            format='json',
        )
        assert bad_ov.status_code == 400

        # Valid override -> writes AttendanceOverride + SystemAuditLog + re-versions receipt to v2!
        ov = api.post(
            f'/api/v1/attendance/records/{rec_b.id}/override/',
            {'new_status': 'present', 'reason': 'Student attended with paper sign-in slip'},
            format='json',
        )
        assert ov.status_code == 200
        ov_body = ov.json()['data']
        assert ov_body['status'] == 'present'
        assert ov_body['audit_logged'] is True
        assert ov_body['receipt']['version'] == 2
        assert ov_body['receipt']['supersedes_receipt_id'] == str(r_v1.id)

        r_v1.refresh_from_db()
        r_v2 = SessionReceipt.objects.get(session=session, version=2)
        assert r_v1.is_current is False
        assert r_v2.is_current is True
        assert r_v2.supersedes_receipt_id == r_v1.id
        assert r_v2.receipt_type == 'override_revision'
        assert SessionReceiptService.verify_receipt(r_v2)['verified'] is True
        assert SystemAuditLog.objects.filter(action='ATTENDANCE_OVERRIDDEN', resource_id=str(rec_b.id)).exists()
        assert SystemAuditLog.objects.filter(action='SESSION_RECEIPT_REVERSIONED', resource_id=str(r_v2.id)).exists()

        # 5. GET /sessions/<id>/receipts/ returns full version chain
        rcpt_list = api.get(f'/api/v1/sessions/{session.id}/receipts/')
        assert rcpt_list.status_code == 200
        assert len(rcpt_list.json()['data']['results']) == 2

        # 6. Unknown-face review (confirmed / matched)
        ur = api.post(
            f'/api/v1/recognition/unknown-faces/{uf.id}/review/',
            {'action': 'matched', 'student_id': str(enrolled_a.id), 'notes': 'Verified in person'},
            format='json',
        )
        assert ur.status_code == 200
        assert ur.json()['data']['review_action'] == 'matched'
        assert ur.json()['data']['enrolled_in_roster'] is True


# ── 4. Role Capability Flags, Strict technical_operator Exclusion & Tenant Isolation ──

@pytest.mark.django_db
class TestRoleCapabilitiesTechOperatorAndTenancy:

    def test_tech_operator_strictly_excluded_from_grading_even_if_flags_forced(
        self, api, tech_operator, studio_setup
    ):
        session = studio_setup['session']
        obs = AttendanceObservation.objects.create(
            session=session, student=studio_setup['enrolled_a'], observed_at=timezone.now(),
            confidence_score=0.45, source='auto_low',
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        )
        rec = AttendanceRecord.objects.create(
            session=session, student=studio_setup['enrolled_a'],
            course=studio_setup['course'], status='absent',
        )
        uf = UnknownFace.objects.create(
            session=session, snapshot_path='snapshots/u.jpg', detected_at=timezone.now(),
        )
        # Even if someone tries to force grading flags onto tech_operator in DB:
        tech_operator.can_start_sessions = True
        tech_operator.can_verify_attendance = True
        tech_operator.can_override_attendance = True
        tech_operator.save()

        api.force_authenticate(user=tech_operator)
        assert api.get(f'/api/v1/sessions/{session.id}/studio-state/').status_code == 403
        assert api.get(f'/api/v1/sessions/{session.id}/clock/').status_code == 403
        assert api.get(f'/api/v1/sessions/{session.id}/receipts/').status_code == 403
        assert api.post(f'/api/v1/sessions/{session.id}/extend/', {'minutes': 15}, format='json').status_code == 403
        assert api.post(f'/api/v1/sessions/{session.id}/stop/').status_code == 403
        assert api.post(f'/api/v1/attendance/sessions/{session.id}/finalize/').status_code == 403
        assert api.get('/api/v1/attendance/pending-verification/').status_code == 403
        assert api.post(f'/api/v1/attendance/observations/{obs.id}/verify/', {'accepted': True}, format='json').status_code == 403
        assert api.post(f'/api/v1/attendance/records/{rec.id}/override/', {'new_status': 'present', 'reason': 'tech attempt'}, format='json').status_code == 403
        assert api.post(f'/api/v1/recognition/unknown-faces/{uf.id}/review/', {'action': 'confirmed'}, format='json').status_code == 403

    def test_role_capability_flags_respected_for_lecturer_and_officer(
        self, api, lecturer, lecturer_no_verify, attendance_officer, studio_setup
    ):
        session = studio_setup['session']
        obs = AttendanceObservation.objects.create(
            session=session, student=studio_setup['enrolled_a'], observed_at=timezone.now(),
            confidence_score=0.45, source='auto_low',
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        )
        rec = AttendanceRecord.objects.create(
            session=session, student=studio_setup['enrolled_a'],
            course=studio_setup['course'], status='absent',
        )
        uf = UnknownFace.objects.create(
            session=session, snapshot_path='snapshots/u2.jpg', detected_at=timezone.now(),
        )

        # lecturer (default: can_verify=True, can_override=False)
        api.force_authenticate(user=lecturer)
        assert api.post(f'/api/v1/attendance/observations/{obs.id}/verify/', {'accepted': True}, format='json').status_code == 200
        assert api.post(f'/api/v1/recognition/unknown-faces/{uf.id}/review/', {'action': 'confirmed'}, format='json').status_code == 200
        assert api.post(f'/api/v1/attendance/records/{rec.id}/override/', {'new_status': 'present', 'reason': 'lecturer override'}, format='json').status_code == 403

        # lecturer with can_verify_attendance=False -> blocked from verify & unknown review
        session.lecturer = lecturer_no_verify
        session.save()
        obs2 = AttendanceObservation.objects.create(
            session=session, student=studio_setup['enrolled_b'], observed_at=timezone.now(),
            confidence_score=0.40, source='auto_low',
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        )
        uf2 = UnknownFace.objects.create(
            session=session, snapshot_path='snapshots/u3.jpg', detected_at=timezone.now(),
        )
        api.force_authenticate(user=lecturer_no_verify)
        assert api.post(f'/api/v1/attendance/observations/{obs2.id}/verify/', {'accepted': True}, format='json').status_code == 403
        assert api.post(f'/api/v1/recognition/unknown-faces/{uf2.id}/review/', {'action': 'confirmed'}, format='json').status_code == 403

        # attendance_officer (default: can_verify=True, can_override=True)
        api.force_authenticate(user=attendance_officer)
        assert api.post(f'/api/v1/attendance/observations/{obs2.id}/verify/', {'accepted': True}, format='json').status_code == 200
        assert api.post(f'/api/v1/attendance/records/{rec.id}/override/', {'new_status': 'present', 'reason': 'Officer verified sign-in'}, format='json').status_code == 200

    def test_cross_tenant_isolation_on_studio_endpoints(self, api, other_admin, studio_setup):
        session = studio_setup['session']
        rec = AttendanceRecord.objects.create(
            session=session, student=studio_setup['enrolled_a'],
            course=studio_setup['course'], status='absent',
        )
        api.force_authenticate(user=other_admin)
        assert api.get(f'/api/v1/sessions/{session.id}/studio-state/').status_code == 404
        assert api.get(f'/api/v1/sessions/{session.id}/clock/').status_code == 404
        assert api.get(f'/api/v1/sessions/{session.id}/receipts/').status_code == 404
        assert api.post(f'/api/v1/sessions/{session.id}/extend/', {'minutes': 15}, format='json').status_code == 404
        assert api.post(f'/api/v1/attendance/records/{rec.id}/override/', {'new_status': 'present', 'reason': 'cross tenant'}, format='json').status_code == 404

    def test_anonymous_requests_rejected_with_401_on_new_studio_endpoints(self, api, studio_setup):
        session = studio_setup['session']
        assert api.get(f'/api/v1/sessions/{session.id}/clock/').status_code == 401
        assert api.get(f'/api/v1/sessions/{session.id}/receipts/').status_code == 401
        assert api.get(f'/api/v1/sessions/{session.id}/studio-state/').status_code == 401

    def test_unenrolled_ws_broadcast_and_extended_clock_ws_payload(self, api, lecturer, studio_setup):
        session = studio_setup['session']
        unenrolled_c = studio_setup['unenrolled_c']
        fake_res = RecognitionResult(
            student_id=str(unenrolled_c.id), confidence=0.81, status='unenrolled',
            match_tier='tier2_unenrolled', margin=0.19, enrolled_in_roster=False,
        )
        with patch('apps.notifications.services.get_channel_layer') as mock_layer_fn, \
             patch('apps.notifications.services.async_to_sync', side_effect=lambda fn: fn) as mock_a2s:
            mock_layer = MagicMock()
            mock_layer_fn.return_value = mock_layer
            from apps.notifications.services import NotificationService
            payload = NotificationService.alert_unenrolled_face(session, unenrolled_c, fake_res)
            assert payload['match_tier'] == 'tier2_unenrolled'
            assert payload['enrolled_in_roster'] is False
            assert payload['student_id'] == str(unenrolled_c.id)
            assert mock_layer.group_send.called
            sent = mock_layer.group_send.call_args[0][1]
            assert sent['type'] == 'unenrolled_face_alert'
            assert sent['data']['enrolled_in_roster'] is False
