"""
OpenCV DNN backend tests (YuNet detection + SFace recognition):
- Adapter maps YuNet rows to .bbox/.normed_embedding (InsightFace-compatible)
- Empty/None detections → no faces (never crashes the pipeline)
- Backend routing + embedding dimension per backend
- Model download helper: retries once, rejects truncated files
No network access: downloads and cv2 constructors are always mocked.
"""
import io
import numpy as np
import pytest
from unittest.mock import patch, MagicMock
from types import SimpleNamespace

import apps.embeddings.engine as eng
from apps.embeddings.engine import (
    _OpenCVDNNApp, get_embedding_dim, _ensure_opencv_models, _download_file,
)


def _yunet_row(x=10.0, y=20.0, w=100.0, h=120.0, score=0.99):
    row = np.zeros(15, dtype=np.float32)
    row[:4] = [x, y, w, h]
    row[14] = score
    return row


def _fake_detector(faces):
    det = MagicMock()
    det.detect.return_value = faces
    return det


def _fake_recognizer(vec):
    rec = MagicMock()
    rec.alignCrop.side_effect = lambda img, face: img
    rec.feature.side_effect = lambda aligned: np.array(vec, dtype=np.float32)
    return rec


@pytest.fixture
def bgr_image():
    return np.zeros((240, 320, 3), dtype=np.uint8)


class TestOpenCVDNNAdapter:
    def test_maps_row_to_bbox_and_normalised_embedding(self, bgr_image):
        vec = np.arange(128, dtype=np.float32) + 1.0
        app = _OpenCVDNNApp(
            _fake_detector(np.array([_yunet_row()])), _fake_recognizer(vec))
        faces = app.get(bgr_image)
        assert len(faces) == 1
        np.testing.assert_array_almost_equal(
            faces[0].bbox, np.array([10., 20., 110., 140.], dtype=np.float32))
        emb = faces[0].normed_embedding
        assert emb.shape == (128,) and emb.dtype == np.float32
        assert abs(float(np.linalg.norm(emb)) - 1.0) < 1e-5

    def test_none_image_returns_no_faces(self):
        app = _OpenCVDNNApp(_fake_detector(None), _fake_recognizer([]))
        assert app.get(None) == []

    def test_none_detection_returns_no_faces(self, bgr_image):
        app = _OpenCVDNNApp(_fake_detector(None), _fake_recognizer([]))
        assert app.get(bgr_image) == []

    def test_empty_detection_returns_no_faces(self, bgr_image):
        app = _OpenCVDNNApp(
            _fake_detector(np.zeros((0, 15), dtype=np.float32)),
            _fake_recognizer([]))
        assert app.get(bgr_image) == []

    def test_tuple_return_tolerated(self, bgr_image):
        det = _fake_detector((0, np.array([_yunet_row()])))
        vec = np.ones(128, dtype=np.float32)
        app = _OpenCVDNNApp(det, _fake_recognizer(vec))
        assert len(app.get(bgr_image)) == 1

    def test_detector_sized_to_input(self, bgr_image):
        det = _fake_detector(None)
        _OpenCVDNNApp(det, _fake_recognizer([])).get(bgr_image)
        det.setInputSize.assert_called_once_with((320, 240))

    def test_largest_face_wins_end_to_end(self, tmp_path):
        from PIL import Image
        img_path = tmp_path / 'face.jpg'
        Image.new('RGB', (16, 16), color='red').save(img_path, format='JPEG')
        small = SimpleNamespace(
            bbox=np.array([0., 0., 10., 10.], dtype=np.float32),
            normed_embedding=np.ones(128, dtype=np.float32))
        big = SimpleNamespace(
            bbox=np.array([0., 0., 100., 100.], dtype=np.float32),
            normed_embedding=np.zeros(128, dtype=np.float32))
        fake_app = SimpleNamespace(get=lambda img: [small, big])
        with patch('apps.embeddings.engine._get_insight_app',
                   return_value=fake_app):
            emb = eng.EmbeddingEngine.generate_embedding_from_image(
                str(img_path))
        np.testing.assert_array_equal(emb, big.normed_embedding)


class TestBackendRouting:
    def test_embedding_dim_per_backend(self, monkeypatch):
        monkeypatch.setitem(eng.FACE_SETTINGS, 'ENGINE_BACKEND', 'insightface')
        assert get_embedding_dim() == 512
        monkeypatch.setitem(eng.FACE_SETTINGS, 'ENGINE_BACKEND', 'opencv')
        assert get_embedding_dim() == 128
        monkeypatch.setitem(eng.FACE_SETTINGS, 'ENGINE_BACKEND', 'stub')
        assert get_embedding_dim() == 512

    def test_opencv_backend_builds_adapter(self, monkeypatch, tmp_path):
        import cv2
        monkeypatch.setitem(eng.FACE_SETTINGS, 'ENGINE_BACKEND', 'opencv')
        monkeypatch.setattr(eng, '_insight_app', None)
        det, rec = MagicMock(), MagicMock()
        with patch('apps.embeddings.engine._ensure_opencv_models',
                   return_value=(tmp_path / 'y.onnx', tmp_path / 's.onnx')), \
             patch.object(cv2.FaceDetectorYN, 'create', return_value=det), \
             patch.object(cv2.FaceRecognizerSF, 'create', return_value=rec):
            app = eng._get_insight_app()
        assert isinstance(app, _OpenCVDNNApp)
        assert app.detector is det and app.recognizer is rec


class TestModelDownload:
    def test_ensure_skips_present_models(self, monkeypatch, tmp_path):
        monkeypatch.setitem(eng.FACE_SETTINGS, 'MODEL_DIR', str(tmp_path))
        monkeypatch.setattr(eng, 'OPENCV_YUNET_MIN_BYTES', 4)
        monkeypatch.setattr(eng, 'OPENCV_SFACE_MIN_BYTES', 4)
        (tmp_path / eng.OPENCV_YUNET_FILENAME).write_bytes(b'y' * 8)
        (tmp_path / eng.OPENCV_SFACE_FILENAME).write_bytes(b's' * 8)
        with patch('apps.embeddings.engine._download_file') as dl_mock:
            yunet, sface = _ensure_opencv_models()
        dl_mock.assert_not_called()
        assert yunet.name == eng.OPENCV_YUNET_FILENAME

    def test_ensure_downloads_missing_models(self, monkeypatch, tmp_path):
        monkeypatch.setitem(eng.FACE_SETTINGS, 'MODEL_DIR', str(tmp_path))
        with patch('apps.embeddings.engine._download_file') as dl_mock:
            _ensure_opencv_models()
        assert dl_mock.call_count == 2

    def test_download_rejects_truncated_file(self, tmp_path):
        import urllib.request
        dest = tmp_path / 'model.onnx'

        class _Resp:
            def __enter__(self): return io.BytesIO(b'tiny')
            def __exit__(self, *a): return False

        with patch.object(urllib.request, 'urlopen', return_value=_Resp()):
            with pytest.raises(RuntimeError, match='Could not download'):
                _download_file('https://example.com/m.onnx', dest,
                               min_bytes=1_000_000)
        assert not dest.exists()

    def test_download_failure_raises_after_retry(self, tmp_path):
        import urllib.request
        with patch.object(urllib.request, 'urlopen',
                          side_effect=IOError('net down')) as url_mock:
            with pytest.raises(RuntimeError, match='net down'):
                _download_file('https://example.com/m.onnx',
                               tmp_path / 'm.onnx', min_bytes=10)
        assert url_mock.call_count == 2  # initial attempt + one retry

    def test_download_success_writes_file(self, tmp_path):
        import urllib.request
        dest = tmp_path / 'model.onnx'
        payload = b'x' * 64

        class _Resp:
            def __enter__(self): return io.BytesIO(payload)
            def __exit__(self, *a): return False

        with patch.object(urllib.request, 'urlopen', return_value=_Resp()):
            out = _download_file('https://example.com/m.onnx', dest,
                                 min_bytes=10)
        assert out == dest and dest.read_bytes() == payload
