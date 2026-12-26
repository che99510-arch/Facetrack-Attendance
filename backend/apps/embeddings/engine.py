"""
Face Embedding Engine — InsightFace ArcFace (512-D).

Replaces the previous dlib/face_recognition 128-D implementation.

Library licensing:
  insightface  (MIT) — github.com/deepinsight/insightface
  onnxruntime  (MIT) — github.com/microsoft/onnxruntime
  OpenCV       (Apache 2.0) — opencv.org

Model: buffalo_l (ArcFace R100)
  - Pretrained on MS1MV3, evaluated on LFW: ~99.8% accuracy
  - 512-D embeddings compared with cosine similarity
  - Downloads automatically on first use to ~/.insightface/models/
  - License: RC license for non-commercial; commercial use requires
    contacting the InsightFace team. See:
    https://github.com/deepinsight/insightface/tree/master/model_zoo

Confidence score mapping:
  cosine_similarity ∈ [-1, 1]
  We clip to [0, 1] and return directly.
  Thresholds (configurable via AttendancePolicy):
    ≥ 0.50  → high confidence (auto-accept)
    ≥ 0.35  → low confidence (pending verification)
    < 0.35  → unknown
"""
from __future__ import annotations
import logging
import threading
import numpy as np
import cv2
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger('recognition')

FACE_SETTINGS = settings.FACE_RECOGNITION
EMBEDDING_CACHE_TTL = FACE_SETTINGS['EMBEDDING_CACHE_TTL']

# InsightFace model dimensions
EMBEDDING_DIM = 512

# Thread lock — InsightFace FaceAnalysis is not thread-safe during initialisation
_insight_lock = threading.Lock()
_insight_app = None


class _StubFace:
    """Minimal Face stand-in: only .bbox + .normed_embedding (all the pipeline uses)."""
    __slots__ = ('bbox', 'normed_embedding')

    def __init__(self, bbox, normed_embedding):
        self.bbox = bbox
        self.normed_embedding = normed_embedding


class _StubApp:
    """Deterministic test double for FaceAnalysis (E2E/CI only, DEBUG-gated).

    Same pixels → same 512-D unit vector (proves the match path); different
    pixels → near-orthogonal vectors (proves the unknown path); a blank frame
    → no faces (proves the no-face path). Never touches the network.
    """

    def get(self, img):
        import hashlib
        if img is None:
            return []
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        if float(gray.std()) < 1e-3:
            return []  # blank frame → no face
        tiny = cv2.resize(gray, (32, 32))
        seed = int.from_bytes(hashlib.sha256(tiny.tobytes()).digest()[:4],
                              'big')
        rng = np.random.RandomState(seed)
        vec = rng.randn(512).astype(np.float32)
        vec /= float(np.linalg.norm(vec))
        h, w = gray.shape[:2]
        bbox = np.array([w * 0.3, h * 0.25, w * 0.7, h * 0.75],
                        dtype=np.float32)
        return [_StubFace(bbox, vec)]


def _get_insight_app():
    """Lazy-load the InsightFace FaceAnalysis app (downloads model on first call)."""
    global _insight_app
    if _insight_app is not None:
        return _insight_app
    with _insight_lock:
        if _insight_app is not None:   # double-checked locking
            return _insight_app
        if FACE_SETTINGS.get('ENGINE_BACKEND') == 'stub':
            if not settings.DEBUG:
                raise RuntimeError(
                    'FACE_ENGINE_BACKEND=stub is a test double and refuses '
                    'to run with DEBUG=False.')
            _insight_app = _StubApp()
            logger.warning('Recognition stub backend active (deterministic '
                           'test double — E2E/CI only, never production).')
            return _insight_app
        import insightface
        pack = FACE_SETTINGS['EMBEDDING_MODEL']
        app = insightface.app.FaceAnalysis(
            name=pack,
            providers=['CPUExecutionProvider'],
        )
        # ctx_id=-1 → CPU; det_size controls detection resolution
        app.prepare(ctx_id=-1, det_size=(640, 640))
        _insight_app = app
        logger.info(f'InsightFace FaceAnalysis ({pack}) initialised on CPU')
    return _insight_app


# ---------------------------------------------------------------------------
# EmbeddingEngine
# ---------------------------------------------------------------------------

class EmbeddingEngine:
    """
    Generates 512-D ArcFace embeddings from images.
    Public API is identical to the old dlib EmbeddingEngine so the rest of
    the system (tasks, views) requires zero changes.
    """

    @staticmethod
    def generate_embedding_from_image(image_path: str) -> np.ndarray | None:
        """
        Generate a 512-D L2-normalised embedding from one image file.
        Returns None if no face is detected.
        """
        try:
            app = _get_insight_app()
            img = cv2.imread(image_path)
            if img is None:
                logger.warning(f'Could not read image: {image_path}')
                return None

            # Resize if larger than the configured frame size
            max_w = FACE_SETTINGS['MAX_FRAME_WIDTH']
            max_h = FACE_SETTINGS['MAX_FRAME_HEIGHT']
            h, w = img.shape[:2]
            if w > max_w or h > max_h:
                scale = min(max_w / w, max_h / h)
                img = cv2.resize(img, (int(w * scale), int(h * scale)))

            faces = app.get(img)
            if not faces:
                logger.warning(f'No face detected in: {image_path}')
                return None

            # Use the largest face (closest to camera)
            face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
            embedding = face.normed_embedding.astype(np.float32)
            return embedding

        except Exception as e:
            logger.error(f'Error generating embedding from {image_path}: {e}')
            return None

    @staticmethod
    def generate_embeddings_from_photos(photo_paths: list[str]) -> np.ndarray | None:
        """
        Generate a single averaged 512-D embedding from multiple photos.
        Averaging across enrollment photos makes recognition more robust.
        """
        embeddings = []
        for path in photo_paths:
            emb = EmbeddingEngine.generate_embedding_from_image(path)
            if emb is not None:
                embeddings.append(emb)
        if not embeddings:
            return None
        avg = np.mean(embeddings, axis=0).astype(np.float32)
        # Re-normalise the averaged vector
        norm = np.linalg.norm(avg)
        if norm > 0:
            avg = avg / norm
        return avg

    @staticmethod
    def compare_faces(known: np.ndarray, unknown: np.ndarray) -> float:
        """
        Cosine similarity between two L2-normalised 512-D vectors.
        Returns 0.0–1.0 (1.0 = identical).
        """
        try:
            sim = float(np.dot(known, unknown))
            return round(max(0.0, min(1.0, sim)), 4)
        except Exception:
            return 0.0

    @staticmethod
    def detect_faces_in_frame(frame: np.ndarray) -> list:
        """
        Run face detection on a BGR frame.
        Returns a list of InsightFace Face objects.
        """
        try:
            app = _get_insight_app()
            return app.get(frame)
        except Exception as e:
            logger.error(f'Face detection error: {e}')
            return []

    # ── Legacy serialisation helpers (unchanged — storage format is the same) ──
    @staticmethod
    def serialize_embedding(arr: np.ndarray) -> bytes:
        from .models import serialize_embedding as _ser
        return _ser(arr)

    @staticmethod
    def deserialize_embedding(data: bytes) -> np.ndarray:
        from .models import deserialize_embedding as _deser
        return _deser(data)

    @staticmethod
    def l2_normalize(vec: np.ndarray) -> np.ndarray:
        """Return a unit L2-normalised float32 vector (safe for zero vectors)."""
        arr = np.asarray(vec, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        if norm > 1e-12:
            return arr / norm
        return arr


# ---------------------------------------------------------------------------
# EmbeddingCache (unchanged — now caches 512-D vectors instead of 128-D)
# ---------------------------------------------------------------------------

class EmbeddingCache:
    """
    Redis/LocMem-backed embedding cache for active recognition sessions.
    """

    @staticmethod
    def _cache_key(course_id: str) -> str:
        return f'embeddings_v2:course:{course_id}'   # v2 key avoids stale 128-D hits

    @staticmethod
    def preload_student_embeddings(student_ids) -> dict:
        """
        Load L2-normalised InsightFace embeddings for an explicit collection
        of student IDs (e.g. frozen SessionRosterSnapshot IDs).
        """
        from apps.embeddings.models import FaceEmbedding
        from collections import defaultdict

        id_list = [str(sid) for sid in student_ids if sid]
        if not id_list:
            return {}

        templates: dict = defaultdict(list)
        for emb in FaceEmbedding.objects.filter(
                student_id__in=id_list, is_active=True,
                student__is_active=True):
            try:
                vec = emb.get_vector()
                templates[str(emb.student_id)].append(vec)
            except Exception as e:
                logger.warning(f'Could not decrypt embedding {emb.id}: {e}')

        embeddings: dict = {}
        for sid, vecs in templates.items():
            avg = np.mean(vecs, axis=0).astype(np.float32)
            embeddings[sid] = EmbeddingEngine.l2_normalize(avg)
        return embeddings

    @staticmethod
    def preload_institution_non_roster_embeddings(institution_id, exclude_student_ids) -> dict:
        """
        Load L2-normalised InsightFace embeddings for active students in
        ``institution_id`` who are NOT in ``exclude_student_ids`` (Tier 2 check).
        """
        from apps.embeddings.models import FaceEmbedding
        from apps.students.models import Student
        from collections import defaultdict

        exclude_set = {str(sid) for sid in exclude_student_ids if sid}
        qs = Student.objects.filter(institution_id=institution_id, is_active=True)
        if exclude_set:
            qs = qs.exclude(id__in=list(exclude_set))
        candidate_ids = list(qs.values_list('id', flat=True))
        if not candidate_ids:
            return {}
        return EmbeddingCache.preload_student_embeddings(candidate_ids)

    @staticmethod
    def preload_course_embeddings(course_id: str) -> dict:
        """
        Returns {student_id: 512-D numpy float32 array} for all enrolled students.
        """
        cache_key = EmbeddingCache._cache_key(course_id)
        cached = cache.get(cache_key)
        if cached:
            logger.debug(f'Embedding cache HIT for course {course_id}')
            return cached

        logger.info(f'Loading InsightFace embeddings for course {course_id}')
        from apps.courses.models import CourseRegistration

        student_ids = list(CourseRegistration.objects.filter(
            course_id=course_id
        ).values_list('student_id', flat=True))

        embeddings = EmbeddingCache.preload_student_embeddings(student_ids)

        cache.set(cache_key, embeddings, EMBEDDING_CACHE_TTL)
        logger.info(f'Cached {len(embeddings)} InsightFace embeddings for course {course_id}')
        return embeddings

    @staticmethod
    def invalidate_course_cache(course_id: str):
        cache.delete(EmbeddingCache._cache_key(course_id))
        # Also invalidate legacy key
        cache.delete(f'embeddings:course:{course_id}')

    @staticmethod
    def invalidate_student_cache(student_id: str):
        from apps.courses.models import CourseRegistration
        for cid in CourseRegistration.objects.filter(
                student_id=student_id).values_list('course_id', flat=True):
            EmbeddingCache.invalidate_course_cache(str(cid))
