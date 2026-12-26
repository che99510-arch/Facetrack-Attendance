"""
Celery tasks for face embedding training (M4 — consent-gated, encrypted).
"""
import logging
import os
import threading
from celery import shared_task
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

logger = logging.getLogger('recognition')


def _run_training_off_request(student_id: str):
    """Execute the training task with full eager semantics, off the request cycle."""
    close_old_connections()
    try:
        train_student_embeddings.apply(args=[str(student_id)])
    except Exception:
        logger.exception(
            f'Background embedding training crashed for student {student_id}')
    finally:
        close_old_connections()


def dispatch_student_training(student_id: str):
    """
    Queue embedding training without blocking the HTTP response.

    Broker deployments: .delay() to the recognition queue (unchanged).
    Eager deployments (no Redis/worker, e.g. Render free tier): run the task
    in a daemon thread. The first run downloads the ~275MB InsightFace model
    pack, which previously executed inline and got the upload request killed
    by the server before it could respond.

    Returns the AsyncResult (broker mode) or Thread (eager mode) so callers
    and tests can observe completion.
    """
    if getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False):
        thread = threading.Thread(
            target=_run_training_off_request,
            args=(str(student_id),),
            name=f'train-embeddings-{student_id}',
            daemon=True,
        )
        thread.start()
        logger.info(
            f'Embedding training dispatched to background thread '
            f'for student {student_id}')
        return thread
    return train_student_embeddings.delay(str(student_id))


@shared_task(bind=True, queue='recognition', max_retries=3)
def train_student_embeddings(self, student_id: str):
    """
    Train face embeddings for a single student.

    Pre-conditions:
    1. BiometricConsent must be GRANTED (spec §13).
    2. At least one photo must exist.

    Post-conditions:
    - A FaceEmbedding record is created/updated with an encrypted vector.
    - Enrollment photos are scheduled for deletion per the retention policy
      (delete_enrollment_photos task dispatched).
    """
    from apps.students.models import Student
    from apps.embeddings.models import FaceEmbedding, BiometricConsent
    from apps.embeddings.engine import EmbeddingEngine, EmbeddingCache

    try:
        student = Student.objects.prefetch_related('photos').get(id=student_id)

        # ── Consent gate (spec §13) ───────────────────────────────────────
        try:
            consent = BiometricConsent.objects.get(student=student)
            if not consent.is_granted:
                logger.warning(
                    f'Biometric consent not granted for student {student_id}')
                return {'status': 'blocked', 'reason': 'consent_not_granted'}
        except BiometricConsent.DoesNotExist:
            logger.warning(f'No consent record for student {student_id}')
            return {'status': 'blocked', 'reason': 'no_consent_record'}

        photos = student.photos.all()
        if not photos.exists():
            logger.warning(f'No photos for student {student_id}')
            return {'status': 'skipped', 'reason': 'no_photos'}

        photo_paths = [photo.photo.path for photo in photos
                       if os.path.exists(photo.photo.path)]
        if not photo_paths:
            logger.warning(f'No readable photo files for student {student_id}')
            return {'status': 'skipped', 'reason': 'no_readable_photos'}

        # ── Generate embedding ────────────────────────────────────────────
        raw_embedding = EmbeddingEngine.generate_embeddings_from_photos(photo_paths)
        if raw_embedding is None:
            logger.error(f'No face detected in any photo for student {student_id}')
            return {'status': 'failed', 'reason': 'no_face_detected'}

        # ── Store encrypted ───────────────────────────────────────────────
        embedding = FaceEmbedding(
            student=student,
            photo_count=len(photo_paths),
            is_active=True,
            trained_at=timezone.now(),
            reenrollment_flagged_at=None,
        )
        embedding.set_vector(raw_embedding)
        embedding.save()

        # Deactivate any previous templates for this student (keep the newest)
        FaceEmbedding.objects.filter(
            student=student, is_active=True
        ).exclude(id=embedding.id).update(is_active=False)

        student.embedding_trained = True
        student.embedding_updated_at = timezone.now()
        student.save(update_fields=['embedding_trained', 'embedding_updated_at'])

        EmbeddingCache.invalidate_student_cache(student_id)

        # ── Schedule enrollment photo deletion ────────────────────────────
        delete_enrollment_photos.delay(student_id)

        logger.info(
            f'Embedding trained for student {student_id} '
            f'using {len(photo_paths)} photos')
        return {
            'status': 'success',
            'student_id': student_id,
            'photo_count': len(photo_paths),
            'embedding_id': str(embedding.id),
        }

    except Exception as exc:
        logger.error(f'Embedding training failed for student {student_id}: {exc}')
        raise self.retry(exc=exc, countdown=60)


@shared_task(queue='retention')
def delete_enrollment_photos(student_id: str):
    """
    Delete enrollment photos after embedding generation (spec §13).
    Raw face images are not retained by default.
    """
    from apps.students.models import Student, StudentPhoto
    import shutil

    try:
        student = Student.objects.get(id=student_id)
        photos = StudentPhoto.objects.filter(student=student)
        deleted_files = 0

        for photo in photos:
            try:
                if photo.photo and os.path.exists(photo.photo.path):
                    os.remove(photo.photo.path)
                    deleted_files += 1
            except Exception as e:
                logger.warning(f'Could not delete photo file {photo.id}: {e}')

        # Remove empty enrollment directories
        try:
            enroll_dir = os.path.join(
                str(photo.photo.storage.location),
                'tmp', 'enrollment', str(student.student_id))
            if os.path.isdir(enroll_dir) and not os.listdir(enroll_dir):
                shutil.rmtree(enroll_dir, ignore_errors=True)
        except Exception:
            pass

        photos.delete()
        logger.info(
            f'Deleted {deleted_files} enrollment photos for student {student_id}')
        return {'status': 'deleted', 'files': deleted_files}

    except Student.DoesNotExist:
        logger.warning(f'delete_enrollment_photos: student {student_id} not found')
        return {'status': 'skipped'}


@shared_task(queue='retention')
def cleanup_unknown_face_snapshots():
    """
    Periodic task: delete unknown-face snapshots older than the institution's
    retention policy (spec §13 — data retention and deletion procedures).
    """
    from apps.recognition.models import UnknownFace
    from apps.sessions.models import AttendanceSession
    from django.utils import timezone
    from datetime import timedelta

    # Group by institution via session, apply each institution's retention days
    reviewed = UnknownFace.objects.filter(reviewed=True).select_related(
        'session__institution__settings')
    deleted_count = 0

    for face in reviewed:
        try:
            settings_obj = getattr(face.session.institution, 'settings', None)
            retention_days = (settings_obj.media_retention_days
                              if settings_obj else 7)
            cutoff = timezone.now() - timedelta(days=retention_days)
            if face.created_at < cutoff:
                if face.snapshot_path and os.path.exists(face.snapshot_path):
                    os.remove(face.snapshot_path)
                    deleted_count += 1
                face.delete()
        except Exception as e:
            logger.warning(f'Cleanup failed for UnknownFace {face.id}: {e}')

    logger.info(f'cleanup_unknown_face_snapshots: deleted {deleted_count} files')
    return {'deleted': deleted_count}


@shared_task(bind=True, queue='recognition')
def train_all_embeddings(self, job_id: str):
    """Full training job — enqueues per-student tasks for all active students."""
    from apps.students.models import Student
    from apps.embeddings.models import EmbeddingTrainingJob

    try:
        job = EmbeddingTrainingJob.objects.get(id=job_id)
        job.status = 'running'
        job.started_at = timezone.now()

        students = Student.objects.filter(is_active=True)
        job.total_students = students.count()
        job.save()

        for student in students:
            try:
                train_student_embeddings.delay(str(student.id))
                job.processed_students += 1
            except Exception as e:
                job.failed_students += 1
                job.error_log += f'\nStudent {student.student_id}: {e}'
            job.save()

        job.status = 'completed'
        job.completed_at = timezone.now()
        job.save()

        logger.info(f'Full training job {job_id} completed')
        return {'status': 'completed', 'job_id': job_id}

    except Exception as exc:
        if 'job' in locals():
            job.status = 'failed'
            job.error_log += f'\nJob error: {exc}'
            job.save()
        logger.error(f'Training job {job_id} failed: {exc}')
        raise
