"""
*lk CSV + photo-ZIP enrollment pipeline — Phase C5 (trimmed scope).

Institution-side batch enrollment for large student bodies:

  upload → POST /embeddings/bulk-enroll/ (multipart: students.csv, photos.zip)
         → BulkEnrollmentJob row + async task
         → task: parse CSV → upsert students → extract ZIP → match photos by
           filename → quality-validate each photo → generate InsightFace
           embedding → store Fernet-encrypted template → grant biometric
           consent → delete extracted photos (retention)
         → job counters + capped failure list queryable from the UI

CSV header (case-insensitive):
    student_id, first_name, last_name,
    email (opt), department_name (opt), level (opt), external_id (opt)

Photo naming inside the ZIP:
    <student_id>.jpg                      — single enrollment photo
    <student_id>_2.jpg / <student_id>-2... — additional photos (averaged)

Quality validation per photo (spec C5):
    - readable image
    - Laplacian variance blur check
    - exactly one detected face (best-effort — skipped if the detection
      backend is unavailable, recorded as detection_skipped)

Consent basis: this is supervised institutional enrollment (enrollment desk
or SMS photo archive), so a granted BiometricConsent is recorded with the
uploader as the recording user. Individual self-enrollment consent capture
is a deferred post-launch feature.
"""
from __future__ import annotations

import csv
import io
import logging
import os
import shutil
import zipfile
from datetime import datetime, timezone as tz

import cv2
import numpy as np
from django.conf import settings
from django.utils import timezone as django_tz

logger = logging.getLogger('recognition')

PHOTO_EXTENSIONS = ('.jpg', '.jpeg', '.png')
BLUR_VARIANCE_THRESHOLD = 60.0
MAX_RECORDED_FAILURES = 200


# ---------------------------------------------------------------------------
# CSV parsing (pure — unit-testable without a request)
# ---------------------------------------------------------------------------

def parse_students_csv(csv_bytes: bytes) -> list[dict]:
    """
    Parse roster CSV bytes into normalized student row dicts.
    Raises ValueError with a helpful message on structural problems.
    """
    try:
        text = csv_bytes.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('CSV must be UTF-8 encoded.')

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError('CSV is empty or has no header row.')

    header = {name.strip().lower(): name for name in reader.fieldnames}
    for required in ('student_id', 'first_name', 'last_name'):
        if required not in header:
            raise ValueError(
                f'CSV header is missing required column "{required}". '
                f'Expected columns: student_id, first_name, last_name, '
                f'email (optional), department_name (optional), '
                f'level (optional), external_id (optional).')

    rows = []
    for lineno, raw in enumerate(reader, start=2):
        def col(key):
            name = header.get(key)
            if name is None:
                return ''
            value = raw.get(name)
            return (value or '').strip()

        student_id = col('student_id')
        if not student_id:
            continue   # tolerate blank lines
        if not col('first_name') or not col('last_name'):
            raise ValueError(
                f'CSV row {lineno}: first_name and last_name are required.')
        rows.append({
            'student_id': student_id,
            'first_name': col('first_name'),
            'last_name': col('last_name'),
            'email': col('email'),
            'department_name': col('department_name'),
            'level': col('level'),
            'external_id': col('external_id'),
            'lineno': lineno,
        })
    if not rows:
        raise ValueError('CSV contains no student rows.')
    return rows


# ---------------------------------------------------------------------------
# Photo matching (pure)
# ---------------------------------------------------------------------------

def photo_owner_for_entry(entry_name: str) -> str | None:
    """
    Map a ZIP entry filename to the owning student_id, or None if the entry
    is not an enrollment photo we track.

    Accepts:
      <student_id>.jpg
      <student_id>_2.jpg / <student_id>-2.jpg   (extra photos)
    Slashes in student IDs (e.g. DUT/CS/2024/0001) are forbidden in ZIP entry
    names, so institutions export such IDs with '__' as separator; we accept
    both the raw form and '__' → '/' normalisation.
    """
    base = os.path.basename(entry_name.replace('\\', '/'))
    stem_raw, ext = os.path.splitext(base)
    if ext.lower() not in PHOTO_EXTENSIONS:
        return None
    stem = stem_raw.strip()
    if not stem:
        return None
    # Institutions with '/' in student IDs export ZIP names with '__';
    # normalise before suffix handling so 'DUT__CS__0001_2.jpg' maps to
    # 'DUT/CS/0001' with photo suffix '_2' stripped correctly.
    stem = stem.replace('__', '/')
    # strip an optional trailing _N / -N photo suffix (extra shots)
    import re
    stem = re.sub(r'[_-]\d+$', '', stem)
    return stem or None


def group_photos_by_student(entry_names: list[str]) -> dict[str, list[str]]:
    """Group ZIP entry names by owning student_id."""
    grouped: dict[str, list[str]] = {}
    for name in entry_names:
        owner = photo_owner_for_entry(name)
        if owner:
            grouped.setdefault(owner, []).append(name)
    return grouped


# ---------------------------------------------------------------------------
# Quality validation (pure cv2 — face-count check patchable)
# ---------------------------------------------------------------------------

def validate_photo_quality(path: str, detect_faces=None) -> tuple[bool, str]:
    """
    Validate one enrollment photo. Returns (ok, reason).

    detect_faces: callable(image_bgr) -> list — defaults to the InsightFace
    engine helper. Passing None for the callable disables face counting.
    """
    image = cv2.imread(path)
    if image is None:
        return False, 'unreadable_image'

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    variance = cv2.Laplacian(gray, cv2.CV_64F).var()
    if variance < BLUR_VARIANCE_THRESHOLD:
        return False, f'blurry_photo(variance={variance:.1f})'

    if detect_faces is None:
        return True, 'ok_detection_skipped'
    try:
        faces = detect_faces(image)
    except Exception:
        # Detection backend unavailable — do not block batch enrollment on it
        return True, 'ok_detection_unavailable'
    if not faces:
        return False, 'no_face_detected'
    if len(faces) > 1:
        return False, f'multiple_faces({len(faces)})'
    return True, 'ok'


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def _job_dir(job_id) -> str:
    return os.path.join(str(settings.MEDIA_ROOT), 'tmp', 'bulk', str(job_id))


def safe_extract_zip(zip_path: str, dest_dir: str) -> list[str]:
    """
    Extract a ZIP archive into dest_dir, refusing any entry that would escape
    the destination (Zip-Slip). Returns the extracted relative entry names.

    Symlinks, absolute paths and '..' traversal components are skipped and
    recorded in the returned skipped list via logging. Only regular files
    inside dest_dir are written.
    """
    dest_real = os.path.realpath(dest_dir)
    os.makedirs(dest_dir, exist_ok=True)
    extracted: list[str] = []
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace('\\', '/')
            if name.startswith('/') or '..' in name.split('/'):
                logger.warning(f'Zip-Slip entry skipped: {info.filename!r}')
                continue
            # Refuse symlink entries (external attribute bits).
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                logger.warning(f'Symlink entry skipped: {info.filename!r}')
                continue
            target = os.path.realpath(os.path.join(dest_real, name))
            if target != dest_real and not target.startswith(dest_real + os.sep):
                logger.warning(f'Zip-Slip target skipped: {info.filename!r}')
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zf.open(info) as src, open(target, 'wb') as out:
                shutil.copyfileobj(src, out)
            extracted.append(name)
    return extracted


def run_bulk_enrollment(job_id: str) -> dict:
    """
    Execute one BulkEnrollmentJob end-to-end. Never raises — every failure
    path updates the job row so the UI can render progress and reasons.
    """
    from django.db import transaction
    from .models import BulkEnrollmentJob, FaceEmbedding, BiometricConsent
    from .engine import EmbeddingEngine, EmbeddingCache
    from apps.students.models import Student, StudentPhoto
    from apps.institutions.models import Department, AcademicLevel

    try:
        job = BulkEnrollmentJob.objects.select_related('institution').get(id=job_id)
    except BulkEnrollmentJob.DoesNotExist:
        logger.error(f'run_bulk_enrollment: job {job_id} not found')
        return {'status': 'missing'}

    # Claim the job atomically: a redelivered Celery task must not run twice.
    with transaction.atomic():
        claimed = BulkEnrollmentJob.objects.select_for_update().filter(
            id=job.id, status=BulkEnrollmentJob.Status.PENDING).update(
            status=BulkEnrollmentJob.Status.RUNNING,
            started_at=django_tz.now())
    if not claimed:
        logger.info(f'run_bulk_enrollment: job {job_id} already claimed')
        job.refresh_from_db()
        return {'status': job.status, 'skipped': 'already_claimed'}
    job.refresh_from_db()

    failures: list[dict] = []
    workdir = _job_dir(job.id)

    def record_failure(student_id: str, reason: str):
        failures.append({'student_id': student_id, 'reason': reason})

    try:
        # ── Load inputs from the staging dir the endpoint wrote ──────────
        csv_path = os.path.join(workdir, 'students.csv')
        zip_path = os.path.join(workdir, 'photos.zip')
        with open(csv_path, 'rb') as fh:
            rows = parse_students_csv(fh.read())

        photos_dir = os.path.join(workdir, 'photos')
        os.makedirs(photos_dir, exist_ok=True)
        entry_names = safe_extract_zip(zip_path, photos_dir)
        grouped = group_photos_by_student(entry_names)

        institution = job.institution
        job.students_total = len(rows)
        job.save(update_fields=['students_total'])
        broadcast_bulk_progress(job)

        from apps.embeddings.models import FaceEmbedding as FE
        seen_ids: set[str] = set()
        for row in rows:
            student_id = row['student_id']

            # Duplicate student_id rows in one CSV: keep the first, report the
            # rest instead of silently overwriting.
            if student_id in seen_ids:
                record_failure(student_id, 'duplicate_student_id_in_csv')
                continue
            seen_ids.add(student_id)

            try:
                dept = None
                if row['department_name']:
                    dept = Department.objects.filter(
                        institution=institution, name=row['department_name']).first()
                level = None
                if row['level']:
                    level = AcademicLevel.objects.filter(
                        institution=institution, name=row['level']).first()

                student, created = Student.objects.update_or_create(
                    institution=institution,
                    student_id=student_id,
                    defaults={
                        'first_name': row['first_name'],
                        'last_name': row['last_name'],
                        'email': row['email'],
                        'department': dept,
                        'level': level,
                        'external_id': row['external_id'],
                    },
                )
                if created:
                    job.students_created += 1

                # Institutional consent for supervised enrollment
                consent, _ = BiometricConsent.objects.get_or_create(student=student)
                if not consent.is_granted:
                    consent.grant(recorded_by=job.created_by)

                # Photos for this student. group_photos_by_student() already
                # normalises '__' -> '/' in ZIP entry names, so a single lookup
                # with the CSV student_id is sufficient (looking up both the raw
                # and the '__' form double-counted every entry for plain IDs).
                entries = grouped.get(student_id, [])
                job.photos_matched += len(entries)
                if not entries:
                    record_failure(student_id, 'no_photo_in_zip')
                    continue

                valid_paths = []
                for entry in entries:
                    abs_path = os.path.join(photos_dir, entry)
                    ok, reason = validate_photo_quality(
                        abs_path, detect_faces=_insight_detect())
                    if ok:
                        valid_paths.append(abs_path)
                        job.photos_valid += 1
                    else:
                        record_failure(student_id, f'{entry}: {reason}')
                if not valid_paths:
                    continue

                embedding = EmbeddingEngine.generate_embeddings_from_photos(valid_paths)
                if embedding is None:
                    record_failure(student_id, 'no_face_detected')
                    continue

                template = FE(
                    student=student,
                    photo_count=len(valid_paths),
                    is_active=True,
                    trained_at=django_tz.now(),
                    embedding_model=getattr(
                        settings.FACE_RECOGNITION, 'EMBEDDING_MODEL', 'buffalo_l'),
                    # A fresh template clears any outstanding re-enrollment flag.
                    reenrollment_flagged_at=None,
                )
                template.set_vector(embedding)
                template.save()
                FE.objects.filter(student=student, is_active=True).exclude(
                    id=template.id).update(is_active=False)

                student.embedding_trained = True
                student.embedding_updated_at = django_tz.now()
                student.save(update_fields=['embedding_trained', 'embedding_updated_at'])
                EmbeddingCache.invalidate_student_cache(str(student.id))
                job.embeddings_trained += 1
            except Exception as exc:
                # Per-record isolation: one bad row must not abort the batch.
                logger.exception(f'Bulk enrollment row failed: {student_id}')
                record_failure(student_id, f'error: {str(exc)[:300]}')

            # Progress ping after each row (best-effort).
            broadcast_bulk_progress(job)

        job.failures_count = len(failures)
        job.failure_detail = failures[:MAX_RECORDED_FAILURES]
        job.status = (BulkEnrollmentJob.Status.PARTIAL if failures
                      else BulkEnrollmentJob.Status.COMPLETED)

    except Exception as exc:
        logger.exception(f'Bulk enrollment job {job_id} failed')
        job.status = BulkEnrollmentJob.Status.FAILED
        job.failures_count += 1
        job.failure_detail = (job.failure_detail or [])[:0] + [{
            'student_id': '-', 'reason': str(exc)[:500],
        }]
    finally:
        # Retention: extracted photos and uploads never outlive the job
        shutil.rmtree(workdir, ignore_errors=True)
        job.completed_at = django_tz.now()
        job.save()
        broadcast_bulk_progress(job, final=True)

    logger.info(
        f'Bulk enrollment {job_id}: status={job.status} '
        f'students={job.students_total} created={job.students_created} '
        f'trained={job.embeddings_trained} failures={job.failures_count}')
    return {
        'status': job.status,
        'students_total': job.students_total,
        'students_created': job.students_created,
        'embeddings_trained': job.embeddings_trained,
        'failures': job.failures_count,
    }


def _insight_detect():
    """
    Face-count detector for quality validation — lazily bound to the engine so
    tests can patch apps.embeddings.bulk._insight_detect.

    EmbeddingEngine.detect_faces_in_frame() swallows detection errors and
    returns [], which would make an unavailable model look like "no face".
    This wrapper calls the InsightFace app directly so a backend failure
    raises and validate_photo_quality() can report ok_detection_unavailable
    instead of rejecting every photo as no_face_detected.
    """
    from .engine import _get_insight_app

    def _detect(image):
        return _get_insight_app().get(image)

    return _detect


def stage_bulk_upload(job_id, csv_file, zip_file) -> tuple[str, str]:
    """
    Persist the uploaded CSV/ZIP into the job staging directory.
    Returns (csv_path, zip_path).
    """
    workdir = _job_dir(job_id)
    os.makedirs(workdir, exist_ok=True)
    csv_path = os.path.join(workdir, 'students.csv')
    zip_path = os.path.join(workdir, 'photos.zip')
    with open(csv_path, 'wb') as out:
        for chunk in csv_file.chunks():
            out.write(chunk)
    with open(zip_path, 'wb') as out:
        for chunk in zip_file.chunks():
            out.write(chunk)
    return csv_path, zip_path


# ---------------------------------------------------------------------------
# Real-time progress (Phase C5.3 — reuses the notifications channel layer)
# ---------------------------------------------------------------------------

def _bulk_progress_group(institution_id) -> str:
    return f'bulk_enroll_{institution_id}'


def _bulk_progress_payload(job, *, final: bool = False) -> dict:
    """The bulk_progress message body (also used directly in tests)."""
    finished = job.embeddings_trained + job.failures_count
    return {
        'type': 'bulk_progress',
        'job_id': str(job.id),
        'status': job.status,
        'students_total': job.students_total,
        'embeddings_trained': job.embeddings_trained,
        'failures_count': job.failures_count,
        'pending': max(job.students_total - finished, 0),
        'final': final,
    }


def _bulk_progress_event(job, *, final: bool = False) -> dict:
    return {
        'type': 'bulk_progress',
        'data': _bulk_progress_payload(job, final=final),
    }


def broadcast_bulk_progress(job, *, final: bool = False):
    """
    Push a BulkEnrollmentJob progress snapshot to the institution's staff
    channel group. Best-effort — a channel-layer failure must never abort
    the enrollment job.
    """
    try:
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer
        layer = get_channel_layer()
        if layer is None:
            return
        async_to_sync(layer.group_send)(
            _bulk_progress_group(job.institution_id),
            _bulk_progress_event(job, final=final),
        )
    except Exception as exc:  # pragma: no cover - best effort
        logger.debug(f'broadcast_bulk_progress skipped: {exc}')
