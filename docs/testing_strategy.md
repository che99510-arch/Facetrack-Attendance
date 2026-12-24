# FaceTrack Testing Strategy

## Testing Pyramid

```
         ┌─────────────┐
         │  E2E Tests  │  (Cypress / Playwright)
         └──────┬──────┘
        ┌───────┴───────┐
        │ Integration   │  (pytest + DRF test client)
        └───────┬───────┘
       ┌────────┴────────┐
       │   Unit Tests    │  (pytest, Jest)
       └─────────────────┘
```

## Backend Testing (pytest + Django)

### Unit Tests
- Model validation and constraints
- Service layer business logic
- Recognition engine confidence thresholds
- Embedding generation utilities
- Attendance duplicate prevention logic
- Notification dispatch logic

### API Tests
- All REST endpoints (status codes, response schema)
- Authentication and authorization (RBAC)
- Pagination and filtering
- Error handling and validation
- Rate limiting behavior

### Recognition Accuracy Tests
- Known face recognition (should match ≥95%)
- Low confidence detection (80-94% range)
- Unknown face detection (<80%)
- Duplicate attendance prevention
- Context-aware recognition (course-scoped)

### Integration Tests
- Celery task execution
- Redis cache operations
- WebSocket connection and messaging
- School system API adapter (mocked)
- Synchronization workflow end-to-end

### Load Tests (Locust)
- Concurrent session handling
- Frame queue throughput
- WebSocket connection scaling
- API endpoint performance under load

## Frontend Testing (Jest + React Testing Library)

### Unit Tests
- Redux store reducers and actions
- Utility functions
- Component rendering

### Component Tests
- Lecturer dashboard components
- Admin dashboard components
- Authentication forms
- Real-time update handling

### E2E Tests (Cypress)
- Login flow
- Session start/stop workflow
- Attendance approval workflow
- Unknown face alert handling

## Security Testing

- JWT token expiration and refresh
- RBAC permission enforcement
- SQL injection prevention
- XSS prevention
- Rate limiting enforcement
- Secure file upload validation
- API authentication bypass attempts

## Running Tests

```bash
# Backend unit + integration tests
docker-compose exec backend pytest --cov=. --cov-report=html

# Frontend tests
docker-compose exec frontend npm test -- --watchAll=false

# Load tests
docker-compose exec backend locust -f tests/load/locustfile.py

# E2E tests
npx cypress run
```

## CI/CD Pipeline

```yaml
stages:
  - lint
  - unit-test
  - integration-test
  - security-scan
  - build
  - deploy
```
