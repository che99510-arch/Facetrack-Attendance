# FaceTrack Deployment Guide

## Docker-Based Deployment Architecture

```
                    ┌─────────────────┐
                    │   Nginx (443)   │  ← HTTPS Reverse Proxy
                    └────────┬────────┘
                             │
              ┌──────────────┼──────────────┐
              │              │              │
     ┌────────▼──────┐ ┌─────▼──────┐ ┌───▼──────────┐
     │ Django Backend│ │  React     │ │  Django      │
     │ (Gunicorn)    │ │  Frontend  │ │  Channels    │
     │ Port 8000     │ │  Port 3000 │ │  (Daphne)    │
     └───────┬───────┘ └────────────┘ └──────────────┘
             │
    ┌────────┼────────┐
    │        │        │
┌───▼──┐ ┌──▼───┐ ┌──▼──────────┐
│ PG   │ │Redis │ │Celery Worker│
│ DB   │ │Cache │ │(Recognition)│
└──────┘ └──────┘ └─────────────┘
```

## Services

| Service | Image | Port | Purpose |
|---|---|---|---|
| nginx | nginx:alpine | 80, 443 | Reverse proxy, SSL termination |
| backend | facetrack-backend | 8000 | Django REST API |
| daphne | facetrack-backend | 8001 | WebSocket server |
| frontend | facetrack-frontend | 3000 | React dashboard |
| postgres | postgres:15 | 5432 | Primary database |
| redis | redis:7-alpine | 6379 | Cache + message broker |
| celery_worker | facetrack-backend | - | Recognition task workers |
| celery_beat | facetrack-backend | - | Scheduled task scheduler |
| flower | mher/flower | 5555 | Celery monitoring |

## Local Development & Headless Linux Notes

- **OpenCV headless wheel**: `backend/requirements.txt` installs `insightface==2.1`, which pulls GUI `opencv-python`. On headless Linux servers or container sandboxes without `libGL.so.1`, replace it after `pip install -r backend/requirements.txt`:
  ```bash
  pip uninstall -y opencv-python && pip install --force-reinstall --no-deps opencv-python-headless==4.10.0.84
  ```
- **Frontend install workaround**: `frontend/package-lock.json` is intentionally left untouched for now; run `npm install --no-package-lock --no-audit --no-fund` inside `frontend/` before running `npm start`, `npm test -- --watchAll=false`, or `npm run build`.

## Environment Variables

See `.env.example` for all required variables.

## SSL Configuration

Place SSL certificates in `nginx/ssl/`:
- `cert.pem`
- `key.pem`

For development, use self-signed certificates.
For production, use Let's Encrypt via Certbot.

## Scaling Workers

```bash
# Scale recognition workers
docker-compose up --scale celery_worker=4

# Scale for high load
docker-compose up --scale celery_worker=8
```

## Health Checks

```bash
# Check all services
docker-compose ps

# Backend health
curl https://localhost/api/v1/health/

# WebSocket health
wscat -c wss://localhost/ws/health/
```

## Backup Strategy

```bash
# Database backup
docker-compose exec postgres pg_dump -U facetrack facetrack_db > backup.sql

# Media files backup
tar -czf media_backup.tar.gz media/
```
