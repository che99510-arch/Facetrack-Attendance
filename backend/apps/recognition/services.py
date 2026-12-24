"""
Recognition logging service
"""
import uuid
import base64
import os
import cv2
import logging
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger('recognition')


class RecognitionLogService:
    """Handles logging of all recognition events."""

    @staticmethod
    def log(session, result, processing_time_ms: int, frame=None):
        """Log a recognition result to the database."""
        from apps.recognition.models import RecognitionLog

        snapshot_path = None
        if result.status == 'unknown' and frame is not None:
            snapshot_path = RecognitionLogService._save_snapshot(frame, session.id, 'unknown')

        RecognitionLog.objects.create(
            session=session,
            student_id=result.student_id,
            frame_timestamp=timezone.now(),
            confidence_score=result.confidence,
            recognition_status=result.status,
            processing_time_ms=processing_time_ms,
            face_location=result.face_location,
            frame_snapshot_path=snapshot_path,
        )

    @staticmethod
    def _save_snapshot(frame, session_id, label: str) -> str:
        """Save a frame snapshot to disk."""
        try:
            dir_path = os.path.join(settings.MEDIA_ROOT, 'snapshots', str(session_id))
            os.makedirs(dir_path, exist_ok=True)
            filename = f'{label}_{uuid.uuid4()}.jpg'
            filepath = os.path.join(dir_path, filename)
            cv2.imwrite(filepath, frame)
            return filepath
        except Exception as e:
            logger.error(f'Failed to save snapshot: {e}')
            return None
