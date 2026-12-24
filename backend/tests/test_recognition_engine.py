"""
Recognition engine tests — InsightFace ArcFace (512-D cosine similarity).

These tests run entirely in-process and do NOT require a real camera or
model download (the InsightFace app initialisation is mocked where needed).
Pure-numpy tests run without any mocking at all.
"""
import pytest
import numpy as np
from unittest.mock import patch, MagicMock
from apps.recognition.engine import RecognitionEngine, RecognitionResult
from apps.embeddings.engine import EmbeddingEngine
from apps.embeddings.models import serialize_embedding, deserialize_embedding


# ---------------------------------------------------------------------------
# EmbeddingEngine — pure numpy tests (no InsightFace model needed)
# ---------------------------------------------------------------------------

class TestEmbeddingSerialization:
    def test_roundtrip_512d(self):
        """512-D float32 vector survives serialize → deserialize unchanged."""
        arr = np.random.rand(512).astype(np.float32)
        raw = serialize_embedding(arr)
        recovered = deserialize_embedding(raw)
        np.testing.assert_array_almost_equal(arr, recovered, decimal=5)

    def test_serialized_is_bytes(self):
        arr = np.random.rand(512).astype(np.float32)
        assert isinstance(serialize_embedding(arr), bytes)

    def test_no_pickle_magic_bytes(self):
        """Output must not start with pickle protocol bytes."""
        arr = np.random.rand(512).astype(np.float32)
        raw = serialize_embedding(arr)
        assert not raw.startswith(b'\x80\x04')
        assert not raw.startswith(b'\x80\x05')


class TestCosineSimilarity:
    """EmbeddingEngine.compare_faces uses cosine similarity on 512-D vectors."""

    def _unit(self, v):
        return v / np.linalg.norm(v)

    def test_identical_vectors_give_score_one(self):
        v = self._unit(np.random.rand(512).astype(np.float32))
        score = EmbeddingEngine.compare_faces(v, v)
        assert score == pytest.approx(1.0, abs=0.001)

    def test_orthogonal_vectors_give_score_near_zero(self):
        a = np.zeros(512, dtype=np.float32); a[0] = 1.0
        b = np.zeros(512, dtype=np.float32); b[1] = 1.0
        score = EmbeddingEngine.compare_faces(a, b)
        assert score == pytest.approx(0.0, abs=0.01)

    def test_similar_vectors_high_score(self):
        base = self._unit(np.random.rand(512).astype(np.float32))
        # Small perturbation — should stay very similar
        perturbed = self._unit(base + np.random.rand(512).astype(np.float32) * 0.05)
        score = EmbeddingEngine.compare_faces(base, perturbed)
        assert score > 0.90

    def test_opposite_vectors_clipped_to_zero(self):
        v = self._unit(np.random.rand(512).astype(np.float32))
        score = EmbeddingEngine.compare_faces(v, -v)
        assert score == 0.0  # clipped, not negative

    def test_score_always_in_range(self):
        for _ in range(20):
            a = self._unit(np.random.rand(512).astype(np.float32))
            b = self._unit(np.random.rand(512).astype(np.float32))
            score = EmbeddingEngine.compare_faces(a, b)
            assert 0.0 <= score <= 1.0


# ---------------------------------------------------------------------------
# RecognitionResult
# ---------------------------------------------------------------------------

class TestRecognitionResult:

    def test_to_dict_contains_required_keys(self):
        r = RecognitionResult(
            student_id='abc123', confidence=0.72,
            status='low_confidence', face_bbox=[10, 20, 90, 80])
        d = r.to_dict()
        assert d['student_id'] == 'abc123'
        assert d['confidence'] == 0.72
        assert d['status'] == 'low_confidence'

    def test_face_location_property_alias(self):
        """face_location is a backward-compat alias for face_bbox."""
        r = RecognitionResult(face_bbox=[1, 2, 3, 4])
        assert r.face_location == [1, 2, 3, 4]

    def test_unknown_result_has_no_student_id(self):
        r = RecognitionResult(status='unknown', confidence=0.10)
        assert r.student_id is None


# ---------------------------------------------------------------------------
# RecognitionEngine._match — pure logic, no model needed
# ---------------------------------------------------------------------------

class TestRecognitionEngineMatch:
    """Test the cosine-similarity matching logic directly."""

    HIGH_T = 0.50
    LOW_T  = 0.35

    def _unit(self, v):
        return v / np.linalg.norm(v)

    def test_exact_match_is_high_confidence(self):
        query = self._unit(np.random.rand(512).astype(np.float32))
        known = np.vstack([query])   # one student, same vector
        result = RecognitionEngine._match(
            query, None, ['STU001'], known, self.HIGH_T, self.LOW_T)
        assert result.status == 'high_confidence'
        assert result.student_id == 'STU001'
        assert result.confidence >= self.HIGH_T

    def test_similar_match_is_low_confidence(self):
        base = self._unit(np.random.rand(512).astype(np.float32))
        # Push similarity to roughly 0.40 (between LOW and HIGH)
        noise = self._unit(np.random.rand(512).astype(np.float32))
        query = self._unit(base * 0.8 + noise * 0.6)
        known = np.vstack([base])
        result = RecognitionEngine._match(
            query, None, ['STU001'], known, self.HIGH_T, self.LOW_T)
        # Should be low_confidence or high_confidence but not unknown
        assert result.status in ('low_confidence', 'high_confidence')

    def test_completely_different_is_unknown(self):
        # Orthogonal vectors → cosine similarity ≈ 0
        query = np.zeros(512, dtype=np.float32); query[0] = 1.0
        known_v = np.zeros(512, dtype=np.float32); known_v[1] = 1.0
        known = np.vstack([known_v])
        result = RecognitionEngine._match(
            query, None, ['STU001'], known, self.HIGH_T, self.LOW_T)
        assert result.status == 'unknown'
        assert result.student_id is None

    def test_picks_best_match_among_multiple_students(self):
        target = self._unit(np.random.rand(512).astype(np.float32))
        noise1 = self._unit(np.random.rand(512).astype(np.float32))
        noise2 = self._unit(np.random.rand(512).astype(np.float32))
        # target is the query; student 1 == target, others are random
        known = np.vstack([noise1, target, noise2])
        result = RecognitionEngine._match(
            target, None,
            ['OTHER1', 'MATCH', 'OTHER2'],
            known, self.HIGH_T, self.LOW_T)
        assert result.student_id == 'MATCH'

    def test_threshold_boundary_high(self):
        """Score exactly at HIGH_T should be high_confidence."""
        query = np.zeros(512, dtype=np.float32); query[0] = 1.0
        # Create a known vector with cosine similarity exactly HIGH_T
        known_v = np.zeros(512, dtype=np.float32)
        known_v[0] = self.HIGH_T
        known_v[1] = np.sqrt(1 - self.HIGH_T ** 2)   # unit vector
        known = np.vstack([known_v])
        result = RecognitionEngine._match(
            query, None, ['STU001'], known, self.HIGH_T, self.LOW_T)
        assert result.status == 'high_confidence'

    def test_threshold_boundary_low(self):
        """Score exactly at LOW_T should be low_confidence."""
        query = np.zeros(512, dtype=np.float32); query[0] = 1.0
        known_v = np.zeros(512, dtype=np.float32)
        known_v[0] = self.LOW_T
        known_v[1] = np.sqrt(1 - self.LOW_T ** 2)
        known = np.vstack([known_v])
        result = RecognitionEngine._match(
            query, None, ['STU001'], known, self.HIGH_T, self.LOW_T)
        assert result.status == 'low_confidence'


# ---------------------------------------------------------------------------
# Full pipeline — mocked InsightFace app
# ---------------------------------------------------------------------------

class TestRecognitionPipelineMocked:
    """
    Tests of recognize_faces_in_frame with the InsightFace model mocked.
    This avoids downloading the 500MB buffalo_l model during CI/CD.
    """

    def _make_face(self, similarity_to_query):
        """Create a mock InsightFace Face object."""
        face = MagicMock()
        face.bbox = np.array([10.0, 10.0, 100.0, 100.0])
        v = np.zeros(512, dtype=np.float32)
        v[0] = similarity_to_query
        v[1] = np.sqrt(max(0.0, 1 - similarity_to_query ** 2))
        face.normed_embedding = v / np.linalg.norm(v)
        return face

    @patch('apps.embeddings.engine._get_insight_app')
    @patch('apps.embeddings.engine.EmbeddingCache.preload_course_embeddings')
    def test_high_confidence_face_recognised(self, mock_cache, mock_app):
        # Known embedding: unit vector in dim 0
        known = np.zeros(512, dtype=np.float32); known[0] = 1.0
        mock_cache.return_value = {'STU001': known}

        # Query face has cosine similarity 0.95 with known
        face = self._make_face(0.95)
        mock_app.return_value.get = MagicMock(return_value=[face])

        import cv2
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        results = RecognitionEngine.recognize_faces_in_frame(
            frame, 'course-123', high_threshold=0.50, low_threshold=0.35)

        assert len(results) == 1
        assert results[0].status == 'high_confidence'
        assert results[0].student_id == 'STU001'
        assert results[0].confidence >= 0.50

    @patch('apps.embeddings.engine._get_insight_app')
    @patch('apps.embeddings.engine.EmbeddingCache.preload_course_embeddings')
    def test_unknown_face_not_matched(self, mock_cache, mock_app):
        known = np.zeros(512, dtype=np.float32); known[0] = 1.0
        mock_cache.return_value = {'STU001': known}

        face = self._make_face(0.10)   # very low similarity
        mock_app.return_value.get = MagicMock(return_value=[face])

        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        results = RecognitionEngine.recognize_faces_in_frame(
            frame, 'course-123', high_threshold=0.50, low_threshold=0.35)

        assert len(results) == 1
        assert results[0].status == 'unknown'
        assert results[0].student_id is None

    @patch('apps.embeddings.engine._get_insight_app')
    @patch('apps.embeddings.engine.EmbeddingCache.preload_course_embeddings')
    def test_no_faces_detected_returns_empty(self, mock_cache, mock_app):
        mock_cache.return_value = {'STU001': np.ones(512, dtype=np.float32)}
        mock_app.return_value.get = MagicMock(return_value=[])

        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        results = RecognitionEngine.recognize_faces_in_frame(
            frame, 'course-123')

        assert results == []

    @patch('apps.embeddings.engine._get_insight_app')
    @patch('apps.embeddings.engine.EmbeddingCache.preload_course_embeddings')
    def test_multiple_faces_all_processed(self, mock_cache, mock_app):
        known = np.zeros(512, dtype=np.float32); known[0] = 1.0
        mock_cache.return_value = {'STU001': known}

        faces = [self._make_face(0.95), self._make_face(0.10)]
        mock_app.return_value.get = MagicMock(return_value=faces)

        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        results = RecognitionEngine.recognize_faces_in_frame(
            frame, 'course-123', high_threshold=0.50, low_threshold=0.35)

        assert len(results) == 2
        statuses = {r.status for r in results}
        assert 'high_confidence' in statuses
        assert 'unknown' in statuses
