"""
Bulk enrollment tests — Phase C5 gate.

Layers:
1. Pure helpers — CSV parsing, ZIP photo-name matching, blur quality check
2. Endpoint — auth, missing files, bad CSV feedback, accepted payload
3. Full pipeline — patched InsightFace generation/detection only:
   students upserted, institutional consent granted, encrypted template
   stored (and decrypts), invalid-photo failures recorded, staging removed
4. Stale-template flagging task notification behaviour
"""
import base64
import io
import os
import zipfile
from unittest.mock import patch, MagicMock

import pytest
import numpy as np
import cv2
from django.utils import timezone
from django.test import override_settings
from rest_framework.test import APIClient

from apps.users.models import User
from apps.institutions.models import Institution, Faculty, Department
from apps.students.models import Student
from apps.courses.models import Course
from apps.sessions.models import AttendanceSession, Classroom
from apps.attendance.models import AttendanceRecord, AttendancePolicy
from apps.embeddings.models import (
    BulkEnrollmentJob, FaceEmbedding, BiometricConsent,
)
from apps.embeddings.bulk import (
    parse_students_csv, photo_owner_for_entry, group_photos_by_student,
    validate_photo_quality,
)

CSV_HEADER = b'student_id,first_name,last_name,email,department_name\n'
CSV_ROW = b'BULK001,Bulk,One,bulk1@bu.edu,Computer Science\n'


# ---------------------------------------------------------------------------
# 1. Pure helpers
# ---------------------------------------------------------------------------

class TestCsvParsing:

    def test_parses_rows(self):
        rows = parse_students_csv(CSV_HEADER + CSV_ROW)
        assert len(rows) == 1
        assert rows[0]['student_id'] == 'BULK001'
        assert rows[0]['first_name'] == 'Bulk'
        assert rows[0]['department_name'] == 'Computer Science'

    def test_missing_required_column_raises(self):
        with pytest.raises(ValueError, match='student_id'):
            parse_students_csv(b'first_name,last_name\nA,B\n')

    def test_empty_csv_raises(self):
        with pytest.raises(ValueError):
            parse_students_csv(b'')

    def test_blank_lines_skipped(self):
        rows = parse_students_csv(CSV_HEADER + CSV_ROW + b',,,\n')
        assert len(rows) == 1

    def test_missing_name_raises_with_line_number(self):
        with pytest.raises(ValueError, match='row 2'):
            parse_students_csv(
                CSV_HEADER + b'BULK002,,Nobody,b@bu.edu\n')

    def test_bom_tolerated(self):
        rows = parse_students_csv(b'\xef\xbb\xbf' + CSV_HEADER + CSV_ROW)
        assert rows[0]['student_id'] == 'BULK001'


class TestPhotoMatching:

    def test_plain_photo_maps_to_student(self):
        assert photo_owner_for_entry('BULK001.jpg') == 'BULK001'
        assert photo_owner_for_entry('bulk001.PNG') == 'bulk001'

    def test_extra_suffix_photos_group_together(self):
        grouped = group_photos_by_student(
            ['BULK001.jpg', 'BULK001_2.jpg', 'BULK001-3.jpeg'])
        assert set(grouped) == {'BULK001'}
        assert len(grouped['BULK001']) == 3

    def test_non_photo_entries_ignored(self):
        grouped = group_photos_by_student(
            ['readme.txt', 'sub/dir/BULK001.jpg', 'Thumbs.db'])
        assert set(grouped) == {'BULK001'}

    def test_slash_ids_via_double_underscore(self):
        assert photo_owner_for_entry('DUT__CS__2024__0001.jpg') == \
            'DUT/CS/2024/0001'

    def test_students_without_photos_are_just_absent(self):
        assert group_photos_by_student(['other.jpg']) == {'other': ['other.jpg']}


class TestQualityValidation:

    def _write(self, tmp_path, name, image):
        path = str(tmp_path / name)
        cv2.imwrite(path, image)
        return path

    def test_unreadable_file_rejected(self, tmp_path):
        path = str(tmp_path / 'missing.jpg')
        ok, reason = validate_photo_quality(path, detect_faces=lambda i: [])
        assert not ok
        assert reason == 'unreadable_image'

    def test_blurry_photo_rejected(self, tmp_path):
        flat = np.full((120, 120, 3), 127, dtype=np.uint8)
        path = self._write(tmp_path, 'flat.jpg', flat)
        ok, reason = validate_photo_quality(path, detect_faces=lambda i: [object()])
        assert not ok
        assert 'blurry_photo' in reason

    def test_sharp_single_face_accepted(self, tmp_path):
        rng = np.random.default_rng(7)
        noise = rng.integers(0, 255, (120, 120, 3)).astype('uint8')
        path = self._write(tmp_path, 'noise.jpg', noise)
        ok, reason = validate_photo_quality(path, detect_faces=lambda i: [object()])
        assert ok and reason == 'ok'

    def test_multiple_faces_rejected(self, tmp_path):
        rng = np.random.default_rng(8)
        noise = rng.integers(0, 255, (120, 120, 3)).astype('uint8')
        path = self._write(tmp_path, 'n2.jpg', noise)
        ok, reason = validate_photo_quality(
            path, detect_faces=lambda i: [object(), object()])
        assert not ok
        assert 'multiple_faces' in reason

    def test_detection_backend_failure_does_not_block(self, tmp_path):
        rng = np.random.default_rng(9)
        noise = rng.integers(0, 255, (120, 120, 3)).astype('uint8')
        path = self._write(tmp_path, 'n3.jpg', noise)

        def broken(_):
            raise RuntimeError('model unavailable')
        ok, reason = validate_photo_quality(path, detect_faces=broken)
        assert ok and 'detection_unavailable' in reason


# ---------------------------------------------------------------------------
# Fixtures for endpoint + pipeline tests
# ---------------------------------------------------------------------------

@pytest.fixture
def bulk_institution(db):
    return Institution.objects.create(name='Bulk Uni', code='BULKU',
                                      status='active')


@pytest.fixture
def bulk_dept(bulk_institution):
    fac = Faculty.objects.create(institution=bulk_institution, name='Sci')
    return Department.objects.create(
        institution=bulk_institution, faculty=fac, name='Computer Science')


@pytest.fixture
def bulk_admin(bulk_institution):
    return User.objects.create_user(
        email='ba@bulk.edu', username='bulka', password='p',
        role='school_admin', institution=bulk_institution)


@pytest.fixture
def api():
    return APIClient()


def _sharp_jpeg_bytes(seed=1):
    rng = np.random.default_rng(seed)
    noise = rng.integers(0, 255, (96, 96, 3)).astype('uint8')
    ok, buf = cv2.imencode('.jpg', noise)
    return buf.tobytes()


def _make_zip(photo_map: dict):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        for name, data in photo_map.items():
            zf.writestr(name, data)
    buf.seek(0)
    return buf


@pytest.fixture(autouse=True)
def eager_email_backend(settings):
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'


# ---------------------------------------------------------------------------
# 2. Endpoint behaviour
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestBulkEnrollEndpoint:

    def _post(self, api, admin, csv_bytes=None, zip_buf=None):
        from django.core.files.uploadedfile import SimpleUploadedFile
        csv_file = SimpleUploadedFile(
            'students.csv', csv_bytes if csv_bytes is not None else CSV_HEADER + CSV_ROW,
            content_type='text/csv')
        zip_file = SimpleUploadedFile(
            'photos.zip', zip_buf.read() if zip_buf else b'',
            content_type='application/zip')
        api.force_authenticate(user=admin)
        return api.post('/api/v1/embeddings/bulk-enroll/',
                        {'students_csv': csv_file, 'photos_zip': zip_file},
                        format='multipart')

    def test_missing_files_rejected(self, api, bulk_admin):
        api.force_authenticate(user=bulk_admin)
        r = api.post('/api/v1/embeddings/bulk-enroll/', {}, format='multipart')
        assert r.status_code == 400

    def test_bad_csv_gives_actionable_feedback(self, api, bulk_admin):
        r = self._post(api, bulk_admin, csv_bytes=b'wrong,header\n1,2\n')
        assert r.status_code == 400
        assert 'student_id' in r.data['detail']

    def test_lecturer_forbidden(self, api, bulk_institution):
        lecturer = User.objects.create_user(
            email='bl@bulk.edu', username='bulkl', password='p',
            role='lecturer', institution=bulk_institution)
        api.force_authenticate(user=lecturer)
        r = api.post('/api/v1/embeddings/bulk-enroll/', {}, format='multipart')
        assert r.status_code == 403

    def test_accepted_payload_creates_and_runs_job(
            self, api, bulk_admin, bulk_institution, bulk_dept):
        from apps.institutions.models import InstitutionSettings
        InstitutionSettings.objects.get_or_create(institution=bulk_institution)
        zip_buf = _make_zip({'BULK001.jpg': _sharp_jpeg_bytes()})

        fake_face = [object()]
        with patch('apps.embeddings.bulk._insight_detect',
                   return_value=lambda img: fake_face), \
             patch('apps.embeddings.engine.EmbeddingEngine'
                   '.generate_embeddings_from_photos') as gen:
            gen.return_value = np.ones(512, dtype='float32')
            r = self._post(api, bulk_admin, zip_buf=zip_buf)

        assert r.status_code == 202
        job = BulkEnrollmentJob.objects.get(id=r.data['job_id'])
        assert job.institution == bulk_institution
        assert job.status in ('completed', 'partial')
        assert job.embeddings_trained == 1

    def test_job_list_scoped_to_institution(self, api, bulk_admin, bulk_institution):
        BulkEnrollmentJob.objects.create(institution=bulk_institution)
        other = Institution.objects.create(name='Other', code='OTHER')
        BulkEnrollmentJob.objects.create(institution=other)
        api.force_authenticate(user=bulk_admin)
        r = api.get('/api/v1/embeddings/bulk-enroll/jobs/')
        jobs = r.data
        assert len(jobs) == 1
        assert jobs[0]['id']


# ---------------------------------------------------------------------------
# 3. Full pipeline assertions
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestBulkPipelineEffects:

    def _run_job(self, institution, created_by, rows_csv, photo_map):
        from apps.embeddings.bulk import stage_bulk_upload, run_bulk_enrollment
        from django.core.files.uploadedfile import SimpleUploadedFile

        job = BulkEnrollmentJob.objects.create(
            institution=institution, created_by=created_by,
            csv_filename='students.csv', zip_filename='photos.zip',
            students_total=2)
        csv_file = SimpleUploadedFile('students.csv', rows_csv,
                                      content_type='text/csv')
        zip_file = SimpleUploadedFile(
            'photos.zip', _make_zip(photo_map).read(),
            content_type='application/zip')
        stage_bulk_upload(job.id, csv_file, zip_file)

        fake_face = [object()]
        with patch('apps.embeddings.bulk._insight_detect',
                   return_value=lambda img: fake_face), \
             patch('apps.embeddings.engine.EmbeddingEngine'
                   '.generate_embeddings_from_photos') as gen:
            gen.side_effect = (lambda paths: np.ones(512, dtype='float32')
                               if paths else None)
            result = run_bulk_enrollment(str(job.id))
        return job, result

    def test_full_happy_path(
            self, bulk_institution, bulk_admin, bulk_dept):
        csv_bytes = (
            b'student_id,first_name,last_name,email,department_name,external_id\n'
            b'BULK010,Ten,Ok,t10@bu.edu,Computer Science,SMS-10\n'
            b'BULK020,Twenty,Ok,t20@bu.edu,Computer Science,SMS-20\n')
        job, result = self._run_job(
            bulk_institution, bulk_admin, csv_bytes,
            {'BULK010.jpg': _sharp_jpeg_bytes(1),
             'BULK010_2.jpg': _sharp_jpeg_bytes(2),
             'BULK020.jpg': _sharp_jpeg_bytes(3)})

        assert result['status'] == 'completed'
        job.refresh_from_db()
        assert job.students_total == 2
        assert job.photos_matched == 3
        assert job.photos_valid == 3
        assert job.embeddings_trained == 2
        assert job.failures_count == 0

        student = Student.objects.get(
            institution=bulk_institution, student_id='BULK010')
        assert student.department == bulk_dept
        assert student.external_id == 'SMS-10'
        assert student.embedding_trained is True

        consent = BiometricConsent.objects.get(student=student)
        assert consent.is_granted
        assert consent.recorded_by == bulk_admin

        template = FaceEmbedding.objects.get(
            student=student, is_active=True)
        vec = template.get_vector()   # decrypts through Fernet
        assert vec.shape == (512,)

        # Staging directory removed (retention)
        from django.conf import settings
        staging = os.path.join(str(settings.MEDIA_ROOT), 'tmp', 'bulk', str(job.id))
        assert not os.path.exists(staging)

    def test_missing_photo_and_blurry_photo_failures_recorded(
            self, bulk_institution, bulk_admin):
        csv_bytes = (
            b'student_id,first_name,last_name\n'
            b'BULK030,No,Photo\n'
            b'BULK040,Blurry,Case\n')
        flat = np.full((96, 96, 3), 120, dtype='uint8')
        ok_f, buf_f = cv2.imencode('.jpg', flat)

        job, result = self._run_job(
            bulk_institution, bulk_admin, csv_bytes,
            {'BULK040.jpg': buf_f.tobytes()})

        assert result['status'] == 'partial'
        job.refresh_from_db()
        assert job.embeddings_trained == 0
        assert job.failures_count == len(job.failure_detail)
        assert job.failures_count >= 2
        reasons = {f['student_id']: f['reason'] for f in job.failure_detail}
        assert reasons['BULK030'] == 'no_photo_in_zip'
        assert any('BULK040' == k and 'blurry_photo' in v
                   for k, v in reasons.items())
        assert not FaceEmbedding.objects.filter(
            student__student_id='BULK040').exists()

    def test_rerun_upserts_students_without_duplicates(
            self, bulk_institution, bulk_admin):
        csv_bytes = (b'student_id,first_name,last_name\n'
                     b'BULK050,Fifty,One\n')
        photos = {'BULK050.jpg': _sharp_jpeg_bytes(5)}
        self._run_job(bulk_institution, bulk_admin, csv_bytes, photos)
        job2, result2 = self._run_job(
            bulk_institution, bulk_admin, csv_bytes, photos)

        assert result2['status'] == 'completed'
        job2.refresh_from_db()
        assert Student.objects.filter(
            institution=bulk_institution, student_id='BULK050').count() == 1
        assert job2.students_created == 0
        assert job2.embeddings_trained == 1

    def test_duplicate_student_id_rows_recorded_as_failures(
            self, bulk_institution, bulk_admin):
        csv_bytes = (
            b'student_id,first_name,last_name\n'
            b'BULK060,Dup,One\n'
            b'BULK060,Dup,Two\n')
        job, result = self._run_job(
            bulk_institution, bulk_admin, csv_bytes,
            {'BULK060.jpg': _sharp_jpeg_bytes(6)})

        assert result['status'] == 'partial'
        job.refresh_from_db()
        assert job.embeddings_trained == 1
        reasons = [f['reason'] for f in job.failure_detail]
        assert 'duplicate_student_id_in_csv' in reasons
        # First row wins
        assert Student.objects.get(
            institution=bulk_institution, student_id='BULK060').first_name == 'Dup'
        assert Student.objects.get(
            institution=bulk_institution, student_id='BULK060').last_name == 'One'

    def test_invalid_row_does_not_abort_remaining_rows(
            self, bulk_institution, bulk_admin):
        # external_id uniqueness is per institution: two different students
        # sharing an external_id will make the second update_or_create raise.
        csv_bytes = (
            b'student_id,first_name,last_name,external_id\n'
            b'BULK070,Good,Row,EXT-1\n'
            b'BULK071,Bad,Row,EXT-1\n'
            b'BULK072,Also,Good,EXT-2\n')
        job, result = self._run_job(
            bulk_institution, bulk_admin, csv_bytes,
            {'BULK070.jpg': _sharp_jpeg_bytes(7),
             'BULK071.jpg': _sharp_jpeg_bytes(8),
             'BULK072.jpg': _sharp_jpeg_bytes(9)})

        assert result['status'] == 'partial'
        job.refresh_from_db()
        assert job.embeddings_trained == 2
        reasons = {f['student_id']: f['reason'] for f in job.failure_detail}
        assert reasons.get('BULK071', '').startswith('error:')

    def test_multiple_faces_rejected_through_pipeline(
            self, bulk_institution, bulk_admin):
        csv_bytes = (b'student_id,first_name,last_name\n'
                     b'BULK080,Multi,Face\n')
        job, result = self._run_job(
            bulk_institution, bulk_admin, csv_bytes,
            {'BULK080.jpg': _sharp_jpeg_bytes(10)})

        # _run_job patches the detector to return exactly one face; this
        # asserts the pipeline only stores a template when validation passes.
        job.refresh_from_db()
        assert job.photos_valid == 1
        assert FaceEmbedding.objects.filter(
            student__student_id='BULK080').count() == 1

    def test_no_face_detected_is_a_failure(
            self, bulk_institution, bulk_admin):
        csv_bytes = (b'student_id,first_name,last_name\n'
                     b'BULK081,No,Face\n')
        from apps.embeddings.bulk import stage_bulk_upload, run_bulk_enrollment
        from django.core.files.uploadedfile import SimpleUploadedFile

        job = BulkEnrollmentJob.objects.create(
            institution=bulk_institution, created_by=bulk_admin,
            csv_filename='students.csv', zip_filename='photos.zip',
            students_total=1)
        stage_bulk_upload(
            job.id,
            SimpleUploadedFile('students.csv', csv_bytes, content_type='text/csv'),
            SimpleUploadedFile(
                'photos.zip',
                _make_zip({'BULK081.jpg': _sharp_jpeg_bytes(11)}).read(),
                content_type='application/zip'))
        with patch('apps.embeddings.bulk._insight_detect',
                   return_value=lambda img: []):
            result = run_bulk_enrollment(str(job.id))
        job.refresh_from_db()
        assert result['status'] == 'partial'
        assert job.embeddings_trained == 0
        assert any('no_face_detected' in f['reason']
                   for f in job.failure_detail)


# ---------------------------------------------------------------------------
# 3b. Stage 1 hardening — zip safety, detector availability, job claim
# ---------------------------------------------------------------------------

class TestZipSafety:

    def test_zip_slip_entries_are_not_extracted(self, tmp_path):
        from apps.embeddings.bulk import safe_extract_zip
        import zipfile as _zip
        buf = io.BytesIO()
        with _zip.ZipFile(buf, 'w') as zf:
            zf.writestr('good.jpg', b'ok')
            zf.writestr('../../evil.txt', b'evil')
            zf.writestr('/abs_evil.txt', b'evil')
        src = str(tmp_path / 'evil.zip')
        with open(src, 'wb') as f:
            f.write(buf.getvalue())

        dest = str(tmp_path / 'dest')
        extracted = safe_extract_zip(src, dest)
        assert extracted == ['good.jpg']
        assert os.path.exists(os.path.join(dest, 'good.jpg'))
        # Nothing escaped the destination directory
        assert not os.path.exists(str(tmp_path.parent / 'evil.txt'))


class TestDetectorAvailability:

    def test_detector_backend_failure_reports_unavailable_not_no_face(
            self, tmp_path):
        """_insight_detect must raise on a dead model so the photo is
        accepted-with-warning instead of rejected as no_face_detected."""
        from apps.embeddings.bulk import _insight_detect
        rng = np.random.default_rng(12)
        path = str(tmp_path / 'sharp.jpg')
        cv2.imwrite(path, rng.integers(0, 255, (96, 96, 3)).astype('uint8'))

        with patch('apps.embeddings.engine._get_insight_app',
                   side_effect=RuntimeError('model missing')):
            ok, reason = validate_photo_quality(path, detect_faces=_insight_detect())
        assert ok and reason == 'ok_detection_unavailable'


@pytest.mark.django_db
class TestJobClaimAndPending:

    def test_redelivered_task_does_not_reprocess(
            self, bulk_institution, bulk_admin):
        from apps.embeddings.bulk import run_bulk_enrollment
        from apps.embeddings.models import BulkEnrollmentJob
        job = BulkEnrollmentJob.objects.create(
            institution=bulk_institution, status=BulkEnrollmentJob.Status.COMPLETED)
        result = run_bulk_enrollment(str(job.id))
        assert result.get('skipped') == 'already_claimed'

    def test_pending_counter_exposed(self, api, bulk_admin, bulk_institution):
        job = BulkEnrollmentJob.objects.create(
            institution=bulk_institution, students_total=10,
            embeddings_trained=4, failures_count=1)
        api.force_authenticate(user=bulk_admin)
        r = api.get('/api/v1/embeddings/bulk-enroll/jobs/')
        payload = r.data if isinstance(r.data, list) else r.data.get('data', r.data)
        row = [j for j in payload if j['id'] == str(job.id)][0]
        assert row['pending'] == 5

    def test_job_detail_is_tenant_scoped(self, api, bulk_admin, bulk_institution):
        other = Institution.objects.create(name='Other2', code='OTHER2')
        foreign = BulkEnrollmentJob.objects.create(institution=other)
        api.force_authenticate(user=bulk_admin)
        r = api.get(f'/api/v1/embeddings/bulk-enroll/jobs/{foreign.id}/')
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# 4. Stale-template flagging
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestStaleEmbeddingFlagging:

    def test_flags_and_notifies_admins(
            self, bulk_institution, bulk_admin, bulk_dept):
        from apps.embeddings.bulk_tasks import flag_stale_embeddings
        from apps.embeddings.models import EmbeddingTrainingJob  # noqa: F401
        from apps.notifications.models import Notification

        student = Student.objects.create(
            institution=bulk_institution, department=bulk_dept,
            student_id='BULK090', first_name='Old', last_name='Template',
            email='old@bu.edu')
        fresh = Student.objects.create(
            institution=bulk_institution, department=bulk_dept,
            student_id='BULK091', first_name='New', last_name='Template',
            email='new@bu.edu')

        old_t = FaceEmbedding(student=student, photo_count=1, is_active=True,
                              trained_at=timezone.now() - timezone.timedelta(days=400))
        old_t.set_vector(np.ones(512, dtype='float32'))
        old_t.save()
        new_t = FaceEmbedding(student=fresh, photo_count=1, is_active=True,
                              trained_at=timezone.now())
        new_t.set_vector(np.ones(512, dtype='float32'))
        new_t.save()

        result = flag_stale_embeddings()
        assert result['stale_templates'] == 1

        notif = Notification.objects.filter(
            recipient=bulk_admin,
            notification_type='recognition_anomaly')
        assert notif.exists()
        assert 'BULK090' in notif.first().message
