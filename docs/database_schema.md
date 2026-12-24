# FaceTrack Database Schema

## Entity Relationship Overview

```
Users ──────────── Roles
  │
  ├── Lecturers ── Courses ── CourseRegistrations ── Students
  │                    │
  │               Timetables ── AttendanceSessions
  │                                    │
  │                             AttendanceRecords
  │                                    │
  │                             RecognitionLogs
  │
  ├── Students ── StudentPhotos ── FaceEmbeddings
  │
  └── SystemAuditLogs

CameraSources ── AttendanceSessions
UnknownFaces ── AttendanceSessions
Notifications ── Users
SynchronizationLogs ── AttendanceRecords
```

## Table Definitions

### users
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| email | VARCHAR(255) | UNIQUE, NOT NULL |
| username | VARCHAR(150) | UNIQUE, NOT NULL |
| password_hash | VARCHAR(255) | NOT NULL |
| role | ENUM(super_admin, lecturer, student) | NOT NULL |
| is_active | BOOLEAN | DEFAULT TRUE |
| is_verified | BOOLEAN | DEFAULT FALSE |
| last_login | TIMESTAMP | |
| created_at | TIMESTAMP | DEFAULT NOW() |
| updated_at | TIMESTAMP | |

### students
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| user_id | UUID | FK → users(id) |
| student_id | VARCHAR(50) | UNIQUE, NOT NULL |
| first_name | VARCHAR(100) | NOT NULL |
| last_name | VARCHAR(100) | NOT NULL |
| email | VARCHAR(255) | UNIQUE |
| phone | VARCHAR(20) | |
| department | VARCHAR(100) | |
| program | VARCHAR(100) | |
| year_of_study | INTEGER | |
| school_system_id | VARCHAR(100) | UNIQUE (external ref) |
| embedding_trained | BOOLEAN | DEFAULT FALSE |
| embedding_updated_at | TIMESTAMP | |
| created_at | TIMESTAMP | DEFAULT NOW() |

### student_photos
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| student_id | UUID | FK → students(id) |
| photo_path | VARCHAR(500) | NOT NULL |
| photo_source | ENUM(school_system, manual_upload) | |
| is_primary | BOOLEAN | DEFAULT FALSE |
| quality_score | FLOAT | |
| created_at | TIMESTAMP | DEFAULT NOW() |

### face_embeddings
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| student_id | UUID | FK → students(id) |
| embedding_vector | BYTEA | NOT NULL (serialized numpy array) |
| embedding_model | VARCHAR(100) | DEFAULT 'face_recognition_v1' |
| photo_count | INTEGER | |
| is_active | BOOLEAN | DEFAULT TRUE |
| trained_at | TIMESTAMP | |
| created_at | TIMESTAMP | DEFAULT NOW() |

### courses
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| course_code | VARCHAR(20) | UNIQUE, NOT NULL |
| course_title | VARCHAR(200) | NOT NULL |
| department | VARCHAR(100) | |
| credits | INTEGER | |
| school_system_id | VARCHAR(100) | UNIQUE |
| is_active | BOOLEAN | DEFAULT TRUE |
| created_at | TIMESTAMP | DEFAULT NOW() |

### course_registrations
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| student_id | UUID | FK → students(id) |
| course_id | UUID | FK → courses(id) |
| semester | VARCHAR(50) | |
| academic_year | VARCHAR(20) | |
| registered_at | TIMESTAMP | DEFAULT NOW() |
| UNIQUE | (student_id, course_id, semester, academic_year) | |

### timetables
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| course_id | UUID | FK → courses(id) |
| lecturer_id | UUID | FK → users(id) |
| classroom | VARCHAR(100) | NOT NULL |
| day_of_week | ENUM(monday..sunday) | NOT NULL |
| start_time | TIME | NOT NULL |
| end_time | TIME | NOT NULL |
| semester | VARCHAR(50) | |
| academic_year | VARCHAR(20) | |
| is_active | BOOLEAN | DEFAULT TRUE |
| created_at | TIMESTAMP | DEFAULT NOW() |

### camera_sources
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| name | VARCHAR(100) | NOT NULL |
| source_type | ENUM(webcam, mobile_stream, ip_camera) | |
| connection_string | VARCHAR(500) | |
| classroom | VARCHAR(100) | |
| is_active | BOOLEAN | DEFAULT TRUE |
| created_at | TIMESTAMP | DEFAULT NOW() |

### attendance_sessions
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| timetable_id | UUID | FK → timetables(id) |
| course_id | UUID | FK → courses(id) |
| lecturer_id | UUID | FK → users(id) |
| camera_source_id | UUID | FK → camera_sources(id) |
| session_date | DATE | NOT NULL |
| start_time | TIMESTAMP | NOT NULL |
| end_time | TIMESTAMP | |
| status | ENUM(scheduled, active, paused, closed, approved, cancelled) | |
| trigger_type | ENUM(automatic, manual) | |
| total_registered | INTEGER | DEFAULT 0 |
| total_recognized | INTEGER | DEFAULT 0 |
| total_approved | INTEGER | DEFAULT 0 |
| created_at | TIMESTAMP | DEFAULT NOW() |

### attendance_records
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| session_id | UUID | FK → attendance_sessions(id) |
| student_id | UUID | FK → students(id) |
| course_id | UUID | FK → courses(id) |
| status | ENUM(detected, pending_approval, approved, rejected, synchronized) | |
| confidence_score | FLOAT | |
| recognition_method | ENUM(auto_high_confidence, lecturer_verified, manual) | |
| detected_at | TIMESTAMP | |
| approved_at | TIMESTAMP | |
| approved_by | UUID | FK → users(id) |
| synchronized_at | TIMESTAMP | |
| sync_reference_id | VARCHAR(200) | |
| created_at | TIMESTAMP | DEFAULT NOW() |
| UNIQUE | (session_id, student_id) | |

### recognition_logs
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| session_id | UUID | FK → attendance_sessions(id) |
| student_id | UUID | FK → students(id), NULLABLE |
| frame_timestamp | TIMESTAMP | |
| confidence_score | FLOAT | |
| recognition_status | ENUM(recognized, low_confidence, unknown, error) | |
| processing_time_ms | INTEGER | |
| face_location | JSONB | (top, right, bottom, left) |
| frame_snapshot_path | VARCHAR(500) | |
| created_at | TIMESTAMP | DEFAULT NOW() |

### unknown_faces
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| session_id | UUID | FK → attendance_sessions(id) |
| snapshot_path | VARCHAR(500) | NOT NULL |
| detected_at | TIMESTAMP | NOT NULL |
| confidence_score | FLOAT | |
| alert_sent | BOOLEAN | DEFAULT FALSE |
| reviewed | BOOLEAN | DEFAULT FALSE |
| reviewed_by | UUID | FK → users(id) |
| notes | TEXT | |
| created_at | TIMESTAMP | DEFAULT NOW() |

### notifications
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| recipient_id | UUID | FK → users(id) |
| notification_type | VARCHAR(100) | NOT NULL |
| title | VARCHAR(200) | NOT NULL |
| message | TEXT | NOT NULL |
| data | JSONB | |
| is_read | BOOLEAN | DEFAULT FALSE |
| read_at | TIMESTAMP | |
| created_at | TIMESTAMP | DEFAULT NOW() |

### system_audit_logs
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| user_id | UUID | FK → users(id), NULLABLE |
| action | VARCHAR(200) | NOT NULL |
| resource_type | VARCHAR(100) | |
| resource_id | VARCHAR(200) | |
| old_value | JSONB | |
| new_value | JSONB | |
| ip_address | INET | |
| user_agent | TEXT | |
| created_at | TIMESTAMP | DEFAULT NOW() |

### synchronization_logs
| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK |
| attendance_record_id | UUID | FK → attendance_records(id) |
| sync_status | ENUM(pending, success, failed, retrying) | |
| attempt_count | INTEGER | DEFAULT 0 |
| last_attempt_at | TIMESTAMP | |
| response_code | INTEGER | |
| response_body | JSONB | |
| error_message | TEXT | |
| created_at | TIMESTAMP | DEFAULT NOW() |

## Indexes

```sql
-- Performance indexes
CREATE INDEX idx_attendance_records_session ON attendance_records(session_id);
CREATE INDEX idx_attendance_records_student ON attendance_records(student_id);
CREATE INDEX idx_attendance_records_status ON attendance_records(status);
CREATE INDEX idx_recognition_logs_session ON recognition_logs(session_id);
CREATE INDEX idx_face_embeddings_student ON face_embeddings(student_id);
CREATE INDEX idx_course_registrations_course ON course_registrations(course_id);
CREATE INDEX idx_timetables_day_time ON timetables(day_of_week, start_time, end_time);
CREATE INDEX idx_notifications_recipient ON notifications(recipient_id, is_read);
CREATE INDEX idx_audit_logs_user ON system_audit_logs(user_id, created_at);
CREATE INDEX idx_sync_logs_status ON synchronization_logs(sync_status);
```
