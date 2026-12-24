# FaceTrack Camera Edge Agent

Runs next to a classroom camera (USB webcam, laptop webcam, IP/RTSP camera)
on a Raspberry Pi or mini PC. It samples frames at 1–2 FPS, authenticates
with a camera API key, submits them to FaceTrack, and heartbeats camera
health every 30 seconds. All recognition runs on the server.

## Install (on the edge device)

    python -m venv .venv && .venv\Scripts\activate     # Windows
    # or: source .venv/bin/activate                      # Linux/Pi
    pip install requests opencv-python

Copy this folder (`edge_agent/`) to the device. It has no other dependencies.

## 1. Register the camera in FaceTrack

As school admin, open **Cameras → create**, assign it to the classroom,
then click **Issue Key**. Copy the `ftcam_…` token — it is shown once.

## 2. Run the agent

USB webcam (device 0):

    python capture.py --backend-url http://<facetrack-server>:8000 \
        --camera-id <uuid-from-dashboard> \
        --api-key ftcam_... \
        --source 0 --interval 2

IP / CCTV camera over RTSP:

    python capture.py --backend-url http://<facetrack-server>:8000 \
        --camera-id <uuid> --api-key ftcam_... \
        --source rtsp://user:pass@camera-ip/stream1

## How routing works

The agent never needs session or course IDs. For each submitted frame the
backend finds the ACTIVE session bound to that camera (explicit assignment
first, otherwise any active session in the camera's classroom) and runs the
InsightFace recognition pipeline against that session's course roster.

Responses:
- `202 queued` — frame accepted, recognition running
- `200 no_active_session` — camera authenticated, nothing to do right now
- `403` — invalid camera key (re-issue the key and restart the agent)

## Health monitoring

The agent posts a heartbeat every 30 s, which stamps
`health_status = online` and `last_heartbeat_at`. The Cameras dashboard
shows this, and cameras stop appearing online when an agent stops.

## Packaging as a single executable (optional)

On the edge device:

    pip install pyinstaller
    pyinstaller --onefile capture.py

The resulting `dist/capture.exe` (or Linux binary) runs without Python.
