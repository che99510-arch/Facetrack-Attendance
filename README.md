# FaceTrack Attendance System

> Enterprise-grade AI-powered Face Recognition Attendance Management System for Universities

## Overview

FaceTrack is a centralized, cloud/server-based attendance intelligence platform that automatically captures, verifies, approves, and synchronizes classroom attendance using facial recognition technology.

FaceTrack is **NOT** a replacement for the existing school management system. It is a **specialized modular attendance intelligence service** that exposes APIs consumed by the existing school/student platform.

---

## Technology Stack

| Layer | Technology |
|---|---|
| Backend | Django 4.2, Django REST Framework, Django Channels |
| Task Queue | Celery + Redis |
| Frontend | React 18, Tailwind CSS, Redux Toolkit |
| Database | PostgreSQL 15 (SQLite supported for local dev & tests) |
| Face Recognition | InsightFace / ONNX Runtime, OpenCV (`opencv-python-headless`) |
| Auth | JWT (SimpleJWT with refresh rotation & Remember Me) + TOTP MFA + RBAC |
| Real-time | WebSockets (Django Channels) |
| Cache | Redis |
| Containerization | Docker + Docker Compose |
| Reverse Proxy | Nginx |

---

## Quick Start

### Docker Compose

```bash
# Clone and enter project
cd facetrack

# Copy environment file
cp .env.example .env

# Build and start all services
docker-compose up --build

# Run migrations
docker-compose exec backend python manage.py migrate

# Create superuser
docker-compose exec backend python manage.py createsuperuser

# Access
# Landing / App:   http://localhost:3000
# API Docs:        http://localhost:8000/api/docs/
# Django Admin:    http://localhost:8000/admin/
```

### Local Development (Headless Linux / Sandbox Notes)

```bash
# 1. Backend virtual environment (Python 3.11+)
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

# Headless Linux / CI note: insightface pulls opencv-python which requires libGL.so.1.
# Replace it with the headless wheel to avoid `ImportError: libGL.so.1`:
pip uninstall -y opencv-python && pip install --force-reinstall --no-deps opencv-python-headless==4.10.0.84

cd backend
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

```bash
# 2. Frontend (React 18)
# Note: `frontend/package-lock.json` is currently kept untouched while the existing
# lockfile has a `yaml` entry mismatch; install without generating/modifying the lockfile:
cd frontend
npm install --no-package-lock --no-audit --no-fund
npm start
```

---

## Institutional Onboarding & Hardened Auth

- **Landing Page (`/`)**: Primary CTA routes to **Request Access** (`/request-access`) with a secondary **Invite Code** (`/invite`) link and a **Hardware & Readiness** strip (USB webcam pilot vs. PoE/RTSP halls + non-biometric fallback).
- **Two-Track Onboarding**:
  1. **Standard Request Access (`/request-access` → `/register`)**: creates institution in `PENDING_EMAIL` → single-use email verification (`/register/verify/:token`) → `PENDING_APPROVAL` (`/onboarding/pending`) for Platform Admin approval.
  2. **Single-Use Hashed Invite Code (`/invite` & `/invite/:token`)**: creates SHA-256 hashed single-use `ProofCode` entries that activate directly into `TRIAL_ACTIVE` (30-day pilot) or `ACTIVE` via registration, verification, or signed-in redemption.
- **Hardened Auth & MFA**: Non-enumerating login and password-reset responses, **Remember me** 30-day refresh lifetime toggle, header **Profile & Security** modal (`POST /api/v1/auth/change-password/`), and mandatory first-login TOTP MFA setup for Platform Admin (`super_admin`) and School Admin (`school_admin`).

---

## User Roles

| Role | Access |
|---|---|
| Super Admin (`super_admin`) | Platform institutions, onboarding approval queue, global health, audit (TOTP MFA required) |
| School Admin (`school_admin`) | Institution configuration, academic sync, policies, compliance (optional `dept_scope`; TOTP MFA required) |
| Department Admin (`department_admin`) | Scoped academic & overview administration |
| Lecturer / Attendance Officer | Session management, recognition verification & overrides |
| Technical Operator (`technical_operator`) | Cameras & devices fleet (`/app/devices`); strictly blocked from `/lecturer/*` |
| Student | Lightweight consent, self-enrollment, privacy & personal attendance view |

---

## Documentation

- [Architecture](docs/architecture.md)
- [API Reference](docs/api_reference.md)
- [Database Schema](docs/database_schema.md)
- [Deployment Guide](docs/deployment.md)
- [Testing Strategy](docs/testing_strategy.md)
- [Implementation Roadmap](docs/roadmap.md)
