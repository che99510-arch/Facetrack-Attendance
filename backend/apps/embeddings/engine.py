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

Selectable backends (env FACE_ENGINE_BACKEND):
  insightface (default) — buffalo pack, 512-D ArcFace. Most accurate;
    needs ~2GB RAM at load, so it cannot initialise on 512MB hosts.
  opencv — YuNet detection + SFace recognition, 128-D. ~39MB download,
    tens of MB RAM; LFW 99.60% at cosine ≥ 0.363. Trial / small-host
    backend. Templates are NOT interchangeable between backends —
    switching backends requires retraining (photos + roster carry over).
  stub — deterministic test double (DEBUG-gated, never production).
"""
from __future__ import annotations
import logging
import os
import shutil
import threading
import urllib.request
from pathlib import Path
import numpy as np
import cv2
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger('recognition')

FACE_SETTINGS = settings.FACE_RECOGNITION
EMBEDDING_CACHE_TTL = FACE_SETTINGS['EMBEDDING_CACHE_TTL']

# OpenCV DNN backend (YuNet detection + SFace recognition).
# ~39MB total download, tens of MB RAM — fits hosts where InsightFace packs
# (>150MB download, >512MB RAM at load) cannot initialise, e.g. Render free.
# Models: https://github.com/opencv/opencv_zoo (YuNet: MIT, SFace: Apache-2.0)
OPENCV_YUNET_FILENAME = 'face_detection_yunet_2023mar.onnx'
OPENCV_SFACE_FILENAME = 'face_recognition_sface_2021dec.onnx'
OPENCV_YUNET_URL = (
    'https://github.com/opencv/opencv_zoo/raw/main/models/'
    f'face_detection_yunet/{OPENCV_YUNET_FILENAME}')
OPENCV_SFACE_URL = (
    'https://github.com/opencv/opencv_zoo/raw/main/models/'
    f'face_recognition_sface/{OPENCV_SFACE_FILENAME}')
# Sanity floor: a truncated download must never be treated as a model.
OPENCV_YUNET_MIN_BYTES = 100_000      # real file ≈ 0.23MB
OPENCV_SFACE_MIN_BYTES = 30_000_000   # real file ≈ 37MB
OPENCV_EMBEDDING_DIM = 128
INSIGHTFACE_EMBEDDING_DIM = 512


def get_embedding_dim() -> int:
    """Active backend's embedding dimension (512 insightface/stub, 128 opencv)."""
    if FACE_SETTINGS.get('ENGINE_BACKEND') == 'opencv':
        return OPENCV_EMBEDDING_DIM
    return INSIGHTFACE_EMBEDDING_DIM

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


def _download_file(url: str, dest: Path, min_bytes: int, timeout: int = 180):
    """Download url → dest, verifying a minimum size. Retries once, then raises."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + '.part')
    last_err = None
    for attempt in (1, 2):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'FaceTrack/1.0'})
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, 'wb') as fh:
                shutil.copyfileobj(resp, fh)
            size = tmp.stat().st_size
            if size < min_bytes:
                raise IOError(f'downloaded {size} bytes, expected at least {min_bytes}')
            os.replace(tmp, dest)
            logger.info(f'Downloaded {dest.name} ({size / 1e6:.1f}MB)')
            return dest
        except Exception as exc:
            last_err = exc
            logger.warning(f'Model download attempt {attempt} failed for {url}: {exc}')
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
    raise RuntimeError(f'Could not download model {url}: {last_err}')


def _ensure_opencv_models() -> tuple:
    """Return (yunet_path, sface_path), downloading missing models on first use."""
    model_dir = Path(
        FACE_SETTINGS.get('MODEL_DIR') or '~/.facetrack_models').expanduser()
    yunet = model_dir / OPENCV_YUNET_FILENAME
    sface = model_dir / OPENCV_SFACE_FILENAME
    if not yunet.is_file() or yunet.stat().st_size < OPENCV_YUNET_MIN_BYTES:
        _download_file(
            FACE_SETTINGS.get('OPENCV_YUNET_URL') or OPENCV_YUNET_URL,
            yunet, OPENCV_YUNET_MIN_BYTES)
    if not sface.is_file() or sface.stat().st_size < OPENCV_SFACE_MIN_BYTES:
        _download_file(
            FACE_SETTINGS.get('OPENCV_SFACE_URL') or OPENCV_SFACE_URL,
            sface, OPENCV_SFACE_MIN_BYTES)
    return yunet, sface


class _OpenCVDNNApp:
    """InsightFace-compatible adapter over OpenCV YuNet + SFace.

    Exposes .get(img) → faces with .bbox (x1, y1, x2, y2) and
    .normed_embedding (128-D L2-normalised float32), so EmbeddingEngine,
    tasks and views stay backend-agnostic.
    """

    def __init__(self, detector, recognizer):
        self.detector = detector
        self.recognizer = recognizer

    def get(self, img):
        if img is None:
            return []
        h, w = img.shape[:2]
        self.detector.setInputSize((w, h))
        det = self.detector.detect(img)
        # Python bindings return faces directly; tolerate (retval, faces) too.
        faces = det[1] if isinstance(det, tuple) else det
        if faces is None or len(faces) == 0:
            return []
        out = []
        for row in faces:
            x, y, fw, fh = (float(v) for v in row[:4])
            aligned = self.recognizer.alignCrop(img, row)
            feat = self.recognizer.feature(aligned)
            vec = np.asarray(feat, dtype=np.float32).reshape(-1)
            norm = float(np.linalg.norm(vec))
            if norm > 1e-12:
                vec = vec / norm
            out.append(_StubFace(
                np.array([x, y, x + fw, y + fh], dtype=np.float32), vec))
        return out


def _get_insight_app():
    """Lazy-load the recognition app for the configured backend.

    insightface: FaceAnalysis buffalo pack (downloads ~159–326MB on first call).
    opencv: YuNet + SFace (~39MB on first call). stub: test double (DEBUG only).
    """
    global _insight_app
    if _insight_app is not None:
        return _insight_app
    with _insight_lock:
        if _insight_app is not None:   # double-checked locking
            return _insight_app
        if FACE_SETTINGS.get('ENGINE_BACKEND') == 'opencv':
            yunet_path, sface_path = _ensure_opencv_models()
            detector = cv2.FaceDetectorYN.create(
                str(yunet_path), '', (320, 320),
                score_threshold=0.6, nms_threshold=0.3, top_k=5000)
            recognizer = cv2.FaceRecognizerSF.create(str(sface_path), '')
            _insight_app = _OpenCVDNNApp(detector, recognizer)
            logger.info('OpenCV DNN backend initialised (YuNet + SFace, 128-D)')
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
    Generates backend-native L2-normalised embeddings from images
    (512-D ArcFace via insightface, 128-D via the opencv backend).
    Public API is identical to the old dlib EmbeddingEngine so the rest of
    the system (tasks, views) requires zero changes.
    """

    @staticmethod
    def generate_embedding_from_image(image_path: str) -> np.ndarray | None:
        """
        Generate an L2-normalised embedding from one image file.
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
        Generate a single averaged embedding from multiple photos.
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
        Cosine similarity between two L2-normalised vectors (any dimension,
        as long as both came from the same backend).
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
        Returns a list of face objects with .bbox + .normed_embedding.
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
# EmbeddingCache (unchanged — caches backend-native vectors)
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
