"""
Face Recognition Engine — InsightFace ArcFace (512-D L2-normalised cosine similarity).

Phase 4 enhancements:
  - Strict L2-normalisation on both query and gallery vectors before dot-product
    cosine similarity.
  - Top-1 vs Top-2 cosine margin verification to prevent ambiguous auto-matches
    (e.g. similar twins/siblings).
  - Three-tier roster-scoped matching against the frozen SessionRosterSnapshot:
      Tier 1 (tier1_enrolled)   — student enrolled in frozen session roster
      Tier 2 (tier2_unenrolled) — institution student NOT in frozen roster (flagged)
      Tier 3 (tier3_unknown)    — below similarity or margin thresholds -> unknown

Backward compatible with existing callers of ``recognize_faces_in_frame`` and
``_match(query, bbox, student_ids, known_vectors, high_t, low_t)``.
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
_DEFAULT_MARGIN = FACE_SETTINGS.get('MATCH_MARGIN_THRESHOLD', 0.05)


class RecognitionResult:
    """
    Result of recognising one face in a frame.

    status values:
      'high_confidence'  — confident Tier-1 enrolled match, auto-accept
      'low_confidence'   — uncertain or ambiguous-margin Tier-1 match, verification queue
      'unenrolled'       — Tier-2 match: recognised institution student outside frozen roster
      'unknown'          — Tier-3: no reliable match above similarity/margin thresholds
    """

    def __init__(self, student_id=None, confidence=0.0,
                 status='unknown', face_bbox=None,
                 match_tier='tier3_unknown', margin=0.0,
                 second_best_confidence=0.0, enrolled_in_roster=False,
                 candidate_student_id=None):
        self.student_id = student_id
        self.confidence = confidence
        self.status = status
        self.face_bbox = face_bbox   # (x1, y1, x2, y2) from InsightFace
        self.match_tier = match_tier
        self.margin = margin
        self.second_best_confidence = second_best_confidence
        self.enrolled_in_roster = enrolled_in_roster
        self.candidate_student_id = candidate_student_id

    # Keep old attribute name so existing consumers don't break
    @property
    def face_location(self):
        return self.face_bbox

    def to_dict(self):
        return {
            'student_id': self.student_id,
            'confidence': self.confidence,
            'status': self.status,
            'face_bbox': self.face_bbox,
            'match_tier': self.match_tier,
            'margin': self.margin,
            'second_best_confidence': self.second_best_confidence,
            'enrolled_in_roster': self.enrolled_in_roster,
            'candidate_student_id': self.candidate_student_id,
        }


class RecognitionEngine:
    """
    Context-aware 3-tier recognition pipeline.
    Tier 1 checks enrolled students from the frozen SessionRosterSnapshot first;
    Tier 2 flags same-institution students outside the frozen roster;
    Tier 3 classifies everything else as unknown.
    """

    @staticmethod
    def l2_normalize(vec: np.ndarray) -> np.ndarray:
        """L2-normalise a 1-D vector to unit norm (zero-vector safe)."""
        arr = np.asarray(vec, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        if norm > 1e-12:
            return arr / norm
        return arr

    @staticmethod
    def _l2_normalize_matrix(vectors: np.ndarray) -> np.ndarray:
        """Row-wise L2-normalise a 2-D (N, D) float32 matrix."""
        mat = np.asarray(vectors, dtype=np.float32)
        if mat.ndim == 1:
            mat = mat.reshape(1, -1)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        safe_norms = np.where(norms > 1e-12, norms, 1.0)
        return mat / safe_norms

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
    def get_roster_student_ids(session) -> set[str]:
        """
        Return the set of enrolled student UUID strings for ``session``.
        Prefers the frozen ``SessionRosterSnapshot``; falls back to active
        ``CourseRegistration`` only for legacy sessions without a snapshot.
        """
        from apps.sessions.services import SessionRosterService
        from apps.courses.models import CourseRegistration

        frozen = SessionRosterService.get_frozen_students(session)
        if frozen is not None:
            return {str(s.student_id) for s in frozen}
        if session.course_id:
            return {
                str(sid) for sid in CourseRegistration.objects.filter(
                    course_id=session.course_id,
                    institution_id=session.institution_id,
                    status='enrolled',
                ).values_list('student_id', flat=True)
            }
        return set()

    @staticmethod
    def recognize_faces_for_session(
        frame: np.ndarray,
        session,
        high_threshold: float = None,
        low_threshold: float = None,
        margin_threshold: float = None,
        include_institution_fallback: bool = True,
    ) -> list[RecognitionResult]:
        """
        Three-tier roster-scoped InsightFace matching against the frozen
        ``SessionRosterSnapshot`` for ``session``:
          - Tier 1: enrolled students in frozen snapshot
          - Tier 2: same-institution students NOT in frozen snapshot (flagged unenrolled)
          - Tier 3: unknown
        """
        from apps.attendance.models import AttendancePolicy

        policy = AttendancePolicy.for_session(session)
        high_t = (high_threshold if high_threshold is not None
                  else policy.high_confidence_threshold)
        low_t = (low_threshold if low_threshold is not None
                 else policy.low_confidence_threshold)
        margin_t = (margin_threshold if margin_threshold is not None
                    else getattr(policy, 'match_margin_threshold', _DEFAULT_MARGIN))
        do_tier2 = (include_institution_fallback
                    and getattr(policy, 'flag_unenrolled_matches', True))

        results: list[RecognitionResult] = []
        try:
            frame = RecognitionEngine.preprocess_frame(frame)
            faces = EmbeddingEngine.detect_faces_in_frame(frame)
            if not faces:
                return results

            # Tier 1 gallery: strictly the frozen SessionRosterSnapshot
            enrolled_ids = RecognitionEngine.get_roster_student_ids(session)
            roster_embeddings = EmbeddingCache.preload_student_embeddings(enrolled_ids)

            # Tier 2 gallery: other active institution students NOT in frozen snapshot
            inst_embeddings = {}
            if do_tier2:
                inst_embeddings = EmbeddingCache.preload_institution_non_roster_embeddings(
                    session.institution_id, enrolled_ids
                )

            t1_ids = list(roster_embeddings.keys())
            t1_vecs = (np.stack([RecognitionEngine.l2_normalize(v) for v in roster_embeddings.values()])
                       if t1_ids else None)

            t2_ids = list(inst_embeddings.keys())
            t2_vecs = (np.stack([RecognitionEngine.l2_normalize(v) for v in inst_embeddings.values()])
                       if t2_ids else None)

            for face in faces:
                bbox = face.bbox.astype(int).tolist() if face.bbox is not None else None
                if face.normed_embedding is None:
                    results.append(RecognitionResult(
                        face_bbox=bbox, status='unknown', match_tier='tier3_unknown'))
                    continue

                query = RecognitionEngine.l2_normalize(face.normed_embedding.astype(np.float32))

                # ── Tier 1: enrolled frozen roster ──────────────────────────
                t1_res = None
                if t1_ids:
                    t1_res = RecognitionEngine._match(
                        query, bbox, t1_ids, t1_vecs, high_t, low_t,
                        margin_threshold=margin_t,
                        enrolled_ids=enrolled_ids,
                        match_tier_label='tier1_enrolled',
                        return_unenrolled_status=False,
                    )
                    if t1_res.student_id is not None and t1_res.status in ('high_confidence', 'low_confidence'):
                        results.append(t1_res)
                        continue

                # ── Tier 2: institution-wide unenrolled check (flag!) ───────
                if t2_ids:
                    t2_res = RecognitionEngine._match(
                        query, bbox, t2_ids, t2_vecs, high_t, low_t,
                        margin_threshold=margin_t,
                        enrolled_ids=set(),
                        match_tier_label='tier2_unenrolled',
                        return_unenrolled_status=True,
                    )
                    if t2_res.student_id is not None and t2_res.status == 'unenrolled':
                        results.append(t2_res)
                        continue
                    best_unknown = t2_res
                else:
                    best_unknown = t1_res

                # ── Tier 3: unknown face ────────────────────────────────────
                results.append(RecognitionResult(
                    student_id=None,
                    confidence=best_unknown.confidence if best_unknown else 0.0,
                    status='unknown',
                    face_bbox=bbox,
                    match_tier='tier3_unknown',
                    margin=best_unknown.margin if best_unknown else 0.0,
                    second_best_confidence=best_unknown.second_best_confidence if best_unknown else 0.0,
                    enrolled_in_roster=False,
                ))
        except Exception as e:
            logger.error(f'Session recognition pipeline error for session {session.id}: {e}')

        return results

    @staticmethod
    def recognize_faces_in_frame(
        frame: np.ndarray,
        course_id: str,
        high_threshold: float = None,
        low_threshold: float = None,
        session=None,
        margin_threshold: float = 0.0,
    ) -> list[RecognitionResult]:
        """
        Main recognition pipeline.
        When ``session`` is provided, runs the 3-tier roster-scoped pipeline
        against the frozen ``SessionRosterSnapshot``. Otherwise runs legacy
        course-scoped matching (backward compatible with existing callers).
        """
        if session is not None:
            return RecognitionEngine.recognize_faces_for_session(
                frame=frame,
                session=session,
                high_threshold=high_threshold,
                low_threshold=low_threshold,
                margin_threshold=margin_threshold if margin_threshold > 0 else None,
            )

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
                    query, bbox, student_ids, known_vectors, high_t, low_t,
                    margin_threshold=margin_threshold,
                )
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
        margin_threshold: float = 0.0,
        enrolled_ids=None,
        match_tier_label: str = '',
        return_unenrolled_status: bool = False,
    ) -> RecognitionResult:
        """
        L2-normalised cosine similarity match with top-1 vs top-2 margin check.
        """
        if not student_ids or known_vectors is None or len(known_vectors) == 0:
            return RecognitionResult(
                student_id=None, confidence=0.0, status='unknown',
                face_bbox=bbox, match_tier='tier3_unknown')

        q_norm = RecognitionEngine.l2_normalize(query)
        mat_norm = RecognitionEngine._l2_normalize_matrix(known_vectors)

        # Vectorised cosine similarities in [0, 1]
        raw_sims = mat_norm @ q_norm
        sims = np.clip(raw_sims, 0.0, 1.0)

        best_idx = int(np.argmax(sims))
        best_sim = float(sims[best_idx])
        confidence = round(max(0.0, min(1.0, best_sim)), 4)

        if len(sims) >= 2:
            # Second best distinct candidate
            if best_idx == 0:
                second_sim = float(np.max(sims[1:]))
            elif best_idx == len(sims) - 1:
                second_sim = float(np.max(sims[:-1]))
            else:
                second_sim = float(max(np.max(sims[:best_idx]), np.max(sims[best_idx + 1:])))
        else:
            second_sim = 0.0

        second_best = round(max(0.0, min(1.0, second_sim)), 4)
        margin = round(max(0.0, best_sim - second_sim), 4)

        best_student_id = student_ids[best_idx]
        is_enrolled = True if enrolled_ids is None else (str(best_student_id) in enrolled_ids)
        tier = match_tier_label or ('tier1_enrolled' if is_enrolled else 'tier2_unenrolled')

        # Below low confidence threshold -> Tier 3 unknown
        if confidence < low_t:
            return RecognitionResult(
                student_id=None,
                confidence=confidence,
                status='unknown',
                face_bbox=bbox,
                match_tier='tier3_unknown',
                margin=margin,
                second_best_confidence=second_best,
                enrolled_in_roster=False,
            )

        # Margin ambiguity check (only active when margin_threshold > 0 and >= 2 candidates)
        margin_failed = (
            margin_threshold > 0
            and len(student_ids) >= 2
            and margin < margin_threshold
        )
        severe_margin_ambiguity = (
            margin_failed and margin < (margin_threshold / 2.0)
        )

        if severe_margin_ambiguity:
            # Indistinguishable top-1 vs top-2 -> reject to Tier 3 unknown
            return RecognitionResult(
                student_id=None,
                confidence=confidence,
                status='unknown',
                face_bbox=bbox,
                match_tier='tier3_unknown',
                margin=margin,
                second_best_confidence=second_best,
                enrolled_in_roster=False,
            )

        # Tier 2 unenrolled flag (matched in institution outside frozen roster)
        if return_unenrolled_status or not is_enrolled:
            return RecognitionResult(
                student_id=best_student_id,
                confidence=confidence,
                status='unenrolled',
                face_bbox=bbox,
                match_tier='tier2_unenrolled',
                margin=margin,
                second_best_confidence=second_best,
                enrolled_in_roster=False,
                candidate_student_id=best_student_id,
            )

        # Tier 1 enrolled match
        if confidence >= high_t and not margin_failed:
            return RecognitionResult(
                student_id=best_student_id,
                confidence=confidence,
                status='high_confidence',
                face_bbox=bbox,
                match_tier=tier,
                margin=margin,
                second_best_confidence=second_best,
                enrolled_in_roster=True,
                candidate_student_id=best_student_id,
            )

        # Borderline similarity OR borderline margin -> verification queue
        return RecognitionResult(
            student_id=best_student_id,
            confidence=confidence,
            status='low_confidence',
            face_bbox=bbox,
            match_tier=tier,
            margin=margin,
            second_best_confidence=second_best,
            enrolled_in_roster=True,
            candidate_student_id=best_student_id,
        )
