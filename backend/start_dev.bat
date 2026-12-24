@echo off
REM FaceTrack local development server
REM Daphne serves BOTH HTTP and WebSocket on port 8000.
REM This replaces "python manage.py runserver" for local dev.

echo Starting FaceTrack dev server on http://127.0.0.1:8000 ...
echo WebSocket support: ON (Daphne ASGI)
echo API docs: http://127.0.0.1:8000/api/docs/
echo.
echo Press Ctrl+C to stop.
echo.

.venv\Scripts\daphne -b 127.0.0.1 -p 8000 facetrack.asgi:application
