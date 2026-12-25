"""
FaceTrack Camera Edge Agent — Phase C6.

A standalone program that runs next to a classroom camera (USB webcam,
laptop webcam, or RTSP/IP camera) on a Raspberry Pi / mini PC. It:

  1. Captures frames from the camera at a configured sampling interval
     (default every 2 s — the spec's 1–2 FPS target), NOT at full video FPS.
  2. Encodes each sampled frame as JPEG/base64.
  3. Authenticates with the camera's FaceTrack API key (issued by the
     school admin from the Cameras dashboard — shown exactly once).
  4. POSTs frames to /api/v1/cameras/submit-frame/. The backend resolves
     which active session the camera belongs to, so the agent never needs
     to know session or course details.
  5. Sends a heartbeat every 30 s so the health monitor marks the camera
     ONLINE, and OFFLINE automatically if heartbeats stop. Heartbeats
     include throughput telemetry (frames submitted in the trailing
     minute) and the agent version for the Devices fleet dashboard.

The heavy recognition inference runs on the FaceTrack server — this agent
only captures, samples, and submits. It has no Django dependencies:
runs anywhere with `pip install requests opencv-python` (plus numpy).

Usage:
    python capture.py --backend-url http://<server>:8000 \
        --camera-id <uuid> --api-key <ftcam_...> \
        [--source 0]            # USB webcam index, or
        [--source rtsp://user:pass@cam-ip/stream] \
        [--interval 2] [--heartbeat-interval 30]
"""
from __future__ import annotations

import argparse
import base64
import logging
import signal
import sys
import threading
import time
from dataclasses import dataclass, field

import cv2
import requests

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%H:%M:%S')
log = logging.getLogger('facetrack.agent')

FRAME_JPEG_QUALITY = 80
MAX_BACKOFF_SECONDS = 60
AGENT_VERSION = '1.1.0'
FPM_WINDOW_SECONDS = 60.0


@dataclass
class AgentConfig:
    backend_url: str = 'http://localhost:8000'
    camera_id: str = ''
    api_key: str = ''
    source: str = '0'                      # device index OR rtsp/http URL
    interval: float = 2.0                  # seconds between sampled frames
    heartbeat_interval: float = 30.0       # seconds between heartbeats
    timeout: float = 15.0                  # HTTP timeout per request
    # runtime
    stop_event: threading.Event = field(default_factory=threading.Event)

    def __post_init__(self):
        self.backend_url = self.backend_url.rstrip('/')


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested without a camera or network)
# ---------------------------------------------------------------------------

def encode_frame(frame, jpeg_quality: int = FRAME_JPEG_QUALITY) -> str:
    """Encode an OpenCV BGR frame to a base64 JPEG string."""
    ok, buf = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
    if not ok:
        raise ValueError('JPEG encoding failed')
    return base64.b64encode(buf.tobytes()).decode('ascii')


def build_submit_payload(camera_id: str, frame_b64: str) -> dict:
    return {
        'camera_id': camera_id,
        'frame': frame_b64,
        'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }


def build_heartbeat_payload(camera_id: str, frames_per_minute: int = 0,
                            agent_version: str = AGENT_VERSION) -> dict:
    """Heartbeat payload with throughput telemetry (agent 1.1.0+)."""
    return {
        'camera_id': camera_id,
        'frames_per_minute': max(0, int(frames_per_minute or 0)),
        'agent_version': agent_version or AGENT_VERSION,
    }


def source_to_capture_arg(source: str):
    """Map the CLI --source value to a cv2.VideoCapture argument."""
    try:
        return int(source)          # '0' → 0 (local USB webcam)
    except ValueError:
        return source               # rtsp://… or http://… URL


class EdgeAgent:
    """Captures frames from one camera and submits them to FaceTrack."""

    def __init__(self, config: AgentConfig):
        self.config = config
        self.session = requests.Session()
        self.session.headers.update({'X-Camera-Key': config.api_key})
        self.cap = None
        self.consecutive_failures = 0
        self._heartbeat_stop = threading.Event()
        # monotonic timestamps of successful frame submits (trailing window
        # for frames-per-minute telemetry)
        self._submit_times: list = []

    # ── HTTP ────────────────────────────────────────────────────────────────

    def submit_frame(self, frame_b64: str) -> dict:
        url = f'{self.config.backend_url}/api/v1/cameras/submit-frame/'
        payload = build_submit_payload(self.config.camera_id, frame_b64)
        r = self.session.post(url, json=payload, timeout=self.config.timeout)
        r.raise_for_status()
        return r.json()

    def current_fpm(self) -> int:
        """Frames submitted in the trailing 60 s window."""
        cutoff = time.monotonic() - FPM_WINDOW_SECONDS
        self._submit_times = [t for t in self._submit_times if t >= cutoff]
        return len(self._submit_times)

    def send_heartbeat(self) -> bool:
        url = f'{self.config.backend_url}/api/v1/cameras/{self.config.camera_id}/heartbeat/'
        payload = build_heartbeat_payload(
            self.config.camera_id,
            frames_per_minute=self.current_fpm(),
            agent_version=AGENT_VERSION,
        )
        try:
            r = self.session.post(url, json=payload, timeout=self.config.timeout)
            r.raise_for_status()
            return True
        except requests.RequestException as e:
            log.warning(f'Heartbeat failed: {e}')
            return False

    # ── Capture lifecycle ────────────────────────────────────────────────────

    def open_camera(self) -> bool:
        try:
            self.cap = cv2.VideoCapture(source_to_capture_arg(self.config.source))
            if not self.cap.isOpened():
                log.error(f'Cannot open camera source: {self.config.source}')
                return False
            log.info(f'Camera opened: {self.config.source}')
            return True
        except Exception as e:
            log.error(f'Camera open error: {e}')
            return False

    def read_frame(self):
        if self.cap is None:
            return None
        ok, frame = self.cap.read()
        return frame if ok and frame is not None else None

    def close_camera(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    # ── Loops ────────────────────────────────────────────────────────────────

    def heartbeat_loop(self):
        """Background thread — keeps camera health ONLINE while the agent runs."""
        interval = self.config.heartbeat_interval
        while not self._heartbeat_stop.is_set():
            self.send_heartbeat()
            self._heartbeat_stop.wait(interval)
        self._heartbeat_stop.clear()

    def capture_loop(self):
        """Main loop — sample one frame every `interval` seconds and submit it."""
        if not self.open_camera():
            return
        next_capture = 0.0
        try:
            while not self.config.stop_event.is_set():
                now = time.monotonic()
                if now >= next_capture:
                    next_capture = now + self.config.interval
                    self._capture_and_submit_once()
                # small sleep keeps Ctrl+C responsive between samples
                self.config.stop_event.wait(0.2)
        finally:
            self.close_camera()

    def _capture_and_submit_once(self):
        frame = self.read_frame()
        if frame is None:
            log.warning('No frame from camera this cycle')
            return
        try:
            frame_b64 = encode_frame(frame)
            result = self.submit_frame(frame_b64)
            self.consecutive_failures = 0
            self._submit_times.append(time.monotonic())
            status = result.get('status')
            if status == 'no_active_session':
                log.debug('No active session; frame not needed right now')
            else:
                log.info(f'Frame submitted → {status}')
        except requests.RequestException as e:
            self.consecutive_failures += 1
            backoff = min(2 ** self.consecutive_failures, MAX_BACKOFF_SECONDS)
            log.warning(
                f'Submit failed ({self.consecutive_failures}x): {e} — '
                f'retrying with {backoff}s backoff')
            time.sleep(backoff)
        except ValueError as e:
            log.error(f'Frame encode error: {e}')

    # ── Entry point ──────────────────────────────────────────────────────────

    def run(self):
        log.info(
            f'FaceTrack edge agent v{AGENT_VERSION} starting — '
            f'camera={self.config.camera_id} '
            f'source={self.config.source} interval={self.config.interval}s '
            f'backend={self.config.backend_url}')

        hb = threading.Thread(target=self.heartbeat_loop, daemon=True)
        hb.start()

        def _handle_sigint(_sig, _frm):
            log.info('Shutdown requested')
            self.config.stop_event.set()
            self._heartbeat_stop.set()
        signal.signal(signal.SIGINT, _handle_sigint)
        signal.signal(signal.SIGTERM, _handle_sigint)

        self.capture_loop()
        self._heartbeat_stop.set()
        hb.join(timeout=2)
        log.info('Edge agent stopped')


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv=None) -> AgentConfig:
    p = argparse.ArgumentParser(
        description='FaceTrack camera edge agent — samples a camera and '
                    'submits frames to the FaceTrack attendance backend.')
    p.add_argument('--backend-url', required=True,
                   help='FaceTrack base URL, e.g. http://10.0.0.5:8000')
    p.add_argument('--camera-id', required=True,
                   help='UUID of the registered CameraSource')
    p.add_argument('--api-key', required=True,
                   help='Camera API key (ftcam_…) issued by the school admin')
    p.add_argument('--source', default='0',
                   help='USB webcam index (e.g. 0) or RTSP/http stream URL')
    p.add_argument('--interval', type=float, default=2.0,
                   help='Seconds between sampled frames (default 2)')
    p.add_argument('--heartbeat-interval', type=float, default=30.0,
                   help='Seconds between heartbeats (default 30)')
    p.add_argument('--timeout', type=float, default=15.0,
                   help='HTTP timeout per request (default 15s)')
    args = p.parse_args(argv)
    return AgentConfig(
        backend_url=args.backend_url,
        camera_id=args.camera_id,
        api_key=args.api_key,
        source=args.source,
        interval=args.interval,
        heartbeat_interval=args.heartbeat_interval,
        timeout=args.timeout,
    )


def main():
    config = parse_args()
    EdgeAgent(config).run()


if __name__ == '__main__':
    main()
