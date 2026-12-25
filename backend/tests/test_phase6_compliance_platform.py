"""
Phase 6 Backend Tests — /compliance & /platform (Compliance, Receipts, Exports & Platform Super Admin).

Covers:
  1. Consent & Evidence (list, search/filter, detail, grant/withdraw, tenant isolation)
  2. Two-step Biometric Erasure (preview, dry_run/confirm guards, anonymized historical totals
     preserved on AttendanceRecord & DataDeletionReceipt even on delete_profile=True, blob export)
  3. Recharts Reports, Eligibility Drill-downs & Authenticated CSV Blob Exports (tenant/dept scoping,
     technical_operator 403 preserved)
  4. Audit Logs & HMAC/Ed25519 Session Receipts (canonical JSON SHA-256 hash, Ed25519 + HMAC-SHA256
     sign/verify, supersedes_receipt_id chain verification, tamper detection, blob exports)
  5. /platform Super Admin Console (IsPlatformAdmin guard, approval queue, hashed invite codes
     create/list-no-hash/revoke, global health, dead-letter webhook monitor retry/resolve +
     credential redaction, explicit audited institution status, zero silent impersonation)
"""
from datetime import timedelta

import numpy as np
import pytest
from django.urls import get_resolver
from django.utils import timezone
from rest_framework.test import APIClient

from apps.attendance.models import AttendancePolicy, AttendanceRecord
from apps.audit.models import SessionReceipt, SystemAuditLog
from apps.audit.receipts import SessionReceiptService
from apps.courses.models import Course, CourseRegistration
from apps.embeddings.consent_policy import CURRENT_VERSION, get_policy
from apps.embeddings.deletion import anonymized_student_label, erase_student_data
from apps.embeddings.models import BiometricConsent, DataDeletionReceipt, FaceEmbedding
from apps.embeddings.dpa import DPA_VERSION
from apps.institutions.models import (
    Department,
    Faculty,
    Institution,
    InstitutionApplication,
    InstitutionMembership,
    ProofCode,
)
from apps.integration.dead_letter import record_dead_letter_webhook, sanitize_headers
from apps.integration.models import DeadLetterWebhook
from apps.sessions.models import AttendanceSession, Classroom
from apps.students.models import Student, StudentPhoto
from apps.users.models import User


def _vec():
    v = np.zeros(512, dtype=np.float32)
    v[0] = 1.0
    return v


def _add_embedding(student):
    emb = FaceEmbedding(
        student=student,
        photo_count=1,
        is_active=True,
        trained_at=timezone.now(),
        embedding_model='buffalo_l',
    )
    emb.set_vector(_vec())
    emb.save()
    student.embedding_trained = True
    student.save(update_fields=['embedding_trained'])
    return emb


@pytest.fixture
def p6_env(db):
    inst_a = Institution.objects.create(name='Alpha University', code='ALPHAU', status='active')
    inst_b = Institution.objects.create(name='Beta College', code='BETAC', status='active')
    fac_a = Faculty.objects.create(institution=inst_a, name='Engineering')
    dept_cs = Department.objects.create(institution=inst_a, faculty=fac_a, name='Computer Science')
    dept_ee = Department.objects.create(institution=inst_a, faculty=fac_a, name='Electrical Eng')

    fac_b = Faculty.objects.create(institution=inst_b, name='Arts')
    dept_b = Department.objects.create(institution=inst_b, faculty=fac_b, name='History')

    super_admin = User.objects.create_user(
        email='super@p6.test', username='p6super', password='Pass1234!',
        role='super_admin',
    )
    school_admin_a = User.objects.create_user(
        email='sadmin@alpha.edu', username='sadmin_a', password='Pass1234!',
        role='school_admin', institution=inst_a,
    )
    InstitutionMembership.objects.create(
        user=school_admin_a, institution=inst_a, role='school_admin', is_default=True,
    )
    dept_admin_a = User.objects.create_user(
        email='dadmin@alpha.edu', username='dadmin_a', password='Pass1234!',
        role='department_admin', institution=inst_a,
    )
    InstitutionMembership.objects.create(
        user=dept_admin_a, institution=inst_a, role='department_admin',
        department=dept_cs, is_default=True,
    )
    tech_op_a = User.objects.create_user(
        email='tech@alpha.edu', username='tech_a', password='Pass1234!',
        role='technical_operator', institution=inst_a,
    )
    InstitutionMembership.objects.create(
        user=tech_op_a, institution=inst_a, role='technical_operator', is_default=True,
    )
    school_admin_b = User.objects.create_user(
        email='sadmin@beta.edu', username='sadmin_b', password='Pass1234!',
        role='school_admin', institution=inst_b,
    )
    InstitutionMembership.objects.create(
        user=school_admin_b, institution=inst_b, role='school_admin', is_default=True,
    )

    cs101 = Course.objects.create(
        institution=inst_a, department=dept_cs, course_code='CS101', course_title='Algorithms', credits=3,
    )
    ee201 = Course.objects.create(
        institution=inst_a, department=dept_ee, course_code='EE201', course_title='Circuits', credits=3,
    )
    hs101 = Course.objects.create(
        institution=inst_b, department=dept_b, course_code='HS101', course_title='World History', credits=3,
    )

    AttendancePolicy.objects.create(institution=inst_a, min_eligibility_percent=75.0, min_presence_ratio=0.75)

    s1 = Student.objects.create(
        institution=inst_a, department=dept_cs, student_id='ALP001',
        first_name='Alice', last_name='Nkomo', email='alice@alpha.edu',
    )
    s2 = Student.objects.create(
        institution=inst_a, department=dept_cs, student_id='ALP002',
        first_name='Blaise', last_name='Tabi', email='blaise@alpha.edu',
    )
    s_other = Student.objects.create(
        institution=inst_b, department=dept_b, student_id='BET001',
        first_name='Clara', last_name='Beta', email='clara@beta.edu',
    )

    CourseRegistration.objects.create(institution=inst_a, student=s1, course=cs101, semester='S1', academic_year='2025/26')
    CourseRegistration.objects.create(institution=inst_a, student=s2, course=cs101, semester='S1', academic_year='2025/26')

    room = Classroom.objects.create(institution=inst_a, code='A101', name='Hall A', capacity=60)
    sess = AttendanceSession.objects.create(
        institution=inst_a, course=cs101, lecturer=school_admin_a, classroom=room,
        session_date=timezone.localdate() - timedelta(days=2),
        start_time=timezone.now() - timedelta(days=2),
        end_time=timezone.now() - timedelta(days=2) + timedelta(hours=1),
        status='finalized', trigger_type='manual', total_registered=2,
    )
    AttendanceRecord.objects.create(
        session=sess, student=s1, course=cs101, status='present',
        attended_seconds=3400.0, eligible_seconds=3600.0, attendance_percentage=95.0,
    )
    AttendanceRecord.objects.create(
        session=sess, student=s2, course=cs101, status='absent',
        attended_seconds=900.0, eligible_seconds=3600.0, attendance_percentage=25.0,
    )

    return {
        'inst_a': inst_a, 'inst_b': inst_b,
        'dept_cs': dept_cs, 'dept_ee': dept_ee, 'dept_b': dept_b,
        'cs101': cs101, 'ee201': ee201, 'hs101': hs101,
        'super_admin': super_admin, 'school_admin_a': school_admin_a,
        'dept_admin_a': dept_admin_a, 'tech_op_a': tech_op_a, 'school_admin_b': school_admin_b,
        's1': s1, 's2': s2, 's_other': s_other, 'room': room, 'sess': sess,
    }


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


# ── 1. Consent & Evidence ──────────────────────────────────────────────────

@pytest.mark.django_db
class TestConsentAndEvidence:

    def test_consent_list_filters_grant_withdraw_and_evidence_scoped(self, p6_env):
        c = _client(p6_env['school_admin_a'])
        s1, s2 = p6_env['s1'], p6_env['s2']

        # Grant s1 against old policy 1.0 -> needs_reconsent
        BiometricConsent.objects.get_or_create(student=s1)
        BiometricConsent.objects.get(student=s1).grant(
            recorded_by=p6_env['school_admin_a'],
            policy_version='1.0',
            policy_text=get_policy('1.0')['text'],
        )
        _add_embedding(s1)
        _add_embedding(s2)

        r = c.get('/api/v1/embeddings/consent/')
        assert r.status_code == 200
        data = r.json()['data']
        assert data['current_policy_version'] == CURRENT_VERSION
        assert data['summary']['total_students'] == 2
        assert data['summary']['granted'] == 1
        assert data['summary']['pending'] == 1
        assert data['summary']['needs_reconsent'] == 1
        assert data['summary']['with_templates'] == 2

        # Filter by search & state
        r2 = c.get('/api/v1/embeddings/consent/?search=ALP001&state=granted')
        assert r2.status_code == 200
        assert r2.json()['data']['count'] == 1
        assert r2.json()['data']['results'][0]['student_identifier'] == 'ALP001'

        # Grant s2 via POST /embeddings/consent/<id>/
        rg = c.post(f'/api/v1/embeddings/consent/{s2.id}/', {'action': 'grant'}, format='json')
        assert rg.status_code == 200
        assert rg.json()['data']['policy_version'] == CURRENT_VERSION

        # Inspect evidence
        re = c.get(f'/api/v1/embeddings/consent/{s2.id}/evidence/')
        assert re.status_code == 200
        assert re.json()['data']['state'] == 'granted'
        assert re.json()['data']['policy_text_snapshot'] == get_policy(CURRENT_VERSION)['text']

        # Withdraw s2 -> templates deleted + receipt number returned
        rw = c.post(f'/api/v1/embeddings/consent/{s2.id}/', {'action': 'withdraw'}, format='json')
        assert rw.status_code == 200
        assert rw.json()['data']['consent_state'] == 'withdrawn'
        assert rw.json()['data']['receipt_number'].startswith('DEL-')
        assert FaceEmbedding.objects.filter(student=s2).count() == 0

        # Cross-tenant student blocked with 404
        rb = _client(p6_env['school_admin_b'])
        assert rb.get(f'/api/v1/embeddings/consent/{s1.id}/').status_code == 404
        assert rb.get(f'/api/v1/embeddings/consent/{s1.id}/evidence/').status_code == 404


# ── 2. Two-Step Biometric Erasure + Anonymized Historical Totals ───────────

@pytest.mark.django_db
class TestTwoStepBiometricErasureAndAnonymizedTotals:

    def test_two_step_erasure_preview_guards_preserves_anonymized_totals(self, p6_env):
        c = _client(p6_env['school_admin_a'])
        s1 = p6_env['s1']
        _add_embedding(s1)
        StudentPhoto.objects.create(student=s1, photo='photos/alice.jpg', photo_source='manual_upload')

        # Step 1: Preview does NOT mutate DB
        prev = c.get(f'/api/v1/embeddings/students/{s1.id}/erase-preview/')
        assert prev.status_code == 200
        pdata = prev.json()['data']
        assert pdata['embeddings_count'] == 1
        assert pdata['photos_count'] == 1
        assert pdata['will_preserve_anonymized_totals'] is True
        assert pdata['historical_totals_to_preserve']['total_records'] == 1
        assert FaceEmbedding.objects.filter(student=s1).count() == 1

        # dry_run=True on POST returns preview without deleting
        dry = c.post(f'/api/v1/embeddings/students/{s1.id}/erase/', {'dry_run': True}, format='json')
        assert dry.status_code == 200
        assert dry.json()['data']['dry_run'] is True
        assert FaceEmbedding.objects.filter(student=s1).count() == 1

        # confirm=False refuses deletion with 400
        refused = c.post(f'/api/v1/embeddings/students/{s1.id}/erase/', {'confirm': False}, format='json')
        assert refused.status_code == 400
        assert FaceEmbedding.objects.filter(student=s1).count() == 1

        # Wrong confirmation_text refuses deletion with 400
        bad_txt = c.post(
            f'/api/v1/embeddings/students/{s1.id}/erase/',
            {'confirm': True, 'confirmation_text': 'WRONG-ID'},
            format='json',
        )
        assert bad_txt.status_code == 400
        assert FaceEmbedding.objects.filter(student=s1).count() == 1

        # Step 2: Confirmed erasure with delete_profile=True -> preserves anonymized historical totals!
        erased = c.post(
            f'/api/v1/embeddings/students/{s1.id}/erase/',
            {
                'confirm': True,
                'confirmation_text': s1.student_id,
                'reason': 'GDPR student erasure request',
                'delete_profile': True,
            },
            format='json',
        )
        assert erased.status_code == 200
        edata = erased.json()['data']
        assert edata['deleted_embeddings'] == 1
        assert edata['deleted_photos'] == 1
        assert edata['profile_deleted'] is True
        assert edata['anonymized_historical_totals']['total_records'] == 1
        assert edata['anonymized_historical_totals']['present_count'] == 1
        assert edata['anonymized_historical_totals']['records_anonymized'] == 1
        assert edata['receipt_number'].startswith('DEL-')

        # Profile deleted, templates gone, BUT anonymized AttendanceRecord SURVIVED!
        assert not Student.objects.filter(pk=s1.pk).exists()
        assert FaceEmbedding.objects.filter(student_id=s1.pk).count() == 0
        anon_rec = AttendanceRecord.objects.get(session=p6_env['sess'], is_anonymized=True)
        assert anon_rec.student is None
        assert anon_rec.is_anonymized is True
        assert anon_rec.anonymized_label == anonymized_student_label(s1)
        assert anon_rec.first_seen_at is None
        assert anon_rec.attendance_percentage == 95.0

        # Deletion receipt stores anonymized_historical_totals
        rcpt = DataDeletionReceipt.objects.get(receipt_number=edata['receipt_number'])
        assert rcpt.student is None
        assert rcpt.student_identifier == 'ALP001'
        assert rcpt.anonymized_historical_totals['total_records'] == 1
        assert rcpt.anonymized_historical_totals['records_preserved'] == 1

        # Institution analytics STILL reflects preserved anonymized historical totals!
        analytics = c.get('/api/v1/reporting/analytics/').json()['data']
        assert analytics['total_attendance_records'] == 2
        assert analytics['anonymized_historical_records'] == 1
        assert analytics['deletion_receipts_count'] == 1

        # Authenticated JSON blob export of deletion receipt
        exp = c.get(f'/api/v1/embeddings/deletion-receipts/{rcpt.receipt_number}/export/')
        assert exp.status_code == 200
        assert exp['Content-Disposition'] == f'attachment; filename="{rcpt.receipt_number}.json"'
        assert exp['Content-Type'].startswith('application/json')
        assert b'anonymized_historical_totals' in exp.content


# ── 3. Recharts Reports, Eligibility Drill-Downs & Blob Exports ────────────

@pytest.mark.django_db
class TestReportsDrilldownsAndBlobExports:

    def test_overview_dept_scoping_tech_op_blocked_and_csv_blob_export(self, p6_env):
        sa = _client(p6_env['school_admin_a'])
        da = _client(p6_env['dept_admin_a'])
        tech = _client(p6_env['tech_op_a'])

        # School admin gets full Recharts overview
        r = sa.get('/api/v1/reporting/overview/')
        assert r.status_code == 200
        ov = r.json()['data']
        assert ov['kpis']['total_students'] == 2
        assert ov['kpis']['total_eligible'] == 1   # s1 95% >= 75%
        assert ov['kpis']['total_ineligible'] == 1 # s2 25% < 75%
        assert len(ov['courses']) == 2
        assert len(ov['departments']) == 2
        assert len(ov['trend']) == 1

        # Department admin sees ONLY Computer Science (1 dept, 1 course, 2 CS students)
        rd = da.get('/api/v1/reporting/overview/')
        assert rd.status_code == 200
        ov_d = rd.json()['data']
        assert ov_d['kpis']['total_departments'] == 1
        assert ov_d['kpis']['total_courses'] == 1
        assert ov_d['courses'][0]['course_code'] == 'CS101'
        # Other department course & department return 404 for dept_admin
        assert da.get(f"/api/v1/reporting/courses/{p6_env['ee201'].id}/eligibility/").status_code == 404
        assert da.get(f"/api/v1/reporting/departments/{p6_env['dept_ee'].id}/").status_code == 404

        # technical_operator strictly blocked (403) from reporting overview & export!
        assert tech.get('/api/v1/reporting/overview/').status_code == 403
        assert tech.get('/api/v1/reporting/export/summary/').status_code == 403
        assert tech.get('/api/v1/reporting/analytics/').status_code == 403

        # Authenticated CSV blob exports (summary + per-course)
        csv_sum = sa.get('/api/v1/reporting/export/summary/')
        assert csv_sum.status_code == 200
        assert csv_sum['Content-Type'].startswith('text/csv')
        assert 'attachment; filename="ALPHAU_eligibility_summary.csv"' in csv_sum['Content-Disposition']
        assert b'CS101' in csv_sum.content

        csv_crs = sa.get(f"/api/v1/reporting/courses/{p6_env['cs101'].id}/export/")
        assert csv_crs.status_code == 200
        assert 'attachment; filename="CS101_attendance.csv"' in csv_crs['Content-Disposition']
        assert b'ALP001' in csv_crs.content


# ── 4. Audit Logs & HMAC/Ed25519 Session Receipts ───────────────────────────

@pytest.mark.django_db
class TestAuditLogsAndHmacEd25519Receipts:

    def test_ed25519_and_hmac_receipts_canonical_hash_lineage_tamper_and_exports(self, p6_env):
        sa = _client(p6_env['school_admin_a'])
        sb = _client(p6_env['school_admin_b'])
        sess = p6_env['sess']

        # Issue v1 Ed25519 receipt
        r1 = SessionReceiptService.issue_receipt(
            sess, receipt_type='session_finalization', issued_by=p6_env['school_admin_a'],
            reason='Initial finalized attendance',
        )
        assert r1.version == 1
        assert r1.signature_algorithm == 'Ed25519'
        assert r1.signing_key_id.startswith('ed25519:')
        assert 'BEGIN PUBLIC KEY' in r1.public_key_pem
        v1 = SessionReceiptService.verify_receipt(r1)
        assert v1['verified'] is True
        assert v1['hash_valid'] is True
        assert v1['signature_valid'] is True

        # Issue v2 Ed25519 override revision superseding v1
        r2 = SessionReceiptService.issue_receipt(
            sess, receipt_type='override_revision', issued_by=p6_env['school_admin_a'],
            reason='Manual override verified', algorithm='HMAC-SHA256',
        )
        assert r2.version == 2
        assert r2.signature_algorithm == 'HMAC-SHA256'
        assert r2.supersedes_receipt_id == r1.id
        assert r2.canonical_payload['supersedes_receipt_id'] == str(r1.id)
        r1.refresh_from_db()
        assert r1.is_current is False
        assert r2.is_current is True

        # Full chain verification verifies BOTH Ed25519 v1 and HMAC-SHA256 v2!
        chain = SessionReceiptService.verify_chain(r2)
        assert chain['verified'] is True
        assert chain['chain_valid'] is True
        assert chain['chain_length'] == 2
        assert len(chain['lineage']) == 2

        # Compliance receipt list, detail, verify, and JSON blob export
        lst = sa.get('/api/v1/admin-monitor/session-receipts/')
        assert lst.status_code == 200
        ldata = lst.json()['data']
        assert ldata['count'] == 2
        assert ldata['summary']['ed25519_count'] == 1
        assert ldata['summary']['hmac_count'] == 1
        assert ldata['summary']['override_revisions'] == 1

        det = sa.get(f'/api/v1/admin-monitor/session-receipts/{r2.id}/')
        assert det.status_code == 200
        ddata = det.json()['data']
        assert ddata['supersedes_receipt_id'] == str(r1.id)
        assert ddata['verification']['verified'] is True
        assert ddata['chain']['chain_valid'] is True

        ver = sa.post(f'/api/v1/admin-monitor/session-receipts/{r2.id}/verify/')
        assert ver.status_code == 200
        assert ver.json()['data']['verification']['verified'] is True
        assert SystemAuditLog.objects.filter(action='SESSION_RECEIPT_VERIFIED', resource_id=str(r2.id)).exists()

        # Authenticated JSON blob export
        exp = sa.get(f'/api/v1/admin-monitor/session-receipts/{r2.id}/export/')
        assert exp.status_code == 200
        assert exp['Content-Disposition'] == f'attachment; filename="{r2.receipt_number}.json"'
        assert b'supersedes_receipt_id' in exp.content

        # Cross-tenant receipt access blocked with 404
        assert sb.get(f'/api/v1/admin-monitor/session-receipts/{r1.id}/').status_code == 404
        assert sb.post(f'/api/v1/admin-monitor/session-receipts/{r1.id}/verify/').status_code == 404

        # Tampering with canonical_payload breaks hash & signature verification
        r1.canonical_payload = {**r1.canonical_payload, 'reason': 'TAMPERED'}
        r1.save(update_fields=['canonical_payload'])
        assert SessionReceiptService.verify_receipt(r1)['verified'] is False
        assert SessionReceiptService.verify_receipt(r1)['hash_valid'] is False

        # Audit logs filter & authenticated CSV blob export
        aud_exp = sa.get('/api/v1/admin-monitor/audit-logs/export/')
        assert aud_exp.status_code == 200
        assert aud_exp['Content-Type'].startswith('text/csv')
        assert b'SESSION_RECEIPT_VERIFIED' in aud_exp.content


# ── 5. /platform Super Admin Console ───────────────────────────────────────

@pytest.mark.django_db
class TestPlatformSuperAdminConsole:

    def test_platform_rbac_approval_hashed_codes_health_dead_letter_and_no_impersonation(self, p6_env):
        sup = _client(p6_env['super_admin'])
        sa = _client(p6_env['school_admin_a'])
        sb = _client(p6_env['school_admin_b'])
        tech = _client(p6_env['tech_op_a'])

        # Strictly super_admin ONLY on /platform/* (403 for school_admin, tech_op)
        for non_super in (sa, sb, tech):
            assert non_super.get('/api/v1/platform/health/').status_code == 403
            assert non_super.get('/api/v1/platform/dead-letter/').status_code == 403
            assert non_super.get('/api/v1/platform/audit-summary/').status_code == 403

        # Global health + explicit no silent impersonation
        h = sup.get('/api/v1/platform/health/')
        assert h.status_code == 200
        hdata = h.json()['data']
        assert hdata['impersonation_enabled'] is False
        assert hdata['services']['database']['vendor'] in ('sqlite', 'postgresql')
        assert hdata['metrics']['institutions_total'] == Institution.objects.count()
        assert hdata['metrics']['institutions_total'] >= 2

        # No silent impersonation route exists anywhere in URLconf
        def _walk(patterns, prefix=''):
            for p in patterns:
                if hasattr(p, 'url_patterns'):
                    yield from _walk(p.url_patterns, prefix + str(p.pattern))
                else:
                    yield prefix + str(p.pattern)
        all_paths = list(_walk(get_resolver().url_patterns))
        assert not any('impersonat' in path.lower() for path in all_paths)

        # Institution approval queue
        inst_c = Institution.objects.create(
            name='Gamma Tech', code='GAMMA', status='proof_verified',
            contact_email='admin@gamma.edu',
        )
        app_c = InstitutionApplication.objects.create(
            institution=inst_c, applicant_email='admin@gamma.edu', applicant_name='Dr. Gamma',
            status=InstitutionApplication.Status.PROOF_VERIFIED,
            proof_method=InstitutionApplication.ProofMethod.EMAIL_DOMAIN,
        )
        apps = sup.get('/api/v1/register/applications/')
        assert apps.status_code == 200
        assert apps.json()['data']['summary']['pending'] >= 1
        appr = sup.post(f'/api/v1/register/applications/{app_c.id}/approve/')
        assert appr.status_code == 200
        assert appr.json()['data']['status'] == 'approved'

        # Hashed invite-code manager: create returns raw ONCE, list NEVER returns code/code_hash, revoke works
        created = sup.post('/api/v1/register/proof-codes/', {
            'label': 'Pilot Invite', 'institution_hint': 'Gamma', 'expires_hours': 48, 'max_uses': 1,
        }, format='json')
        assert created.status_code == 201
        cdata = created.json()['data']
        raw_code = cdata['code']
        assert raw_code
        code_id = cdata['id']

        listed = sup.get('/api/v1/register/proof-codes/')
        assert listed.status_code == 200
        first_item = listed.json()['data']['results'][0]
        assert 'code' not in first_item
        assert 'code_hash' not in first_item
        assert raw_code not in str(listed.json())

        revoked = sup.post(f'/api/v1/register/proof-codes/{code_id}/revoke/')
        assert revoked.status_code == 200
        assert revoked.json()['data']['is_valid'] is False
        assert ProofCode.objects.get(pk=code_id).revoked_at is not None

        # Institution explicit status update (requires reason + audited)
        bad_st = sup.post(
            f"/api/v1/platform/institutions/{p6_env['inst_a'].id}/status/",
            {'status': 'suspended', 'reason': 'no'},
            format='json',
        )
        assert bad_st.status_code == 400
        ok_st = sup.post(
            f"/api/v1/platform/institutions/{p6_env['inst_a'].id}/status/",
            {'status': 'suspended', 'reason': 'Compliance billing review hold'},
            format='json',
        )
        assert ok_st.status_code == 200
        assert ok_st.json()['data']['status'] == 'suspended'
        assert SystemAuditLog.objects.filter(action='INSTITUTION_STATUS_UPDATED', resource_id=str(p6_env['inst_a'].id)).exists()

        # Dead-letter webhook monitor: header redaction, list, retry, resolve + tenant scoping
        assert sanitize_headers({'Authorization': 'Bearer secret', 'X-Api-Key': 'k', 'X-Request-Id': 'req-1'}) == {
            'Authorization': '[REDACTED]', 'X-Api-Key': '[REDACTED]', 'X-Request-Id': 'req-1',
        }
        dl1 = record_dead_letter_webhook(
            institution=p6_env['inst_a'],
            source_type='webhook',
            endpoint='https://sms.alpha.edu/hooks/attendance',
            event_type='session.finalized',
            payload={'session_id': str(p6_env['sess'].id)},
            headers={'Authorization': 'Bearer super-secret-token', 'X-Event-Id': 'evt-9'},
            error_message='HTTP 503 Service Unavailable',
            response_code=503,
        )
        dl2 = record_dead_letter_webhook(
            institution=p6_env['inst_b'],
            source_type='attendance_push',
            endpoint='https://sms.beta.edu/push',
            event_type='attendance.push',
            error_message='Connection timed out',
            response_code=504,
        )
        assert dl1.headers_meta['Authorization'] == '[REDACTED]'
        assert 'super-secret-token' not in str(dl1.headers_meta)

        # Platform admin sees ALL tenants' dead letters
        dl_all = sup.get('/api/v1/platform/dead-letter/')
        assert dl_all.status_code == 200
        assert dl_all.json()['data']['count'] == 2
        assert dl_all.json()['data']['summary']['dead_letter'] == 2
        assert dl_all.json()['data']['summary']['affected_institutions'] == 2

        # Institution admin sees ONLY their own tenant's dead letters
        dl_a = sa.get('/api/v1/admin-monitor/dead-letter/')
        assert dl_a.status_code == 200
        assert dl_a.json()['data']['count'] == 1
        assert dl_a.json()['data']['results'][0]['id'] == str(dl1.id)

        # Retry & resolve dead-letter entry (audited)
        ret = sup.post(f'/api/v1/platform/dead-letter/{dl1.id}/retry/')
        assert ret.status_code == 200
        assert ret.json()['data']['dead_letter']['attempt_count'] == 2

        resv = sup.post(
            f'/api/v1/platform/dead-letter/{dl1.id}/resolve/',
            {'resolution_note': 'Fixed upstream SMS endpoint and replayed'},
            format='json',
        )
        assert resv.status_code == 200
        assert resv.json()['data']['dead_letter']['status'] == 'resolved'
        assert SystemAuditLog.objects.filter(action='DEAD_LETTER_RESOLVED', resource_id=str(dl1.id)).exists()

        # Platform audit summary confirms zero impersonation
        asum = sup.get('/api/v1/platform/audit-summary/')
        assert asum.status_code == 200
        assert asum.json()['data']['impersonation_enabled'] is False
        assert asum.json()['data']['count'] >= 3
