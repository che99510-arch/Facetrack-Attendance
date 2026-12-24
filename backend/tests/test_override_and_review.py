"""
Stage 2-F/G backend tests: attendance override + unknown-face review.
"""
import pytest
from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.attendance.models import AttendanceRecord
from apps.audit.models import AttendanceOverride, SystemAuditLog
from apps.institutions.models import Institution, InstitutionMembership
from apps.recognition.models import UnknownFace
from apps.students.models import Student
from apps.users.models import User


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def inst(db):
    return Institution.objects.create(name='Override Uni', code='OVU', status='active')


@pytest.fixture
def other_inst(db):
    return Institution.objects.create(name='Other Uni', code='OTH', status='active')


@pytest.fixture
def school_admin(db, inst):
    u = User.objects.create_user(email='sa@ovu.edu', username='sa_ovu',
                                 password='testpass123', role='school_admin',
                                 institution=inst)
    InstitutionMembership.objects.create(user=u, institution=inst,
                                         role='school_admin', is_default=True)
    return u


@pytest.fixture
def other_admin(db, other_inst):
    u = User.objects.create_user(email='sa@oth.edu', username='sa_oth',
                                 password='testpass123', role='school_admin',
                                 institution=other_inst)
    InstitutionMembership.objects.create(user=u, institution=other_inst,
                                         role='school_admin', is_default=True)
    return u


@pytest.fixture
def lecturer(db, inst):
    return User.objects.create_user(email='lec@ovu.edu', username='lec_ovu',
                                    password='testpass123', role='lecturer',
                                    institution=inst)


@pytest.fixture
def student(db, inst):
    return Student.objects.create(institution=inst, student_id='OVU-001',
                                  first_name='Ada', last_name='Lovelace',
                                  email='ada@ovu.edu')


@pytest.fixture
def other_student(db, other_inst):
    return Student.objects.create(institution=other_inst, student_id='OTH-001',
                                  first_name='Bob', last_name='Other',
                                  email='bob@oth.edu')


@pytest.fixture
def record(db, inst, student, lecturer):
    from apps.courses.models import Course
    from apps.sessions.models import AttendanceSession
    course = Course.objects.create(institution=inst, course_code='OV101',
                                   course_title='Override 101')
    session = AttendanceSession.objects.create(
        institution=inst, course=course, lecturer=lecturer,
        session_date=timezone.localdate(), start_time=timezone.now(),
        status='closed', trigger_type='manual', total_registered=1)
    return AttendanceRecord.objects.create(
        session=session, student=student, course=course, status='absent',
        attended_seconds=0, eligible_seconds=3600, attendance_percentage=0)


@pytest.fixture
def unknown_face(db, record):
    uf = UnknownFace(session=record.session, detected_at=timezone.now(),
                     confidence_score=0.21, snapshot_path='snapshots/x.jpg')
    uf.save()
    return uf


@pytest.mark.django_db
class TestAttendanceOverride:

    def test_override_success_records_audit_and_history(self, api, record, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/attendance/records/{record.id}/override/',
                     {'new_status': 'present', 'reason': 'Verified via seating chart'})
        assert r.status_code == 200
        body = r.json()['data']
        assert body['status'] == 'present'
        assert body['is_overridden'] is True
        assert body['override']['previous_status'] == 'absent'
        assert body['override']['new_status'] == 'present'
        record.refresh_from_db()
        assert record.status == 'present'
        ov = AttendanceOverride.objects.get(session=record.session, student=record.student)
        assert ov.previous_status == 'absent' and ov.updated_status == 'present'
        assert ov.user_id == school_admin.id
        assert SystemAuditLog.objects.filter(action='ATTENDANCE_OVERRIDDEN',
                                              resource_id=str(record.id)).exists()

    def test_override_reason_is_required(self, api, record, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/attendance/records/{record.id}/override/',
                     {'new_status': 'present', 'reason': 'x'})
        assert r.status_code == 400
        r = api.post(f'/api/v1/attendance/records/{record.id}/override/',
                     {'new_status': 'present'})
        assert r.status_code == 400

    def test_override_rejects_engine_state(self, api, record, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/attendance/records/{record.id}/override/',
                     {'new_status': 'pending_verification', 'reason': 'trying engine state'})
        assert r.status_code == 400

    def test_override_other_institution_not_found(self, api, record, other_admin):
        api.force_authenticate(user=other_admin)
        r = api.post(f'/api/v1/attendance/records/{record.id}/override/',
                     {'new_status': 'present', 'reason': 'cross tenant attempt'})
        assert r.status_code == 404

    def test_override_requires_staff_role(self, api, record):
        stu_user = User.objects.create_user(email='stu@ovu.edu', username='stu_ovu',
                                            password='testpass123', role='student',
                                            institution=record.session.institution)
        api.force_authenticate(user=stu_user)
        r = api.post(f'/api/v1/attendance/records/{record.id}/override/',
                     {'new_status': 'present', 'reason': 'student should not override'})
        assert r.status_code == 403

    def test_override_unauthenticated(self, api, record):
        r = api.post(f'/api/v1/attendance/records/{record.id}/override/',
                     {'new_status': 'present', 'reason': 'anonymous attempt'})
        assert r.status_code == 401


@pytest.mark.django_db
class TestUnknownFaceReview:

    def test_confirm_marks_reviewed_and_audited(self, api, unknown_face, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/recognition/unknown-faces/{unknown_face.id}/review/',
                     {'action': 'confirmed', 'notes': 'Not a registered student'})
        assert r.status_code == 200
        data = r.json()['data']
        assert data['reviewed'] is True
        assert data['review_action'] == 'confirmed'
        assert data['matched_student'] is None
        unknown_face.refresh_from_db()
        assert unknown_face.reviewed and unknown_face.reviewed_by_id == school_admin.id
        assert unknown_face.reviewed_at is not None
        assert SystemAuditLog.objects.filter(action='UNKNOWN_FACE_REVIEWED',
                                              resource_id=str(unknown_face.id)).exists()

    def test_reject_action(self, api, unknown_face, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/recognition/unknown-faces/{unknown_face.id}/review/',
                     {'action': 'rejected', 'notes': 'False positive'})
        assert r.status_code == 200
        assert r.json()['data']['review_action'] == 'rejected'

    def test_matched_requires_student(self, api, unknown_face, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/recognition/unknown-faces/{unknown_face.id}/review/',
                     {'action': 'matched'})
        assert r.status_code == 400

    def test_matched_links_student_in_same_institution(self, api, unknown_face, school_admin, student):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/recognition/unknown-faces/{unknown_face.id}/review/',
                     {'action': 'matched', 'student_id': str(student.id),
                      'notes': 'Confirmed by lecturer'})
        assert r.status_code == 200
        data = r.json()['data']
        assert data['matched_student'] == str(student.id)
        assert data['review_action'] == 'matched'
        unknown_face.refresh_from_db()
        assert unknown_face.matched_student_id == student.id

    def test_matched_cannot_link_other_institution_student(self, api, unknown_face,
                                                           school_admin, other_student):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/recognition/unknown-faces/{unknown_face.id}/review/',
                     {'action': 'matched', 'student_id': str(other_student.id)})
        assert r.status_code == 400
        unknown_face.refresh_from_db()
        assert unknown_face.matched_student_id is None

    def test_other_institution_admin_cannot_review(self, api, unknown_face, other_admin):
        api.force_authenticate(user=other_admin)
        r = api.post(f'/api/v1/recognition/unknown-faces/{unknown_face.id}/review/',
                     {'action': 'confirmed'})
        assert r.status_code == 404

    def test_legacy_payload_with_notes_only_still_works(self, api, unknown_face, school_admin):
        api.force_authenticate(user=school_admin)
        r = api.post(f'/api/v1/recognition/unknown-faces/{unknown_face.id}/review/',
                     {'notes': 'legacy call'})
        assert r.status_code == 200
        assert r.json()['data']['review_action'] == 'confirmed'
        assert r.json()['data']['notes'] == 'legacy call'

    def test_student_cannot_review(self, api, unknown_face, inst):
        stu_user = User.objects.create_user(email='stu2@ovu.edu', username='stu2_ovu',
                                            password='testpass123', role='student',
                                            institution=inst)
        api.force_authenticate(user=stu_user)
        r = api.post(f'/api/v1/recognition/unknown-faces/{unknown_face.id}/review/',
                     {'action': 'confirmed'})
        assert r.status_code == 403
