# FaceTrack API Reference

## Base URL
```
https://api.facetrack.university.edu/api/v1/
```

## Authentication
All endpoints require JWT Bearer token unless marked public.
```
Authorization: Bearer <access_token>
```

---

## Authentication Endpoints

| Method | Endpoint | Description | Auth |
|---|---|---|---|
| POST | /auth/login/ | Obtain JWT tokens | Public |
| POST | /auth/refresh/ | Refresh access token | Public |
| POST | /auth/logout/ | Blacklist refresh token | Required |
| POST | /auth/change-password/ | Change password | Required |
| GET | /auth/me/ | Get current user profile | Required |

---

## Student Attendance APIs (consumed by existing school portal)

| Method | Endpoint | Description | Role |
|---|---|---|---|
| GET | /student/attendance/ | Attendance history | Student |
| GET | /student/attendance/{course_id}/ | Attendance by course | Student |
| GET | /student/notifications/ | Student notifications | Student |
| PATCH | /student/notifications/{id}/read/ | Mark notification read | Student |
| GET | /student/timetable/ | Student timetable | Student |
| GET | /student/active-sessions/ | Active sessions for student | Student |
| GET | /student/attendance-status/{session_id}/ | Attendance status in session | Student |

---

## Timetable Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| GET | /timetables/ | List timetables | Admin, Lecturer |
| POST | /timetables/ | Create timetable | Admin |
| GET | /timetables/{id}/ | Get timetable detail | Admin, Lecturer |
| PUT | /timetables/{id}/ | Update timetable | Admin |
| DELETE | /timetables/{id}/ | Delete timetable | Admin |
| GET | /timetables/active/ | Get currently active timetables | Admin, Lecturer |

---

## Attendance Session Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| GET | /sessions/ | List sessions | Admin, Lecturer |
| POST | /sessions/ | Create manual session | Lecturer |
| GET | /sessions/{id}/ | Session detail | Admin, Lecturer |
| POST | /sessions/{id}/start/ | Start session | Lecturer |
| POST | /sessions/{id}/stop/ | Stop session | Lecturer |
| POST | /sessions/{id}/pause/ | Pause session | Lecturer |
| GET | /sessions/{id}/records/ | Session attendance records | Admin, Lecturer |
| GET | /sessions/{id}/unknown-faces/ | Unknown faces in session | Admin, Lecturer |
| GET | /sessions/{id}/recognition-logs/ | Recognition logs | Admin, Lecturer |
| GET | /sessions/active/ | Currently active sessions | Admin, Lecturer |

---

## Attendance Approval Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| GET | /attendance/pending/ | Pending approvals | Lecturer |
| POST | /attendance/{id}/approve/ | Approve attendance record | Lecturer |
| POST | /attendance/{id}/reject/ | Reject attendance record | Lecturer |
| POST | /sessions/{id}/approve-all/ | Bulk approve session | Lecturer |
| POST | /sessions/{id}/reject-all/ | Bulk reject session | Lecturer |

---

## Camera Source Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| GET | /cameras/ | List camera sources | Admin, Lecturer |
| POST | /cameras/ | Add camera source | Admin |
| GET | /cameras/{id}/ | Camera detail | Admin, Lecturer |
| PUT | /cameras/{id}/ | Update camera | Admin |
| DELETE | /cameras/{id}/ | Remove camera | Admin |
| POST | /cameras/{id}/test/ | Test camera connection | Admin, Lecturer |

---

## Face Recognition / Embedding Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| POST | /embeddings/train/ | Train all embeddings | Admin |
| POST | /embeddings/train/{student_id}/ | Train single student | Admin |
| GET | /embeddings/status/ | Training status | Admin |
| DELETE | /embeddings/{student_id}/ | Delete student embeddings | Admin |

---

## Student Management Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| GET | /students/ | List students | Admin |
| POST | /students/ | Create student | Admin |
| GET | /students/{id}/ | Student detail | Admin |
| PUT | /students/{id}/ | Update student | Admin |
| POST | /students/{id}/photos/ | Upload student photos | Admin |
| GET | /students/{id}/attendance/ | Student attendance history | Admin |

---

## Course Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| GET | /courses/ | List courses | Admin, Lecturer |
| POST | /courses/ | Create course | Admin |
| GET | /courses/{id}/ | Course detail | Admin, Lecturer |
| PUT | /courses/{id}/ | Update course | Admin |
| GET | /courses/{id}/registrations/ | Course registrations | Admin, Lecturer |
| POST | /courses/{id}/register/ | Register student | Admin |

---

## Admin Monitoring Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| GET | /admin/dashboard/ | Dashboard stats | Admin |
| GET | /admin/system-health/ | System health metrics | Admin |
| GET | /admin/audit-logs/ | Audit trail | Admin |
| GET | /admin/sync-logs/ | Synchronization logs | Admin |
| GET | /admin/unknown-faces/ | All unknown face reports | Admin |
| GET | /admin/recognition-analytics/ | Recognition performance | Admin |
| GET | /admin/queue-status/ | Queue monitoring | Admin |
| GET | /admin-monitor/active-classrooms/ | Active classrooms | Admin |

---

## Notification Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| GET | /notifications/ | My notifications | All |
| PATCH | /notifications/{id}/read/ | Mark as read | All |
| POST | /notifications/mark-all-read/ | Mark all read | All |

---

## Integration / Sync Endpoints

| Method | Endpoint | Description | Role |
|---|---|---|---|
| POST | /integration/sync-students/ | Sync students from school system | Admin |
| POST | /integration/sync-courses/ | Sync courses from school system | Admin |
| POST | /integration/sync-timetables/ | Sync timetables from school system | Admin |
| GET | /integration/sync-status/ | Integration sync status | Admin |
| POST | /integration/push-attendance/ | Push attendance to school system | Admin |

---

## WebSocket Endpoints

| Endpoint | Description | Auth |
|---|---|---|
| ws://host/ws/session/{session_id}/ | Live session updates | JWT |
| ws://host/ws/notifications/ | Real-time notifications | JWT |
| ws://host/ws/admin/monitor/ | Admin system monitor | JWT (Admin) |

---

## Response Format

### Success
```json
{
  "status": "success",
  "data": { ... },
  "message": "Operation completed",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

### Paginated
```json
{
  "status": "success",
  "data": {
    "count": 100,
    "next": "https://api.../page=2",
    "previous": null,
    "results": [ ... ]
  }
}
```

### Error
```json
{
  "status": "error",
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Invalid input",
    "details": { "field": ["error message"] }
  },
  "timestamp": "2024-01-15T10:30:00Z"
}
```
