# FaceTrack System Architecture

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                   EXISTING SCHOOL SYSTEM                        │
│         (Student Portal / Academic Management Platform)         │
└──────────────────────────┬──────────────────────────────────────┘
                           │ REST API Calls
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                  API INTEGRATION LAYER                          │
│   School System Adapter │ Data Sync │ Webhook Receiver          │
└──────────────────────────┬──────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│               FACETRACK ATTENDANCE SYSTEM                       │
│                                                                 │
│  ┌─────────────┐  ┌──────────────┐  ┌────────────────────────┐ │
│  │    Auth     │  │  Timetable   │  │   Session Management   │ │
│  │   Module    │  │   Module     │  │        Module          │ │
│  └─────────────┘  └──────────────┘  └────────────────────────┘ │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │              RECOGNITION ENGINE                         │   │
│  │  Camera Stream → Frame Queue → Recognition Workers      │   │
│  │  → Embedding Comparison → Confidence Evaluation         │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │              ATTENDANCE ENGINE                          │   │
│  │  Duplicate Check → Pending → Approval → Sync           │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │  WebSocket   │  │  Celery      │  │   Notification       │  │
│  │  Real-time   │  │  Task Queue  │  │   Module             │  │
│  └──────────────┘  └──────────────┘  └──────────────────────┘  │
└──────────────────────────┬──────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│              DATABASE & PROCESSING LAYER                        │
│         PostgreSQL │ Redis Cache │ File Storage                 │
└─────────────────────────────────────────────────────────────────┘
```

## Service-Oriented Modular Architecture

### Core Modules

| Module | Responsibility |
|---|---|
| Authentication | JWT auth, RBAC, token management |
| User & Role Management | User CRUD, role assignment |
| Timetable Management | Schedule management, session triggers |
| Attendance Session | Session lifecycle, state machine |
| Face Recognition | Embedding generation, face matching |
| Recognition Processing | Frame processing pipeline |
| Recognition Queue | Async queue management |
| Lecturer Approval Workflow | Review, approve, reject |
| Notification | Multi-channel notifications |
| API Integration | School system adapter |
| Student Attendance API | Student-facing endpoints |
| Real-Time Monitoring | WebSocket event broadcasting |
| Recognition Logging | Audit trail for recognition events |
| Unknown Face Management | Alert, snapshot, audit |
| Audit & Activity Logging | System-wide audit trail |
| Camera Stream Management | Camera abstraction layer |
| Embedding Training | Training pipeline, incremental retrain |

## Real-Time Processing Architecture

```
Camera Stream
     │
     ▼
┌─────────────┐
│ Frame Queue │  (Redis)
└──────┬──────┘
       │
       ▼
┌──────────────────┐
│ Recognition      │  (Celery Workers)
│ Worker Pool      │
└──────┬───────────┘
       │
       ▼
┌──────────────────┐
│ Recognition      │  (face_recognition + OpenCV)
│ Engine           │
└──────┬───────────┘
       │
       ▼
┌──────────────────┐
│ Attendance       │  (Django ORM + PostgreSQL)
│ Engine           │
└──────┬───────────┘
       │
       ▼
┌──────────────────┐
│ WebSocket        │  (Django Channels)
│ Broadcast        │
└──────┬───────────┘
       │
       ▼
┌──────────────────┐
│ Frontend         │  (React Dashboard)
│ Dashboard        │
└──────────────────┘
```

## Attendance Status Flow

```
DETECTED
    │
    ▼
PENDING_APPROVAL
    │
    ▼
LECTURER_REVIEW ──── REJECTED
    │
    ▼
APPROVED
    │
    ▼
SYNCHRONIZING
    │
    ▼
SYNCHRONIZED ──── SYNC_FAILED
    │
    ▼
STUDENT_NOTIFIED
```

## Context-Aware Recognition Architecture

```
Active Timetable Check
        │
        ▼
Fetch Course Registrations
        │
        ▼
Load Course-Specific Embeddings (Cache)
        │
        ▼
Run Recognition ONLY Against Course Students
        │
        ▼
Confidence Evaluation:
  ≥ 95%  → Auto Attendance
  80-94% → Lecturer Verification
  < 80%  → Unknown Face Alert
```

## Scalability Architecture

```
Current:
  Single Server → Single Worker → Single Camera

Future Phase 2:
  Load Balancer → Multiple App Servers → Worker Pool → Multiple Cameras

Future Phase 3:
  Kubernetes → GPU Workers → Vector DB → Multi-Campus
```
