"""
Phase C7 — data-protection test suite.

Covers:
  A. Consent policy versioning (registry, versioned grant evidence,
     reconsent-needed list, stale version 409).
  B. Deletion workflow + immutable receipts (withdraw, admin erase,
     student self-delete, tenant scoping, audit trail).
  C. Retention automation (purge_expired_attendance, purge_inactive_student_data,
     period 0 disables, retention config API).
  D. DPA acknowledgement (status, acknowledge, version mismatch 409, audit).
  E. Public policy documents (no auth).
  F. Student data export JSON (no template bytes / photos leaked).
"""
from datetime import timedelta

import numpy as np
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.attendance.models import AttendanceRecord
from apps.audit.models import SystemAuditLog
from apps.embeddings.consent_policy import (
    CURRENT_VERSION, POLICY_VERSIONS, current_policy, get_policy,
)
from apps.embeddings.deletion import erase_student_data, issue_deletion_receipt
from apps.embeddings.dpa import DPA_VERSION
from apps.embeddings.models import (
    BiometricConsent, DataDeletionReceipt, FaceEmbedding,
)
from apps.embeddings.retention import (
    purge_expired_attendance, purge_inactive_student_data,
)
from apps.institutions.models import (
    Department, Faculty, Institution, InstitutionSettings,
)
from apps.sessions.models import AttendanceSession
from apps.students.models import Student, StudentPhoto


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def admin_client(admin_user):
    client = APIClient()
    client.force_authenticate(user=admin_user)
    return client


@pytest.fixture
def student_client(student_user):
    client = APIClient()
    client.force_authenticate(user=student_user)
    return client


@pytest.fixture
def school_admin_user(db, institution):
    from apps.users.models import User
    return User.objects.create_user(
        email='schooladmin@test.com', username='schooladmin',
        password='testpass123', role='school_admin',
        institution=institution)


@pytest.fixture
def school_admin_client(school_admin_user):
    client = APIClient()
    client.force_authenticate(user=school_admin_user)
    return client


@pytest.fixture
def other_institution(db):
    return Institution.objects.create(
        name='Other University', code='OTHERU', status='active')


@pytest.fixture
def other_student(db, other_institution):
    faculty = Faculty.objects.create(institution=other_institution, name='Sci')
    dept = Department.objects.create(
        institution=other_institution, faculty=faculty, name='Math')
    return Student.objects.create(
        institution=other_institution, student_id='OTH001',
        first_name='Other', last_name='Student', department=dept)


def _vector():
    v = np.zeros(512, dtype=np.float32)
    v[0] = 1.0
    return v


def _template(student):
    emb = FaceEmbedding(student=student, photo_count=1, is_active=True,
                        trained_at=timezone.now(), embedding_model='buffalo_l')
    emb.set_vector(_vector())
    emb.save()
    return emb


def _consent(student, version=None, text=None):
    consent, _ = BiometricConsent.objects.get_or_create(student=student)
    consent.grant(recorded_by=getattr(student, 'user', None),
                  policy_version=version, policy_text=text)
    return consent


# ---------------------------------------------------------------------------
# A. Consent policy versioning
# ---------------------------------------------------------------------------

class TestConsentPolicyRegistry:

    def test_registry_is_append_only_and_has_current(self):
        versions = [v['version'] for v in POLICY_VERSIONS]
        assert len(versions) == len(set(versions))
        assert CURRENT_VERSION in versions
        assert get_policy(CURRENT_VERSION)['version'] == CURRENT_VERSION
        assert current_policy()['version'] == CURRENT_VERSION
        assert get_policy('does-not-exist') is None

    def test_grant_defaults_to_current_version_and_snapshots_text(
            self, student_fixture):
        consent = _consent(student_fixture)
        consent.refresh_from_db()
        assert consent.policy_version == CURRENT_VERSION
        assert consent.policy_text_snapshot == current_policy()['text']

    def test_legacy_grant_without_version_stays_valid_evidence(
            self, student_fixture):
        consent, _ = BiometricConsent.objects.get_or_create(
            student=student_fixture)
        consent.grant(recorded_by=student_fixture.user,
                      policy_version='1.0',
                      policy_text=get_policy('1.0')['text'])
        consent.refresh_from_db()
        assert consent.policy_version == '1.0'
        assert consent.policy_text_snapshot == get_policy('1.0')['text']

    def test_evidence_endpoint_returns_versioned_record(
            self, admin_client, student_fixture):
        _consent(student_fixture, version='1.0',
                 text=get_policy('1.0')['text'])
        r = admin_client.get(
            f'/api/v1/embeddings/consent/{student_fixture.id}/evidence/')
        assert r.status_code == 200
        assert r.data['state'] == 'granted'
        assert r.data['policy_version'] == '1.0'
        assert r.data['policy_text_snapshot'] == get_policy('1.0')['text']
        assert r.data['is_current_policy'] is False

    def test_evidence_endpoint_404_without_consent(
            self, admin_client, student_fixture):
        r = admin_client.get(
            f'/api/v1/embeddings/consent/{student_fixture.id}/evidence/')
        assert r.status_code == 404

    def test_evidence_endpoint_tenant_scoped(
            self, school_admin_client, other_student):
        r = school_admin_client.get(
            f'/api/v1/embeddings/consent/{other_student.id}/evidence/')
        assert r.status_code == 404

    def test_reconsent_needed_lists_stale_consents(
            self, admin_client, student_fixture):
        _consent(student_fixture, version='1.0',
                 text=get_policy('1.0')['text'])
        r = admin_client.get('/api/v1/embeddings/consent/reconsent-needed/')
        assert r.status_code == 200
        assert r.data['current_version'] == CURRENT_VERSION
        ids = [row['student_identifier'] for row in r.data['students']]
        assert 'STU001' in ids
        assert r.data['count'] >= 1

    def test_reconsent_needed_excludes_current_consents(
            self, admin_client, student_fixture):
        _consent(student_fixture)  # current version
        r = admin_client.get('/api/v1/embeddings/consent/reconsent-needed/')
        assert r.status_code == 200
        assert r.data['count'] == 0

    def test_stale_policy_version_rejected_with_409(
            self, student_client, student_fixture):
        r = student_client.post(
            '/api/v1/student/enrollment/consent/',
            {'accept': True, 'policy_version': '0.0'}, format='json')
        assert r.status_code == 409

    def test_self_consent_records_version_and_snapshot(
            self, student_client, student_fixture):
        r = student_client.post(
            '/api/v1/student/enrollment/consent/',
            {'accept': True, 'policy_version': CURRENT_VERSION}, format='json')
        assert r.status_code == 200
        assert r.data['consent_policy_version'] == CURRENT_VERSION
        consent = BiometricConsent.objects.get(student=student_fixture)
        assert consent.policy_version == CURRENT_VERSION
        assert consent.policy_text_snapshot == current_policy()['text']

    def test_status_reports_needs_reconsent_for_old_consent(
            self, student_client, student_fixture):
        _consent(student_fixture, version='1.0',
                 text=get_policy('1.0')['text'])
        r = student_client.get('/api/v1/student/enrollment/')
        assert r.status_code == 200
        assert r.data['needs_reconsent'] is True
        assert r.data['recorded_policy_version'] == '1.0'
        assert r.data['consent_policy_version'] == CURRENT_VERSION


# ---------------------------------------------------------------------------
# B. Deletion workflow + receipts
# ---------------------------------------------------------------------------

class TestDeletionWorkflow:

    def test_withdraw_consent_deletes_templates_and_issues_receipt(
            self, student_fixture):
        consent = _consent(student_fixture)
        _template(student_fixture)
        _template(student_fixture)
        student_fixture.embedding_trained = True
        student_fixture.save(update_fields=['embedding_trained'])

        consent.withdraw(recorded_by=student_fixture.user)

        consent.refresh_from_db()
        student_fixture.refresh_from_db()
        assert consent.state == 'withdrawn'
        assert consent.withdrawn_at is not None
        assert FaceEmbedding.objects.filter(student=student_fixture).count() == 0
        assert student_fixture.embedding_trained is False

        receipt = DataDeletionReceipt.objects.get(student=student_fixture)
        assert receipt.trigger == 'consent_withdrawn'
        assert receipt.deleted_embeddings == 2
        assert receipt.receipt_number.startswith('DEL-')
        assert receipt.student_identifier == 'STU001'

    def test_erase_student_data_removes_templates_photos_and_issues_receipt(
            self, student_fixture, settings, tmp_path):
        settings.MEDIA_ROOT = str(tmp_path)
        _consent(student_fixture)
        _template(student_fixture)
        StudentPhoto.objects.create(
            student=student_fixture, photo='photos/x.jpg',
            photo_source='manual_upload')
        student_fixture.embedding_trained = True
        student_fixture.save(update_fields=['embedding_trained'])

        result = erase_student_data(
            student=student_fixture, trigger='admin_delete',
            requested_by=student_fixture.user, note='test erase')

        assert result['deleted_embeddings'] == 1
        assert result['deleted_photos'] == 1
        assert result['receipt'] is not None
        student_fixture.refresh_from_db()
        assert student_fixture.embedding_trained is False
        assert FaceEmbedding.objects.filter(student=student_fixture).count() == 0
        assert StudentPhoto.objects.filter(student=student_fixture).count() == 0

        receipt = DataDeletionReceipt.objects.get(student=student_fixture)
        assert receipt.trigger == 'admin_delete'
        assert receipt.note == 'test erase'

    def test_admin_erase_endpoint(self, admin_client, student_fixture):
        _template(student_fixture)
        r = admin_client.post(
            f'/api/v1/embeddings/students/{student_fixture.id}/erase/',
            {'reason': 'student left'}, format='json')
        assert r.status_code == 200
        assert r.data['deleted_embeddings'] == 1
        assert r.data['receipt_number'].startswith('DEL-')
        assert FaceEmbedding.objects.filter(student=student_fixture).count() == 0
        assert DataDeletionReceipt.objects.filter(
            student=student_fixture, trigger='admin_delete').exists()

    def test_admin_erase_is_tenant_scoped(
            self, school_admin_client, other_student):
        _template(other_student)
        r = school_admin_client.post(
            f'/api/v1/embeddings/students/{other_student.id}/erase/',
            {}, format='json')
        assert r.status_code == 404
        assert FaceEmbedding.objects.filter(student=other_student).count() == 1

    def test_student_self_delete_withdraws_and_receipts(
            self, student_client, student_fixture):
        _consent(student_fixture)
        _template(student_fixture)
        r = student_client.post('/api/v1/student/data/delete/', {}, format='json')
        assert r.status_code == 200
        assert r.data['status'] == 'deleted'
        assert r.data['receipt_number'].startswith('DEL-')
        consent = BiometricConsent.objects.get(student=student_fixture)
        assert consent.state == 'withdrawn'
        assert FaceEmbedding.objects.filter(student=student_fixture).count() == 0

    def test_student_self_delete_without_consent_still_receipts(
            self, student_client, student_fixture):
        _template(student_fixture)
        r = student_client.post('/api/v1/student/data/delete/', {}, format='json')
        assert r.status_code == 200
        assert r.data['receipt_number'].startswith('DEL-')
        assert FaceEmbedding.objects.filter(student=student_fixture).count() == 0
        assert DataDeletionReceipt.objects.filter(
            student=student_fixture, trigger='student_request').exists()

    def test_receipt_list_and_detail_scoped_to_institution(
            self, admin_client, school_admin_client, student_fixture,
            other_student):
        issue_deletion_receipt(student=student_fixture, trigger='admin_delete')
        other_receipt = issue_deletion_receipt(
            student=other_student, trigger='admin_delete')

        r = school_admin_client.get('/api/v1/embeddings/deletion-receipts/')
        assert r.status_code == 200
        numbers = [x['receipt_number'] for x in r.data]
        assert len(numbers) == 1
        assert other_receipt.receipt_number not in numbers

        # Other institution's receipt cannot be fetched by number
        r2 = school_admin_client.get(
            f'/api/v1/embeddings/deletion-receipts/{other_receipt.receipt_number}/')
        assert r2.status_code == 404

        own = DataDeletionReceipt.objects.get(student=student_fixture)
        r3 = school_admin_client.get(
            f'/api/v1/embeddings/deletion-receipts/{own.receipt_number}/')
        assert r3.status_code == 200
        assert r3.data['receipt_number'] == own.receipt_number

    def test_deletion_is_audited(self, student_fixture):
        erase_student_data(student=student_fixture, trigger='admin_delete',
                           requested_by=student_fixture.user)
        assert SystemAuditLog.objects.filter(
            action='biometric_data_deleted').exists()

    def test_receipt_survives_student_profile_deletion(
            self, student_fixture):
        result = erase_student_data(student=student_fixture,
                                    trigger='retention_purge',
                                    delete_profile=True)
        receipt = result['receipt']
        receipt.refresh_from_db()
        assert receipt.student_id is None
        assert receipt.student_identifier == 'STU001'
        assert not Student.objects.filter(pk=student_fixture.pk).exists()


# ---------------------------------------------------------------------------
# C. Retention automation
# ---------------------------------------------------------------------------

class TestRetentionAutomation:

    def test_attendance_purge_deletes_only_records_older_than_window(
            self, institution, student_fixture, course_fixture,
            lecturer_fixture, classroom_fixture):
        settings_obj, _ = InstitutionSettings.objects.get_or_create(
            institution=institution)
        settings_obj.attendance_retention_days = 30
        settings_obj.save()

        old_session = AttendanceSession.objects.create(
            institution=institution, course=course_fixture,
            lecturer=lecturer_fixture, classroom=classroom_fixture,
            session_date=timezone.localdate() - timedelta(days=60),
            start_time=timezone.now(), status='completed', trigger_type='manual')
        recent_session = AttendanceSession.objects.create(
            institution=institution, course=course_fixture,
            lecturer=lecturer_fixture, classroom=classroom_fixture,
            session_date=timezone.localdate() - timedelta(days=5),
            start_time=timezone.now(), status='completed', trigger_type='manual')

        AttendanceRecord.objects.create(
            session=old_session, student=student_fixture,
            course=course_fixture, status='present')
        AttendanceRecord.objects.create(
            session=recent_session, student=student_fixture,
            course=course_fixture, status='present')

        result = purge_expired_attendance()
        assert result['deleted'] == 1
        assert AttendanceRecord.objects.filter(session=old_session).count() == 0
        assert AttendanceRecord.objects.filter(session=recent_session).count() == 1

    def test_attendance_retention_zero_keeps_everything(
            self, institution, student_fixture, course_fixture,
            lecturer_fixture, classroom_fixture):
        old_session = AttendanceSession.objects.create(
            institution=institution, course=course_fixture,
            lecturer=lecturer_fixture, classroom=classroom_fixture,
            session_date=timezone.localdate() - timedelta(days=900),
            start_time=timezone.now(), status='completed', trigger_type='manual')
        AttendanceRecord.objects.create(
            session=old_session, student=student_fixture,
            course=course_fixture, status='present')

        result = purge_expired_attendance()
        assert result['deleted'] == 0
        assert AttendanceRecord.objects.filter(session=old_session).count() == 1

    def test_inactive_student_purge_erases_after_window(
            self, institution, student_fixture):
        settings_obj, _ = InstitutionSettings.objects.get_or_create(
            institution=institution)
        settings_obj.student_data_retention_days = 30
        settings_obj.save()

        _consent(student_fixture)
        _template(student_fixture)
        student_fixture.is_active = False
        student_fixture.save(update_fields=['is_active'])
        Student.objects.filter(pk=student_fixture.pk).update(
            updated_at=timezone.now() - timedelta(days=90))

        result = purge_inactive_student_data()
        assert result['erased'] == 1
        assert len(result['receipts']) == 1
        assert not Student.objects.filter(pk=student_fixture.pk).exists()
        receipt = DataDeletionReceipt.objects.get(
            receipt_number=result['receipts'][0])
        assert receipt.trigger == 'retention_purge'

    def test_inactive_student_purge_skips_recent_or_active(
            self, institution, department, student_fixture):
        settings_obj, _ = InstitutionSettings.objects.get_or_create(
            institution=institution)
        settings_obj.student_data_retention_days = 30
        settings_obj.save()

        # Active student — never purged even if old.
        Student.objects.filter(pk=student_fixture.pk).update(
            updated_at=timezone.now() - timedelta(days=90))
        result = purge_inactive_student_data()
        assert result['erased'] == 0
        assert Student.objects.filter(pk=student_fixture.pk).exists()

        # Inactive but recently updated — not yet eligible.
        recent = Student.objects.create(
            institution=institution, student_id='STU002',
            first_name='Recent', last_name='Inactive', department=department,
            is_active=False)
        Student.objects.filter(pk=recent.pk).update(
            updated_at=timezone.now() - timedelta(days=1))
        result = purge_inactive_student_data()
        assert result['erased'] == 0
        assert Student.objects.filter(pk=recent.pk).exists()

    def test_inactive_student_purge_disabled_when_zero(
            self, institution, student_fixture):
        student_fixture.is_active = False
        student_fixture.save(update_fields=['is_active'])
        Student.objects.filter(pk=student_fixture.pk).update(
            updated_at=timezone.now() - timedelta(days=900))
        result = purge_inactive_student_data()
        assert result['erased'] == 0
        assert Student.objects.filter(pk=student_fixture.pk).exists()

    def test_retention_config_api_roundtrip(
            self, school_admin_client, institution):
        r = school_admin_client.get('/api/v1/embeddings/retention/')
        assert r.status_code == 200
        assert r.data['attendance_retention_days'] == 0

        r = school_admin_client.put(
            '/api/v1/embeddings/retention/',
            {'attendance_retention_days': 180,
             'student_data_retention_days': 365}, format='json')
        assert r.status_code == 200
        assert r.data['attendance_retention_days'] == 180
        assert r.data['student_data_retention_days'] == 365

        s = InstitutionSettings.objects.get(institution=institution)
        assert s.attendance_retention_days == 180
        assert s.student_data_retention_days == 365
        assert SystemAuditLog.objects.filter(
            action='retention_config_updated').exists()

    def test_retention_config_rejects_negative(
            self, school_admin_client):
        r = school_admin_client.put(
            '/api/v1/embeddings/retention/',
            {'attendance_retention_days': -5}, format='json')
        assert r.status_code == 400

    def test_retention_config_requires_admin(
            self, student_client):
        r = student_client.get('/api/v1/embeddings/retention/')
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# D. DPA acknowledgement
# ---------------------------------------------------------------------------

class TestDPA:

    def test_dpa_status_initially_unacknowledged(
            self, school_admin_client, institution):
        r = school_admin_client.get('/api/v1/embeddings/dpa/')
        assert r.status_code == 200
        assert r.data['version'] == DPA_VERSION
        assert r.data['acknowledged'] is False
        assert r.data['is_current'] is False
        assert r.data['clauses']

    def test_acknowledge_dpa(self, school_admin_client, institution,
                             school_admin_user):
        r = school_admin_client.post(
            '/api/v1/embeddings/dpa/acknowledge/',
            {'version': DPA_VERSION}, format='json')
        assert r.status_code == 200
        assert r.data['status'] == 'acknowledged'
        assert r.data['dpa_version'] == DPA_VERSION

        s = InstitutionSettings.objects.get(institution=institution)
        assert s.dpa_acknowledged is True
        assert s.dpa_acknowledged_by_id == school_admin_user.id
        assert s.dpa_version == DPA_VERSION
        assert SystemAuditLog.objects.filter(action='dpa_acknowledged').exists()

        r2 = school_admin_client.get('/api/v1/embeddings/dpa/')
        assert r2.data['acknowledged'] is True
        assert r2.data['is_current'] is True

    def test_acknowledge_with_wrong_version_returns_409(
            self, school_admin_client, institution):
        r = school_admin_client.post(
            '/api/v1/embeddings/dpa/acknowledge/',
            {'version': '9.9'}, format='json')
        assert r.status_code == 409
        s = InstitutionSettings.objects.get(institution=institution)
        assert s.dpa_acknowledged is False

    def test_dpa_acknowledge_requires_admin(self, student_client):
        r = student_client.post(
            '/api/v1/embeddings/dpa/acknowledge/',
            {'version': DPA_VERSION}, format='json')
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# E. Public policy documents (no auth)
# ---------------------------------------------------------------------------

class TestPublicPolicyDocuments:

    def test_public_consent_policy_no_auth(self, api):
        r = api.get('/api/v1/public/consent-policy/')
        assert r.status_code == 200
        assert r.data['current_version'] == CURRENT_VERSION
        assert len(r.data['versions']) == len(POLICY_VERSIONS)

    def test_public_consent_policy_specific_version(self, api):
        r = api.get('/api/v1/public/consent-policy/?version=1.0')
        assert r.status_code == 200
        assert r.data['version'] == '1.0'
        assert r.data['is_current'] is False
        assert r.data['text']

    def test_public_consent_policy_unknown_version_404(self, api):
        r = api.get('/api/v1/public/consent-policy/?version=0.0')
        assert r.status_code == 404

    def test_public_dpa_no_auth(self, api):
        r = api.get('/api/v1/public/dpa/')
        assert r.status_code == 200
        assert r.data['version'] == DPA_VERSION
        assert r.data['summary']
        assert r.data['clauses']

    def test_admin_consent_policy_endpoint(self, school_admin_client):
        r = school_admin_client.get('/api/v1/embeddings/consent-policy/')
        assert r.status_code == 200
        assert r.data['current_version'] == CURRENT_VERSION

    def test_consent_policy_list_requires_admin(self, student_client):
        r = student_client.get('/api/v1/embeddings/consent-policy/')
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# F. Student data export JSON
# ---------------------------------------------------------------------------

class TestStudentDataExport:

    def test_export_contains_profile_consent_attendance(
            self, student_client, student_fixture, session_fixture,
            course_fixture):
        _consent(student_fixture)
        _template(student_fixture)
        AttendanceRecord.objects.create(
            session=session_fixture, student=student_fixture,
            course=course_fixture, status='present',
            attendance_percentage=92.5)

        r = student_client.get('/api/v1/student/data/export/')
        assert r.status_code == 200
        data = r.data
        assert data['student']['student_id'] == 'STU001'
        assert data['student']['full_name'] == student_fixture.full_name
        assert data['biometric']['consent_state'] == 'granted'
        assert data['biometric']['consent_policy_version'] == CURRENT_VERSION
        assert data['biometric']['has_face_template'] is True
        assert data['biometric']['template_count'] == 1
        assert len(data['attendance']) == 1
        assert data['attendance'][0]['course_code'] == 'CS101'
        assert data['attendance'][0]['status'] == 'present'
        assert 'exported_at' in data

    def test_export_never_includes_template_bytes(
            self, student_client, student_fixture):
        _consent(student_fixture)
        template = _template(student_fixture)
        r = student_client.get('/api/v1/student/data/export/')
        assert r.status_code == 200
        body = str(r.data)
        assert 'embedding_encrypted' not in body
        assert 'embedding_vector' not in body
        assert 'get_vector' not in body
        # The encrypted blob itself must not appear anywhere in the payload.
        raw = template.embedding_encrypted
        if raw is not None:
            assert repr(bytes(raw)) not in body
            assert bytes(raw).hex() not in body.lower()
        # Template bytes are not exposed as a field; only booleans/counts.
        assert r.data['biometric']['has_face_template'] is True
        assert r.data['biometric']['template_count'] == 1
        assert 'embedding_encrypted' not in r.data['biometric']

    def test_export_includes_deletion_receipts(
            self, student_client, student_fixture):
        issue_deletion_receipt(student=student_fixture, trigger='admin_delete',
                               deleted_embeddings=1)
        r = student_client.get('/api/v1/student/data/export/')
        assert r.status_code == 200
        assert len(r.data['deletion_receipts']) == 1
        assert r.data['deletion_receipts'][0]['trigger'] == 'admin_delete'

    def test_export_requires_student(self, api, lecturer_fixture):
        api.force_authenticate(user=lecturer_fixture)
        r = api.get('/api/v1/student/data/export/')
        assert r.status_code == 403

    def test_export_unauthenticated_denied(self, api):
        r = api.get('/api/v1/student/data/export/')
        assert r.status_code in (401, 403)

    def test_export_only_contains_own_data(
            self, student_client, student_fixture, institution, department):
        other = Student.objects.create(
            institution=institution, student_id='STU002',
            first_name='Other', last_name='Person', department=department)
        _consent(other)
        r = student_client.get('/api/v1/student/data/export/')
        assert r.status_code == 200
        assert r.data['student']['student_id'] == 'STU001'
        assert 'STU002' not in str(r.data)
