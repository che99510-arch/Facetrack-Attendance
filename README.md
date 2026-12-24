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
| Database | PostgreSQL 15 |
| Face Recognition | OpenCV, face_recognition (dlib) |
| Auth | JWT (SimpleJWT) + RBAC |
| Real-time | WebSockets (Django Channels) |
| Cache | Redis |
| Containerization | Docker + Docker Compose |
| Reverse Proxy | Nginx |

---

## Quick Start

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
# Admin Dashboard: http://localhost:3000
# API Docs:        http://localhost:8000/api/docs/
# Django Admin:    http://localhost:8000/admin/
```

---

## User Roles

| Role | Access |
|---|---|
| Super Admin | Full system monitoring, configuration, audit |
| Lecturer | Session management, recognition review, approval |
| Student | API consumer only (via existing school portal) |

---

## Documentation

- [Architecture](docs/architecture.md)
- [API Reference](docs/api_reference.md)
- [Database Schema](docs/database_schema.md)
- [Deployment Guide](docs/deployment.md)
- [Testing Strategy](docs/testing_strategy.md)
- [Implementation Roadmap](docs/roadmap.md)
