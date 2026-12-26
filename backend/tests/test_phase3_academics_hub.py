"""
Phase 3 backend tests — Academic & Canonical Sync Hub (/academics).

Covers:
  1. 5 Canonical DTOs & DRF Serializers (OrgNode, Person, Course, SectionSlot, Enrollment)
     + JSON Mapping Config validation & sample mapping.
  2. Read-only OrgNode hierarchy/filter tree (Faculty -> Dept -> Level) &
     flat SectionSlot for cross-listed / shared classes.
  3. Dry-run diff previews, max_enrollment_drop_pct hold guards, and SQLite-safe
     batched upserts (preserving PostgreSQL compatibility).
  4. Frozen session roster snapshots (immutable across subsequent SMS syncs
     and respected during finalization).
  5. Live sample-session policy preview using real IntervalEngine + evaluate_status.
  6. 5 DB-verified Setup Wizard steps.
  7. Tenant isolation across all Phase 3 endpoints.
"""
from datetime import time, timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.attendance.models import AttendancePolicy, AttendanceRecord
from apps.attendance.finalization import FinalizationService
from apps.audit.models import SystemAuditLog
from apps.courses.models import Course, CourseRegistration
from apps.integration.adapter import SchoolSystemAdapter
from apps.integration.batch_utils import batched_upsert, db_backend_vendor
from apps.integration.models import SMSConnection, SyncRun
from apps.institutions.models import AcademicLevel, Department, Faculty, Institution, InstitutionMembership
from apps.sessions.models import AttendanceSession, Classroom, SessionRosterSnapshot
from apps.students.models import Student
from apps.timetables.models import SectionSlot
from apps.users.models import User


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def inst_a(db):
    return Institution.objects.create(name='Highland Tech', code='HTA', status=Institution.Status.ACTIVE)


@pytest.fixture
def inst_b(db):
    return Institution.objects.create(name='Coastal Poly', code='CPB', status=Institution.Status.ACTIVE)


def _make_admin(inst, email):
    u = User.objects.create_user(
        email=email, username=email.split('@')[0], password='StrongPass!1',
        role='school_admin', institution=inst, is_verified=True,
    )
    InstitutionMembership.objects.create(
        user=u, institution=inst, role='school_admin', is_default=True,
    )
    return u


@pytest.fixture
def admin_a(db, inst_a):
    return _make_admin(inst_a, 'admina@hta.edu')


@pytest.fixture
def admin_b(db, inst_b):
    return _make_admin(inst_b, 'adminb@cpb.edu')


class _SampleCanonicalAdapter(SchoolSystemAdapter):
    def __init__(self, org_nodes=None, students=None, courses=None, sections=None, registrations=None):
        self._org = org_nodes or []
        self._students = students or []
        self._courses = courses or []
        self._sections = sections or []
        self._registrations = registrations or []
        self.last_error = None

    def push_attendance(self, d): return {'status': 'success'}
    def fetch_org_nodes(self, p=None): return self._org
    def fetch_students(self, p=None): return self._students
    def fetch_courses(self, p=None): return self._courses
    def fetch_section_slots(self, p=None): return self._sections
    def fetch_course_registrations(self, p=None): return self._registrations
    def fetch_classrooms(self, p=None): return []
    def fetch_timetables(self, p=None): return []
    def health_check(self): return True


# ---------------------------------------------------------------------------
# 1. 5 Canonical DTOs, DRF Serializers & JSON Mapping Config
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCanonicalDTOsAndMappingConfig:

    def test_canonical_schema_lists_all_five_dtos_and_default_mapping(self, api, admin_a):
        api.force_authenticate(user=admin_a)
        r = api.get('/api/v1/academics/canonical-schema/')
        assert r.status_code == 200
        body = r.json()['data']
        assert body['entities'] == ['OrgNode', 'Person', 'Course', 'SectionSlot', 'Enrollment']
        for entity in body['entities']:
            assert entity in body['schemas']
            assert entity in body['default_mapping_config']
        assert body['default_mapping_config']['OrgNode']['name'] == 'name'
        assert body['default_mapping_config']['max_enrollment_drop_pct'] == 25.0

        r2 = api.get('/api/v1/integration/canonical-schema/')
        assert r2.status_code == 200
        assert r2.json()['data']['entities'] == ['OrgNode', 'Person', 'Course', 'SectionSlot', 'Enrollment']

    def test_validate_mapping_config_supports_canonical_json_and_rejects_invalid(self, api, admin_a, inst_a):
        conn = SMSConnection.objects.create(
            institution=inst_a, name='Canonical SIS', adapter_type='mock', is_active=True,
        )
        api.force_authenticate(user=admin_a)

        canonical_mapping = {
            'OrgNode': {'name': 'dept_name', 'code': 'dept_code', 'node_type': 'kind'},
            'Person': {'external_id': 'sid', 'student_id': 'matric_no', 'first_name': 'fname', 'last_name': 'lname'},
            'Course': {'external_id': 'cid', 'course_code': 'code', 'course_title': 'title'},
            'SectionSlot': {'slot_code': 'sec_code', 'course_codes': 'cross_courses', 'room_code': 'room'},
            'Enrollment': {'student_code': 'matric_no', 'course_code': 'code', 'semester': 'term'},
            'max_enrollment_drop_pct': 15.0,
        }
        sample_adapter = _SampleCanonicalAdapter(
            org_nodes=[{'kind': 'department', 'dept_name': 'Computer Science', 'dept_code': 'CS'}],
            students=[{'sid': 'S1', 'matric_no': 'HT001', 'fname': 'Ada', 'lname': 'Lovelace'}],
            courses=[{'cid': 'C1', 'code': 'CS301', 'title': 'Algorithms'}],
            sections=[{'sec_code': 'CS301-X', 'cross_courses': ['CS301', 'MAT301'], 'room': 'LT-1', 'day_of_week': 'monday', 'start_time': '09:00', 'end_time': '11:00'}],
            registrations=[{'matric_no': 'HT001', 'code': 'CS301', 'term': 'S1', 'academic_year': '2026/2027'}],
        )
        with patch('apps.integration.views.get_adapter_for_connection', return_value=sample_adapter):
            r = api.post(
                f'/api/v1/integration/connections/{conn.id}/validate-mapping/',
                {'field_mapping': canonical_mapping},
                format='json',
            )
        assert r.status_code == 200, r.data
        body = r.json()['data']
        assert body['valid'] is True
        assert body['mapping_mode'] == 'canonical'
        assert body['sample_mapped']['Person'][0]['student_id'] == 'HT001'
        assert body['sample_mapped']['SectionSlot'][0]['is_cross_listed'] is True
        assert body['sample_mapped']['SectionSlot'][0]['course_codes'] == ['CS301', 'MAT301']

        # Invalid mapping (bad drop pct > 100) -> 400
        bad = api.post(
            f'/api/v1/integration/connections/{conn.id}/validate-mapping/',
            {'field_mapping': {'max_enrollment_drop_pct': 150}},
            format='json',
        )
        assert bad.status_code == status.HTTP_400_BAD_REQUEST

    def test_canonical_dto_endpoints_return_scoped_entities(self, api, admin_a, admin_b, inst_a, inst_b):
        fac = Faculty.objects.create(institution=inst_a, name='Engineering')
        dept = Department.objects.create(institution=inst_a, faculty=fac, name='Computer Science')
        lvl = AcademicLevel.objects.create(institution=inst_a, name='300 Level', order=3)
        s = Student.objects.create(
            institution=inst_a, student_id='HT001', first_name='Ada', last_name='Lovelace',
            email='ada@hta.edu', department=dept, level=lvl,
        )
        c = Course.objects.create(
            institution=inst_a, course_code='CS301', course_title='Algorithms',
            department=dept, level=lvl, credits=3,
        )
        slot = SectionSlot.objects.create(
            institution=inst_a, slot_code='CS301-X', course=c,
            course_codes=['CS301', 'MAT301'], day_of_week='monday',
            start_time=time(9, 0), end_time=time(11, 0),
            semester='S1', academic_year='2026/2027',
        )
        CourseRegistration.objects.create(
            institution=inst_a, student=s, course=c, section_slot=slot,
            semester='S1', academic_year='2026/2027',
        )

        api.force_authenticate(user=admin_a)
        assert api.get('/api/v1/academics/canonical/persons/').json()['data']['results'][0]['canonical_type'] == 'Person'
        assert api.get('/api/v1/academics/canonical/courses/').json()['data']['results'][0]['canonical_type'] == 'Course'
        sec_res = api.get('/api/v1/academics/canonical/section-slots/').json()['data']
        assert sec_res['flat'] is True
        assert sec_res['results'][0]['canonical_type'] == 'SectionSlot'
        assert sec_res['results'][0]['is_cross_listed'] is True
        assert sec_res['results'][0]['course_codes'] == ['CS301', 'MAT301']
        enr_res = api.get('/api/v1/academics/canonical/enrollments/').json()['data']
        assert enr_res['results'][0]['canonical_type'] == 'Enrollment'
        assert enr_res['results'][0]['section_slot_code'] == 'CS301-X'

        # Tenant isolation: admin_b sees none of inst_a's records
        api.force_authenticate(user=admin_b)
        assert api.get('/api/v1/academics/canonical/persons/').json()['data']['count'] == 0
        assert api.get('/api/v1/academics/canonical/courses/').json()['data']['count'] == 0
        assert api.get('/api/v1/academics/canonical/section-slots/').json()['data']['count'] == 0
        assert api.get('/api/v1/academics/canonical/enrollments/').json()['data']['count'] == 0


# ---------------------------------------------------------------------------
# 2. Read-only OrgNode Tree & Flat SectionSlot Cross-Listed Scheduling
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestOrgNodeReadOnlyTreeAndFlatSectionSlot:

    def test_org_node_tree_is_faculty_dept_level_and_strictly_read_only(self, api, admin_a, inst_a):
        fac = Faculty.objects.create(institution=inst_a, name='Science')
        dept = Department.objects.create(institution=inst_a, faculty=fac, name='Mathematics')
        AcademicLevel.objects.create(institution=inst_a, name='200 Level', order=2)

        api.force_authenticate(user=admin_a)
        r = api.get('/api/v1/institutions/org-nodes/?tree=1')
        assert r.status_code == 200
        body = r.json()['data']
        assert body['read_only'] is True
        assert body['hierarchy'] == ['faculty', 'department', 'level']
        assert len(body['tree']) == 2  # Faculty node + Academic Levels bucket
        assert body['tree'][0]['node_type'] == 'faculty'
        assert body['tree'][0]['children'][0]['node_type'] == 'department'
        assert body['tree'][0]['children'][0]['name'] == 'Mathematics'

        # Academics alias endpoint also works and is strictly read-only
        r2 = api.get('/api/v1/academics/org-nodes/')
        assert r2.status_code == 200
        assert r2.json()['data']['read_only'] is True
        assert api.post('/api/v1/institutions/org-nodes/', {'name': 'Hack'}, format='json').status_code == 405
        assert api.post('/api/v1/academics/org-nodes/', {'name': 'Hack'}, format='json').status_code == 405

    def test_flat_section_slot_allows_cross_listed_shared_classes_without_rigid_fk(self, api, admin_a, inst_a):
        api.force_authenticate(user=admin_a)
        # Create cross-listed SectionSlot spanning two courses, NO single course FK or instructor FK!
        r = api.post('/api/v1/timetables/sections/', {
            'slot_code': 'SHARED-301',
            'title': 'Computational Methods (CS + Math Shared)',
            'course_codes': ['CS301', 'MAT301'],
            'section_name': 'Shared',
            'instructor_name': 'Dr. Visiting Faculty',
            'room_code': 'LT-2',
            'day_of_week': 'wednesday',
            'start_time': '10:00',
            'end_time': '12:00',
            'semester': 'S1',
            'academic_year': '2026/2027',
            'capacity': 180,
        }, format='json')
        assert r.status_code == 201, r.data
        data = r.json()['data']
        assert data['is_cross_listed'] is True
        assert data['course_codes'] == ['CS301', 'MAT301']
        assert data['course'] is None
        assert data['instructor'] is None
        assert data['room_code'] == 'LT-2'

        # Invalid time range rejected
        bad = api.post('/api/v1/timetables/sections/', {
            'slot_code': 'BAD-1',
            'course_codes': ['CS101'],
            'day_of_week': 'monday',
            'start_time': '12:00',
            'end_time': '10:00',
            'semester': 'S1',
            'academic_year': '2026/2027',
        }, format='json')
        assert bad.status_code == status.HTTP_400_BAD_REQUEST

        # Filter cross-listed
        listed = api.get('/api/v1/timetables/sections/?cross_listed=true')
        assert listed.status_code == 200
        assert len(listed.json()['data']['results']) == 1


# ---------------------------------------------------------------------------
# 3. Dry-Run Diff Previews, max_enrollment_drop_pct Hold Guard & Batched Upsert
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestDryRunHoldGuardAndBatchedUpsert:

    def test_dry_run_preview_has_zero_db_mutations_and_applies_cleanly(self, api, admin_a, inst_a):
        fac = Faculty.objects.create(institution=inst_a, name='Engineering')
        dept = Department.objects.create(institution=inst_a, faculty=fac, name='Computer Science')
        AcademicLevel.objects.create(institution=inst_a, name='300 Level', order=3)
        conn = SMSConnection.objects.create(
            institution=inst_a, name='Main SIS', adapter_type='mock',
            max_enrollment_drop_pct=25.0, is_active=True,
        )

        adapter = _SampleCanonicalAdapter(
            org_nodes=[{'node_type': 'department', 'name': 'Computer Science', 'code': 'CS'}],
            students=[
                {'external_id': 'S1', 'student_id': 'HT101', 'first_name': 'Grace', 'last_name': 'Hopper', 'email': 'grace@hta.edu', 'department_code': 'CS'},
                {'external_id': 'S2', 'student_id': 'HT102', 'first_name': 'Alan', 'last_name': 'Turing', 'email': 'alan@hta.edu', 'department_code': 'CS'},
            ],
            courses=[
                {'external_id': 'C1', 'course_code': 'CS301', 'course_title': 'Algorithms', 'credits': 3, 'department_code': 'CS'},
            ],
            sections=[
                {'external_id': 'SL1', 'slot_code': 'SHARED-301', 'course_codes': ['CS301', 'MAT301'], 'day_of_week': 'tuesday', 'start_time': '10:00', 'end_time': '12:00', 'room_code': 'R1', 'semester': 'S1', 'academic_year': '2026/2027'},
            ],
            registrations=[
                {'student_code': 'HT101', 'course_code': 'CS301', 'semester': 'S1', 'academic_year': '2026/2027'},
                {'student_code': 'HT102', 'course_code': 'CS301', 'semester': 'S1', 'academic_year': '2026/2027'},
            ],
        )
        api.force_authenticate(user=admin_a)

        # 1. Dry-run preview -> zero DB writes!
        with patch('apps.integration.views.get_adapter_for_connection', return_value=adapter):
            r_dry = api.post(f'/api/v1/integration/connections/{conn.id}/dry-run/', {}, format='json')
        assert r_dry.status_code == 200, r_dry.data
        dry_body = r_dry.json()['data']
        assert dry_body['dry_run'] is True
        assert dry_body['can_apply'] is True
        assert dry_body['diff']['entities']['Person']['to_create'] == 2
        assert dry_body['diff']['entities']['Course']['to_create'] == 1
        assert dry_body['diff']['entities']['SectionSlot']['to_create'] == 1
        assert dry_body['diff']['entities']['SectionSlot']['cross_listed_count'] == 1
        assert dry_body['diff']['entities']['Enrollment']['to_create'] == 2
        assert dry_body['diff']['entities']['OrgNode']['read_only'] is True
        assert Student.objects.filter(institution=inst_a).count() == 0
        assert Course.objects.filter(institution=inst_a).count() == 0
        assert SectionSlot.objects.filter(institution=inst_a).count() == 0
        assert CourseRegistration.objects.filter(institution=inst_a).count() == 0

        # 2. Apply sync cleanly
        with patch('apps.integration.views.get_adapter_for_connection', return_value=adapter):
            r_apply = api.post(
                f'/api/v1/integration/connections/{conn.id}/sync/',
                {'synchronous': True},
                format='json',
            )
        assert r_apply.status_code == 200, r_apply.data
        apply_body = r_apply.json()['data']
        assert apply_body['status'] == 'success'
        assert apply_body['records_created'] == 6  # 2 students + 1 course + 1 slot + 2 enrollments
        assert Student.objects.filter(institution=inst_a).count() == 2
        assert SectionSlot.objects.filter(institution=inst_a, is_cross_listed=True).count() == 1
        assert CourseRegistration.objects.filter(institution=inst_a).count() == 2
        assert SystemAuditLog.objects.filter(action='CANONICAL_SYNC_APPLIED').exists()

    def test_enrollment_drop_hold_guard_blocks_catastrophic_drop_and_allows_override(self, api, admin_a, inst_a):
        conn = SMSConnection.objects.create(
            institution=inst_a, name='Guarded SIS', adapter_type='mock',
            max_enrollment_drop_pct=20.0, is_active=True,
        )
        course = Course.objects.create(institution=inst_a, course_code='CS201', course_title='Data Structures')
        students = []
        for i in range(10):
            s = Student.objects.create(
                institution=inst_a, student_id=f'HT2{i:02d}', first_name=f'Stu{i}', last_name='Test',
                external_id=f'EXT2{i:02d}',
            )
            students.append(s)
            CourseRegistration.objects.create(
                institution=inst_a, student=s, course=course,
                semester='S1', academic_year='2026/2027',
            )

        # Incoming feed only returns 4 of 10 enrollments -> 60% drop > 20% limit!
        dropping_adapter = _SampleCanonicalAdapter(
            students=[{'external_id': f'EXT2{i:02d}', 'student_id': f'HT2{i:02d}', 'first_name': f'Stu{i}', 'last_name': 'Test'} for i in range(10)],
            courses=[{'external_id': 'CS201', 'course_code': 'CS201', 'course_title': 'Data Structures v2', 'credits': 3}],
            registrations=[{'student_code': f'HT2{i:02d}', 'course_code': 'CS201', 'semester': 'S1', 'academic_year': '2026/2027'} for i in range(4)],
        )
        api.force_authenticate(user=admin_a)

        # Dry-run flags hold_triggered=True and can_apply=False
        with patch('apps.integration.views.get_adapter_for_connection', return_value=dropping_adapter):
            r_dry = api.post(f'/api/v1/integration/connections/{conn.id}/dry-run/', {}, format='json')
        assert r_dry.status_code == 200
        guard = r_dry.json()['data']['enrollment_guard']
        assert guard['hold_triggered'] is True
        assert guard['enrollment_drop_pct'] == 60.0
        assert guard['max_enrollment_drop_pct'] == 20.0

        # Attempting normal sync is HELD with 409 Conflict and ZERO mutations!
        with patch('apps.integration.views.get_adapter_for_connection', return_value=dropping_adapter):
            r_held = api.post(
                f'/api/v1/integration/connections/{conn.id}/sync/',
                {'synchronous': True},
                format='json',
            )
        assert r_held.status_code == status.HTTP_409_CONFLICT
        raw_held = r_held.json()
        held_body = raw_held.get('data') or raw_held.get('error', {}).get('details') or raw_held
        assert held_body['status'] == 'held'
        assert held_body['hold_triggered'] is True
        assert SyncRun.objects.filter(connection=conn, status='held').exists()
        assert SystemAuditLog.objects.filter(action='SYNC_HELD_ENROLLMENT_DROP').exists()
        # Course title was NOT mutated because hold aborted before any write
        course.refresh_from_db()
        assert course.course_title == 'Data Structures'

        # Explicit override proceeds and logs audit entry
        with patch('apps.integration.views.get_adapter_for_connection', return_value=dropping_adapter):
            r_ovr = api.post(
                f'/api/v1/integration/connections/{conn.id}/sync/',
                {'synchronous': True, 'force_override_hold': True},
                format='json',
            )
        assert r_ovr.status_code == 200
        assert r_ovr.json()['data']['hold_overridden'] is True
        course.refresh_from_db()
        assert course.course_title == 'Data Structures v2'

    def test_sqlite_safe_batched_upsert_handles_large_batches_cleanly(self, inst_a):
        from apps.courses.models import Course as CourseModel
        assert db_backend_vendor() in ('sqlite', 'postgresql')
        rows = [
            {
                'institution_id': inst_a.id,
                'course_code': f'BULK{i:03d}',
                'course_title': f'Bulk Course {i}',
                'credits': 3,
            }
            for i in range(250)
        ]
        created, updated, c_pks, u_pks = batched_upsert(
            CourseModel,
            lookup_fields=('institution_id', 'course_code'),
            update_fields=('course_title', 'credits'),
            rows=rows,
            batch_size=75,  # forces 4 SQL chunks on SQLite without exceeding variable limit
        )
        assert created == 250
        assert updated == 0
        assert len(c_pks) == 250

        # Second batch updates all 250 rows cleanly
        for r in rows:
            r['credits'] = 4
        c2, u2, _, _ = batched_upsert(
            CourseModel,
            lookup_fields=('institution_id', 'course_code'),
            update_fields=('course_title', 'credits'),
            rows=rows,
            batch_size=75,
        )
        assert c2 == 0
        assert u2 == 250


# ---------------------------------------------------------------------------
# 4. Frozen Session Roster Snapshots
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestFrozenSessionRosterSnapshots:

    def test_session_roster_snapshot_is_frozen_and_protects_finalization_from_later_syncs(
        self, api, admin_a, admin_b, inst_a, inst_b
    ):
        lecturer = User.objects.create_user(
            email='lec@hta.edu', username='lechta', password='StrongPass!1',
            role='lecturer', institution=inst_a,
        )
        fac = Faculty.objects.create(institution=inst_a, name='Engineering')
        dept = Department.objects.create(institution=inst_a, faculty=fac, name='CS')
        c = Course.objects.create(institution=inst_a, course_code='CS401', course_title='AI')
        s1 = Student.objects.create(institution=inst_a, student_id='FRZ001', first_name='First', last_name='Enrolled')
        s2 = Student.objects.create(institution=inst_a, student_id='FRZ002', first_name='Second', last_name='Enrolled')
        s3 = Student.objects.create(institution=inst_a, student_id='FRZ003', first_name='Late', last_name='Addition')
        for s in (s1, s2):
            CourseRegistration.objects.create(
                institution=inst_a, student=s, course=c, semester='S1', academic_year='2026/2027',
            )

        api.force_authenticate(user=admin_a)
        r_sess = api.post('/api/v1/sessions/', {
            'course': str(c.id),
            'classroom': None,
            'session_date': '2026-12-24',
        }, format='json')
        assert r_sess.status_code == 201, r_sess.data
        session_id = r_sess.json()['data']['id']

        # Verify frozen snapshot endpoint returns exactly the 2 enrolled students
        r_snap = api.get(f'/api/v1/sessions/{session_id}/roster-snapshot/')
        assert r_snap.status_code == 200
        snap_body = r_snap.json()['data']
        assert snap_body['frozen'] is True
        assert snap_body['count'] == 2
        assert [x['student_code'] for x in snap_body['results']] == ['FRZ001', 'FRZ002']

        # Tenant isolation: admin_b gets 404
        api.force_authenticate(user=admin_b)
        assert api.get(f'/api/v1/sessions/{session_id}/roster-snapshot/').status_code == 404

        # Simulate post-freeze SMS churn: drop s2, add s3, rename s1
        api.force_authenticate(user=admin_a)
        CourseRegistration.objects.filter(institution=inst_a, student=s2, course=c).delete()
        CourseRegistration.objects.create(
            institution=inst_a, student=s3, course=c, semester='S1', academic_year='2026/2027',
        )
        s1.first_name = 'RenamedLater'
        s1.save(update_fields=['first_name'])

        # Snapshot remains completely frozen!
        r_snap2 = api.get(f'/api/v1/sessions/{session_id}/roster-snapshot/')
        snap_body2 = r_snap2.json()['data']
        assert snap_body2['count'] == 2
        assert [(x['student_code'], x['student_name']) for x in snap_body2['results']] == [
            ('FRZ001', 'First Enrolled'),
            ('FRZ002', 'Second Enrolled'),
        ]

        # Finalization uses the FROZEN roster (s1 and s2), NOT live mutable registrations (s1 and s3)
        session = AttendanceSession.objects.get(pk=session_id)
        session.end_time = session.start_time + timedelta(minutes=60)
        session.save(update_fields=['end_time'])
        res = FinalizationService.finalize_session(session, finalized_by=admin_a)
        assert res['records_created'] == 2
        recorded_student_codes = set(
            AttendanceRecord.objects.filter(session=session).values_list('student__student_id', flat=True)
        )
        assert recorded_student_codes == {'FRZ001', 'FRZ002'}


# ---------------------------------------------------------------------------
# 5. Live Sample-Session Policy Preview
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestLiveSampleSessionPolicyPreview:

    def test_preview_evaluates_draft_policy_live_and_changes_with_thresholds(self, api, admin_a, inst_a):
        api.force_authenticate(user=admin_a)

        # Strict policy: late after 5 min, min presence 65% (so 18m late arrival stays 'late' at 70% presence, while 20m/60m=33% is 'absent')
        r_strict = api.post('/api/v1/attendance/policies/preview/', {
            'policy': {
                'grace_period_minutes': 3,
                'late_threshold_minutes': 5,
                'early_departure_minutes': 15,
                'absence_gap_seconds': 120,
                'min_presence_ratio': 0.65,
                'min_eligibility_percent': 75.0,
                'high_confidence_threshold': 0.55,
                'low_confidence_threshold': 0.35,
            },
            'session_duration_minutes': 60,
        }, format='json')
        assert r_strict.status_code == 200, r_strict.data
        strict_data = r_strict.json()['data']
        by_id_strict = {s['id']: s for s in strict_data['samples']}
        assert by_id_strict['on_time_full']['attendance_status'] == 'present'
        assert by_id_strict['late_arrival']['attendance_status'] == 'late'
        assert by_id_strict['left_early']['attendance_status'] == 'left_early'
        assert by_id_strict['insufficient_presence']['attendance_status'] == 'absent'
        assert by_id_strict['low_confidence_review']['attendance_status'] == 'pending_verification'
        assert by_id_strict['unknown_below_threshold']['confidence_band'] == 'unknown'

        # Relaxed policy: late after 25 min, early departure 20m -> late_arrival (+18m) and left_early (-18m before end) BOTH flip to PRESENT!
        r_relaxed = api.post('/api/v1/attendance/policies/preview/', {
            'policy': {
                'grace_period_minutes': 20,
                'late_threshold_minutes': 25,
                'early_departure_minutes': 20,
                'absence_gap_seconds': 300,
                'min_presence_ratio': 0.30,
                'min_eligibility_percent': 70.0,
                'high_confidence_threshold': 0.45,
                'low_confidence_threshold': 0.30,
            },
            'session_duration_minutes': 60,
        }, format='json')
        assert r_relaxed.status_code == 200
        by_id_relaxed = {s['id']: s for s in r_relaxed.json()['data']['samples']}
        assert by_id_relaxed['late_arrival']['attendance_status'] == 'present'
        assert by_id_relaxed['left_early']['attendance_status'] == 'present'
        # Zero DB policies created by preview!
        assert AttendancePolicy.objects.filter(institution=inst_a).count() == 0


# ---------------------------------------------------------------------------
# 6. 5 DB-Verified Setup Wizard Steps
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestFiveDbVerifiedSetupWizard:

    def test_setup_wizard_steps_are_strictly_db_verified_and_advance_with_real_records(self, api, admin_a, inst_a):
        api.force_authenticate(user=admin_a)

        # Blank institution: 0 of 5 steps verified in DB
        r0 = api.get('/api/v1/academics/setup-status/')
        assert r0.status_code == 200
        b0 = r0.json()['data']
        assert b0['db_verified'] is True
        assert b0['total_steps'] == 5
        assert b0['verified_count'] == 0
        assert b0['verified_complete'] is False
        assert len(b0['verified_steps']) == 5

        # Step 1: Org structure (Faculty + Dept) or active SMSConnection
        fac = Faculty.objects.create(institution=inst_a, name='Science')
        dept = Department.objects.create(institution=inst_a, faculty=fac, name='Computing')
        AcademicLevel.objects.create(institution=inst_a, name='100 Level', order=1)

        # Step 2: Roster + Courses + Enrollments
        stu = Student.objects.create(
            institution=inst_a, student_id='SET001', first_name='Nora', last_name='Jones',
            department=dept, embedding_trained=True,
        )
        crs = Course.objects.create(
            institution=inst_a, course_code='CS101', course_title='Intro CS', department=dept,
        )
        CourseRegistration.objects.create(
            institution=inst_a, student=stu, course=crs, semester='S1', academic_year='2026/2027',
        )

        # Step 3: Timetable / Flat SectionSlot + Classroom
        Classroom.objects.create(institution=inst_a, code='RM101', name='Lecture Hall 1', capacity=80)
        SectionSlot.objects.create(
            institution=inst_a, slot_code='CS101-A', course=crs, course_codes=['CS101'],
            day_of_week='monday', start_time=time(8, 0), end_time=time(10, 0),
            semester='S1', academic_year='2026/2027',
        )

        # Step 4 already satisfied (1/1 trained students -> embedding_trained=True)
        # Step 5 not yet satisfied (no AttendancePolicy)
        r4 = api.get('/api/v1/academics/setup-status/')
        b4 = r4.json()['data']
        assert b4['verified_count'] == 4
        assert b4['verified_complete'] is False
        assert b4['next_unverified_step'] == 'attendance_policy'

        # Add active AttendancePolicy -> all 5 steps verified in DB!
        AttendancePolicy.objects.create(institution=inst_a, name='Default Policy', is_active=True)
        r5 = api.post('/api/v1/academics/setup-status/verify/', {}, format='json')
        assert r5.status_code == 200
        b5 = r5.json()['data']
        assert b5['verified_count'] == 5
        assert b5['verified_complete'] is True
        assert b5['next_unverified_step'] is None
        assert b5['current_step'] == 'ready'
        inst_a.refresh_from_db()
        assert inst_a.onboarding_step == 'ready'

        # Legacy /register/onboarding/ also exposes the 5 DB-verified steps
        r_leg = api.get('/api/v1/register/onboarding/')
        assert r_leg.status_code == 200
        assert r_leg.json()['data']['db_verified'] is True
        assert r_leg.json()['data']['verified_count'] == 5


class TestStudentListIncludesOrgNames:
    """List rows must carry department/level names (roster renders them)."""

    def test_list_rows_include_names(self, api, inst_a, admin_a):
        from apps.students.models import Student
        fac = Faculty.objects.create(institution=inst_a, name='Science', code='SCI')
        dept = Department.objects.create(
            institution=inst_a, faculty=fac, name='Computer Science', code='CS')
        lvl = AcademicLevel.objects.create(
            institution=inst_a, name='Level 200', order=2)
        Student.objects.create(
            institution=inst_a, student_id='HT001', first_name='Amina',
            last_name='Njoya', department=dept, level=lvl)
        api.force_authenticate(user=admin_a)
        r = api.get('/api/v1/students/')
        assert r.status_code == 200
        row = r.data['results'][0]
        assert row['department_name'] == 'Computer Science'
        assert row['level_name'] == 'Level 200'


# ---------------------------------------------------------------------------
# 6. Attendance policy create (Step 5 gate)
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestAttendancePolicyCreate:

    DRAFT = {
        'name': 'Default Policy',
        'grace_period_minutes': 10,
        'late_threshold_minutes': 15,
        'early_departure_minutes': 10,
        'absence_gap_seconds': 120,
        'min_presence_ratio': 0.75,
        'min_eligibility_percent': 75,
        'high_confidence_threshold': 0.5,
        'low_confidence_threshold': 0.35,
    }

    def test_create_policy_resolves_institution_from_tenancy(self, api, admin_a, inst_a):
        """Regression: POST without `institution` must 201, not 400.

        The panel sends the bare draft; perform_create resolves the
        institution from tenancy. Requiring the field in the serializer
        400d every legitimate save.
        """
        from apps.attendance.models import AttendancePolicy
        api.force_authenticate(user=admin_a)
        r = api.post('/api/v1/attendance/policies/', self.DRAFT, format='json')
        assert r.status_code == 201, r.content[:500]
        saved = r.json()['data']
        assert saved['institution'] == str(inst_a.id)
        assert saved['is_active'] is True
        assert AttendancePolicy.objects.filter(
            institution=inst_a, is_active=True).count() == 1

    def test_create_policy_ignores_spoofed_institution(self, api, admin_a, inst_a, inst_b):
        """A client-supplied institution id must not override tenancy."""
        api.force_authenticate(user=admin_a)
        payload = {**self.DRAFT, 'institution': str(inst_b.id)}
        r = api.post('/api/v1/attendance/policies/', payload, format='json')
        assert r.status_code == 201, r.content[:500]
        assert r.json()['data']['institution'] == str(inst_a.id)

    def test_second_default_policy_rejected(self, api, admin_a, inst_a):
        """One default (course-less) policy per institution."""
        api.force_authenticate(user=admin_a)
        assert api.post('/api/v1/attendance/policies/', self.DRAFT, format='json').status_code == 201
        r = api.post('/api/v1/attendance/policies/', self.DRAFT, format='json')
        assert r.status_code == 400
