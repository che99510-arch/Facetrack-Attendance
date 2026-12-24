"""
Face Recognition Engine — InsightFace ArcFace (512-D cosine similarity).

Replaces the previous dlib HOG + 128-D Euclidean distance implementation.

Key improvements over dlib:
  - 512-D embeddings carry 4× more discriminative information
  - ArcFace margin loss trains specifically for face verification
  - Better performance under occlusion, angle variation, and poor lighting
  - LFW accuracy: ~99.8% vs ~99.4% for dlib
  - Cosine similarity is more stable than Euclidean distance for normalised vectors

Confidence threshold changes from dlib:
  OLD (dlib, Euclidean → converted to 1-distance):
    high ≥ 0.95, low ≥ 0.80
  NEW (InsightFace, cosine similarity 0–1):
    high ≥ 0.50, low ≥ 0.35
  Thresholds are now per-institution via AttendancePolicy.
  The global FACE_RECOGNITION defaults in settings serve only as fallbacks.
"""
import numpy as np
import cv2
import logging
from django.conf import settings
from apps.embeddings.engine import EmbeddingEngine, EmbeddingCache

logger = logging.getLogger('recognition')

FACE_SETTINGS = settings.FACE_RECOGNITION

# Default thresholds — overridden by AttendancePolicy per institution
_DEFAULT_HIGH = FACE_SETTINGS.get('HIGH_CONFIDENCE_THRESHOLD', 0.50)
_DEFAULT_LOW  = FACE_SETTINGS.get('LOW_CONFIDENCE_THRESHOLD',  0.35)


class RecognitionResult:
    """
    Result of recognising one face in a frame.

    status values:
      'high_confidence'  — confident match, auto-accept
      'low_confidence'   — uncertain match, send to verification queue
      'unknown'          — no match above the low threshold
    """

    def __init__(self, student_id=None, confidence=0.0,
                 status='unknown', face_bbox=None):
        self.student_id  = student_id
        self.confidence  = confidence
        self.status      = status
        self.face_bbox   = face_bbox   # (x1, y1, x2, y2) from InsightFace

    # Keep old attribute name so existing consumers don't break
    @property
    def face_location(self):
        return self.face_bbox

    def to_dict(self):
        return {
            'student_id':  self.student_id,
            'confidence':  self.confidence,
            'status':      self.status,
            'face_bbox':   self.face_bbox,
        }


class RecognitionEngine:
    """
    Context-aware recognition pipeline.
    Compares detected faces only against students enrolled in the active course,
    so the matching pool is small and fast even without a GPU.
    """

    @staticmethod
    def preprocess_frame(frame: np.ndarray) -> np.ndarray:
        """Resize a BGR frame to the configured maximum before detection."""
        max_w = FACE_SETTINGS['MAX_FRAME_WIDTH']
        max_h = FACE_SETTINGS['MAX_FRAME_HEIGHT']
        h, w = frame.shape[:2]
        if w > max_w or h > max_h:
            scale = min(max_w / w, max_h / h)
            frame = cv2.resize(frame, (int(w * scale), int(h * scale)))
        return frame

    @staticmethod
    def recognize_faces_in_frame(
        frame: np.ndarray,
        course_id: str,
        high_threshold: float = None,
        low_threshold: float  = None,
    ) -> list[RecognitionResult]:
        """
        Main recognition pipeline:
          1. Preprocess frame (resize)
          2. Detect all faces with InsightFace
          3. For each detected face, extract 512-D ArcFace embedding
          4. Compute cosine similarity against course-specific cached embeddings
          5. Classify result by threshold
          6. Return list of RecognitionResult

        high_threshold / low_threshold come from the session's AttendancePolicy.
        """
        results = []
        high_t = high_threshold if high_threshold is not None else _DEFAULT_HIGH
        low_t  = low_threshold  if low_threshold  is not None else _DEFAULT_LOW

        try:
            frame = RecognitionEngine.preprocess_frame(frame)
            faces = EmbeddingEngine.detect_faces_in_frame(frame)

            if not faces:
                return results

            # Load course-specific embeddings (cached)
            course_embeddings = EmbeddingCache.preload_course_embeddings(course_id)

            if not course_embeddings:
                logger.warning(f'No embeddings for course {course_id}')
                for face in faces:
                    bbox = face.bbox.astype(int).tolist() if face.bbox is not None else None
                    results.append(RecognitionResult(face_bbox=bbox, status='unknown'))
                return results

            student_ids   = list(course_embeddings.keys())
            known_vectors = np.stack(list(course_embeddings.values()))  # shape (N, 512)

            for face in faces:
                bbox = face.bbox.astype(int).tolist() if face.bbox is not None else None

                if face.normed_embedding is None:
                    results.append(RecognitionResult(face_bbox=bbox, status='unknown'))
                    continue

                query = face.normed_embedding.astype(np.float32)
                result = RecognitionEngine._match(
                    query, bbox, student_ids, known_vectors, high_t, low_t)
                results.append(result)

        except Exception as e:
            logger.error(f'Recognition pipeline error for course {course_id}: {e}')

        return results

    @staticmethod
    def _match(
        query: np.ndarray,
        bbox,
        student_ids: list,
        known_vectors: np.ndarray,
        high_t: float,
        low_t: float,
    ) -> RecognitionResult:
        """
        Cosine similarity match against all known embeddings.
        Both query and known_vectors must be L2-normalised (norm=1).
        dot product of two unit vectors equals cosine similarity.
        """
        # (N,) similarity scores — vectorised, fast even for 500 students
        similarities = known_vectors @ query          # shape (N,)
        best_idx  = int(np.argmax(similarities))
        best_sim  = float(similarities[best_idx])
        confidence = round(max(0.0, min(1.0, best_sim)), 4)

        if confidence >= high_t:
            return RecognitionResult(
                student_id=student_ids[best_idx],
                confidence=confidence,
                status='high_confidence',
                face_bbox=bbox,
            )
        elif confidence >= low_t:
            return RecognitionResult(
                student_id=student_ids[best_idx],
                confidence=confidence,
                status='low_confidence',
                face_bbox=bbox,
            )
        else:
            return RecognitionResult(
                confidence=confidence,
                status='unknown',
                face_bbox=bbox,
            )
