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

## Production Email (Render Free blocks SMTP)

Hosts that block outbound SMTP (25/465/587) — e.g. Render's free tier —
cannot use Django's SMTP backend. FaceTrack ships an HTTP email backend
(`facetrack.email_backend.ESPEmailBackend`, stdlib-only, no SDK) that
delivers every transactional email (welcome, password reset, approval
notices, alerts) through an email API provider:

```bash
EMAIL_BACKEND=facetrack.email_backend.ESPEmailBackend
FACETRACK_EMAIL_PROVIDER=resend        # or: brevo
FACETRACK_EMAIL_API_KEY=re_...         # Resend or Brevo API key
DEFAULT_FROM_EMAIL=noreply@yourdomain  # must be a verified sender/domain
EMAIL_TIMEOUT=30
```

- **Resend (recommended):** free tier 100 emails/day, full API, card
  required. `https://resend.com`
- **Brevo (alternate):** free tier 300 emails/day; free emails carry a
  "Sent with Brevo" badge. `https://www.brevo.com`

Verify the sender domain in the provider dashboard before sending — both
providers restrict unverified accounts. The startup production check
fails fast if `FACETRACK_EMAIL_PROVIDER`/`FACETRACK_EMAIL_API_KEY` are
missing or invalid when the ESP backend is selected. SMTP deployments
are unchanged: keep `django.core.mail.backends.smtp.EmailBackend` with
`EMAIL_HOST`/`EMAIL_HOST_USER`/`EMAIL_HOST_PASSWORD`.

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

## Render Blueprint (free-tier-first)

`render.yaml` at the repo root deploys the whole platform on Render's free
tier: `facetrack-api` (Django via daphne — one service serves HTTP **and**
WebSockets), `facetrack-postgres` (`DATABASE_URL` auto-injected), and
`facetrack-web` (React static site). Dashboard → New → Blueprint → point at
this repo.

**Before the first build**, fill the `sync: false` variables (Render prompts
for them at Blueprint creation; the production startup checks fail fast
without them):

| Variable (service) | Value |
|---|---|
| `BIOMETRIC_ENCRYPTION_KEY` (api) | Fernet key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` (needs `cryptography`, already a dependency) |
| `FACETRACK_EMAIL_API_KEY` (api) | Resend (`re_…`) or Brevo key — SMTP ports are blocked on free, so this is the only working email path |
| `FRONTEND_URL` + `CORS_ALLOWED_ORIGINS` (api) | The web URL, e.g. `https://facetrack-web.onrender.com` |
| `REACT_APP_API_URL` (web) | `https://<api-host>.onrender.com/api/v1` — set **before** the first web build (CRA inlines it; changing it later needs a redeploy) |

**After deploy:** Dashboard → `facetrack-web` → Redirects/Rewrites → add
`/* → /index.html` (Rewrite) so React Router deep links work.

**Free-tier limits to know:** no Redis/worker (the app runs Celery eager —
tasks execute inline; never attach Redis without a paid worker or tasks
pile up unconsumed); services sleep after inactivity; media uploads are
ephemeral (no persistent disk on free); free PostgreSQL has an expiry
window — verify current limits in the Render dashboard and upgrade to a
persistent plan for real school data. Receipts default to HMAC-SHA256
(single-line secret); paste an Ed25519 PEM + flip
`FACETRACK_RECEIPT_SIGNING_ALGORITHM` to upgrade. The paid-tier upgrade
path (Redis, worker, beat, disk) is documented in comments at the bottom
of `render.yaml`.

**Face engine on 512MB hosts:** the InsightFace buffalo packs (159–326MB
download, ~2GB RAM at load) cannot initialise on Render free/Starter
(512MB) — the process is OOM-killed during model load. Set
`FACE_ENGINE_BACKEND=opencv` on the API service: YuNet + SFace (~39MB,
tens of MB RAM, LFW 99.60% at cosine ≥ 0.363) train and match fine on the
free tier. Templates are backend-specific: switching backends later
requires retraining (roster + photos carry over). Keep `insightface`
(the default) for production hosts with ≥2GB RAM.
