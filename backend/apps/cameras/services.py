"""
Camera abstraction service — supports webcam, mobile stream, IP camera
"""
import cv2
import logging

logger = logging.getLogger('facetrack')


class CameraTestService:
    @staticmethod
    def test_connection(camera):
        """Test if a camera source is accessible."""
        try:
            source = CameraTestService._get_source(camera)
            cap = cv2.VideoCapture(source)
            if cap.isOpened():
                ret, frame = cap.read()
                cap.release()
                if ret and frame is not None:
                    return {'status': 'ok', 'message': 'Camera accessible', 'camera_id': str(camera.id)}
                return {'status': 'error', 'message': 'Camera opened but no frame captured'}
            return {'status': 'error', 'message': 'Cannot open camera source'}
        except Exception as e:
            logger.error(f'Camera test failed for {camera.id}: {e}')
            return {'status': 'error', 'message': str(e)}

    @staticmethod
    def _get_source(camera):
        """Convert camera model to OpenCV source."""
        if camera.source_type == 'webcam':
            try:
                return int(camera.connection_string or '0')
            except ValueError:
                return 0
        # mobile_stream and ip_camera use URL directly
        return camera.connection_string


class CameraStreamManager:
    """
    Manages active camera streams for recognition sessions.
    Provides a unified interface regardless of camera type.
    """

    def __init__(self, camera):
        self.camera = camera
        self.cap = None

    def open(self):
        source = CameraTestService._get_source(self.camera)
        self.cap = cv2.VideoCapture(source)
        if not self.cap.isOpened():
            raise RuntimeError(f'Cannot open camera: {self.camera.name}')
        logger.info(f'Camera opened: {self.camera.name}')

    def read_frame(self):
        if self.cap is None:
            raise RuntimeError('Camera not opened')
        ret, frame = self.cap.read()
        if not ret:
            return None
        return frame

    def release(self):
        if self.cap:
            self.cap.release()
            self.cap = None
            logger.info(f'Camera released: {self.camera.name}')

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()
