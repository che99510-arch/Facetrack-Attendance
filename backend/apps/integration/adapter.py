"""
School System Adapter — pluggable adapter architecture (spec §7).

The adapter ABC defines the interface. Concrete implementations:
  RESTSchoolSystemAdapter  — production connector for a REAL external school
                             management system over HTTPS (configurable auth,
                             retries, pagination, endpoint overrides)
  SimulatedSMSAdapter      — in-repo demo SMS with seeded data
  MockSchoolSystemAdapter  — empty stub for testing

Factory:
  get_adapter_for_connection(connection) — returns the right adapter for a
  SMSConnection instance. This is the primary factory used in sync tasks.

  get_school_adapter() — legacy global factory (retained for backward compat).

Stage 6: adapters record the *reason* a call failed (``last_error``) and the
last response metadata, so the integration diagnostics endpoint can show
actionable error details instead of a generic "connection failed".

Production hardening (real school systems):
  - Configurable auth schemes: ``bearer`` (default), ``api_key`` (custom
    header such as X-API-Key) and ``basic`` (username + API key).
  - Automatic retries with exponential backoff on transient failures
    (timeouts, connection errors, HTTP 429/502/503/504) honouring
    ``Retry-After``.
  - Pagination following for list endpoints (DRF-style ``next`` links and
    ``results``/``data``/``items`` envelopes) with a page safety cap.
  - Per-connection endpoint overrides so non-standard school APIs can be
    mapped without code changes.
  - Idempotent attendance push (``Idempotency-Key`` header + HTTP 409 treated
    as already-recorded success).
  - TLS verification control for on-prem school servers (default ON).
  - Secret-safe errors: API keys / credentials are never logged or returned.
"""
import logging
import re
import time
from abc import ABC, abstractmethod
from urllib.parse import urljoin

import requests
from django.conf import settings

logger = logging.getLogger('facetrack')

#: Endpoint keys every REST school system exposes (overridable per connection).
REST_ENDPOINT_KEYS = (
    'health',
    'students',
    'courses',
    'timetables',
    'registrations',
    'classrooms',
    'org_nodes',
    'section_slots',
    'attendance_push',
)

#: Default REST paths (FaceTrack reference contract — see docs/SMS_INTEGRATION.md).
DEFAULT_REST_ENDPOINTS = {
    'health': '/api/health/',
    'students': '/api/students/',
    'courses': '/api/courses/',
    'timetables': '/api/timetables/',
    'registrations': '/api/registrations/',
    'classrooms': '/api/classrooms/',
    'org_nodes': '/api/org-nodes/',
    'section_slots': '/api/section-slots/',
    'attendance_push': '/api/attendance/',
}

#: Supported REST auth schemes.
REST_AUTH_SCHEMES = ('bearer', 'api_key', 'basic')

#: HTTP statuses worth an automatic retry (after honouring Retry-After).
RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})

#: Matches ``https://user:pass@host`` so credentials never leak into errors/logs.
_USERINFO_RE = re.compile(r'(https?://)[^/\s@]+@')


class SchoolSystemAdapter(ABC):
    """Abstract base — implement for any school management system."""

    #: Human-readable explanation of the last failure (None when healthy).
    last_error = None

    @abstractmethod
    def push_attendance(self, attendance_data: dict) -> dict:
        pass

    @abstractmethod
    def fetch_students(self, params: dict = None) -> list:
        pass

    @abstractmethod
    def fetch_courses(self, params: dict = None) -> list:
        pass

    @abstractmethod
    def fetch_timetables(self, params: dict = None) -> list:
        pass

    @abstractmethod
    def fetch_course_registrations(self, params: dict = None) -> list:
        return []

    @abstractmethod
    def fetch_classrooms(self, params: dict = None) -> list:
        return []

    def fetch_org_nodes(self, params: dict = None) -> list:
        return []

    def fetch_section_slots(self, params: dict = None) -> list:
        return []

    @abstractmethod
    def health_check(self) -> bool:
        pass


class RESTSchoolSystemAdapter(SchoolSystemAdapter):
    """
    Production REST connector for a REAL external school management system.

    Reads credentials from a SMSConnection (encrypted at rest) or from env
    vars via the legacy factory. All failures are captured in ``last_error``
    with secrets redacted.
    """

    DEFAULT_ENDPOINTS = DEFAULT_REST_ENDPOINTS
    AUTH_SCHEMES = REST_AUTH_SCHEMES
    RETRYABLE_STATUS_CODES = RETRYABLE_STATUS_CODES

    def __init__(self, base_url: str = '', api_key: str = '', timeout: int = 30,
                 auth_scheme: str = 'bearer', api_key_header: str = 'X-API-Key',
                 auth_username: str = '', endpoints: dict = None,
                 verify_tls: bool = True, max_retries: int = 3,
                 retry_backoff: float = 1.0, max_pages: int = 200,
                 session: requests.Session = None):
        scheme = (auth_scheme or 'bearer').strip().lower()
        if scheme not in self.AUTH_SCHEMES:
            raise ValueError(
                f'Unknown REST auth_scheme "{scheme}" '
                f'(expected one of {list(self.AUTH_SCHEMES)}).')
        self.base_url = (base_url or '').rstrip('/')
        self.timeout = timeout
        self.auth_scheme = scheme
        self.verify_tls = True if verify_tls is None else bool(verify_tls)
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff = max(0.0, float(retry_backoff))
        self.max_pages = max(1, int(max_pages))
        self.last_error = None
        self.last_status_code = None
        self._api_key = api_key or ''

        self.endpoints = dict(self.DEFAULT_ENDPOINTS)
        for key, value in (endpoints or {}).items():
            if key in self.endpoints and isinstance(value, str) and value.strip():
                self.endpoints[key] = value.strip()

        self.session = session or requests.Session()
        self.session.headers.update({
            'Content-Type': 'application/json',
            'X-Source': 'FaceTrack',
        })
        if scheme == 'bearer':
            if self._api_key:
                self.session.headers['Authorization'] = f'Bearer {self._api_key}'
        elif scheme == 'api_key':
            header_name = (api_key_header or 'X-API-Key').strip() or 'X-API-Key'
            if self._api_key:
                self.session.headers[header_name] = self._api_key
        elif scheme == 'basic':
            self.session.auth = (auth_username or '', self._api_key)

        if not self.verify_tls and self.base_url:
            logger.warning(
                'SMS REST adapter for %s has TLS verification DISABLED.',
                self._safe_base_url())

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _safe_base_url(self) -> str:
        """Base URL with any embedded credentials redacted."""
        return _USERINFO_RE.sub(r'\1***@', self.base_url)

    def _redact(self, text) -> str:
        """Remove API key + URL credentials from text destined for logs/errors."""
        if text is None:
            return ''
        out = str(text)
        if self._api_key and len(self._api_key) >= 4:
            out = out.replace(self._api_key, '***')
        return _USERINFO_RE.sub(r'\1***@', out)

    def _sleep_before_retry(self, attempt: int, response=None) -> None:
        delay = self.retry_backoff * (2 ** attempt)
        if response is not None:
            try:
                retry_after = float(response.headers.get('Retry-After', ''))
                delay = min(max(retry_after, 0.0), 30.0)
            except (TypeError, ValueError):
                pass
        if delay > 0:
            time.sleep(delay)

    def _request(self, method: str, url: str, retries: int = None, **kwargs):
        """
        Perform one HTTP request with automatic retries on transient failures.

        Retries timeouts, connection errors and HTTP 429/502/503/504 with
        exponential backoff. Returns the final ``requests.Response`` (callers
        decide how to treat non-2xx statuses).
        """
        kwargs.setdefault('timeout', self.timeout)
        kwargs.setdefault('verify', self.verify_tls)
        attempts = (self.max_retries if retries is None else max(0, int(retries))) + 1
        last_exc = None
        for attempt in range(attempts):
            try:
                response = self.session.request(method, url, **kwargs)
                self.last_status_code = response.status_code
                if (response.status_code in self.RETRYABLE_STATUS_CODES
                        and attempt < attempts - 1):
                    self._sleep_before_retry(attempt, response)
                    continue
                return response
            except (requests.Timeout, requests.ConnectionError) as exc:
                last_exc = exc
                if attempt < attempts - 1:
                    self._sleep_before_retry(attempt, None)
                    continue
                raise
        if last_exc is not None:  # pragma: no cover - defensive
            raise last_exc
        raise requests.RequestException('SMS request failed without a response.')  # pragma: no cover

    @staticmethod
    def _extract_page(data):
        """Return (items, next_url) from a paginated-or-plain payload."""
        if isinstance(data, list):
            return data, None
        if isinstance(data, dict):
            for key in ('results', 'data', 'items'):
                value = data.get(key)
                if isinstance(value, list):
                    nxt = data.get('next')
                    return value, (nxt or None)
            return [], None
        return [], None

    @staticmethod
    def _safe_json(response) -> dict:
        try:
            payload = response.json()
            return payload if isinstance(payload, dict) else {'data': payload}
        except ValueError:
            return {'raw_status': response.status_code}

    def _get_paginated(self, path: str, params: dict = None) -> list:
        """GET a list endpoint, following ``next`` pages up to ``max_pages``."""
        if not self.base_url:
            self.last_error = 'Base URL is not configured.'
            return []
        items: list = []
        url = f'{self.base_url}{path}'
        page_params = dict(params or {})
        pages = 0
        try:
            while url and pages < self.max_pages:
                pages += 1
                response = self._request('GET', url, params=page_params or None)
                response.raise_for_status()
                page_items, nxt = self._extract_page(response.json())
                items.extend(page_items)
                if not nxt:
                    break
                url = urljoin(self.base_url + '/', str(nxt))
                page_params = {}
            else:
                logger.warning('SMS pagination stopped after %d pages for %s.',
                               self.max_pages, path)
            self.last_error = None
            return items
        except Exception as exc:
            self.last_error = self._describe_error(exc)
            logger.error('SMS GET %s failed: %s', path, self._redact(exc))
            return []

    # ------------------------------------------------------------------
    # Adapter interface
    # ------------------------------------------------------------------

    def push_attendance(self, attendance_data: dict) -> dict:
        if not self.base_url:
            self.last_error = 'Base URL is not configured.'
            return {'status': 'skipped', 'reason': 'not_configured'}
        headers = {}
        idempotency_key = (attendance_data or {}).get('idempotency_key')
        if idempotency_key:
            headers['Idempotency-Key'] = str(idempotency_key)
        try:
            response = self._request(
                'POST', f'{self.base_url}{self.endpoints["attendance_push"]}',
                json=attendance_data, headers=headers or None)
            if response.status_code == 409:
                # Already recorded server-side — idempotent success.
                self.last_error = None
                return {'status': 'success', 'duplicate': True, 'code': 409,
                        'response': self._safe_json(response)}
            response.raise_for_status()
            self.last_error = None
            return {'status': 'success', 'response': self._safe_json(response),
                    'code': response.status_code}
        except requests.RequestException as exc:
            self.last_error = self._describe_error(exc)
            logger.error('SMS push failed: %s', self._redact(exc))
            return {'status': 'failed', 'error': self.last_error}

    def fetch_students(self, params=None):
        return self._get_paginated(self.endpoints['students'], params)

    def fetch_courses(self, params=None):
        return self._get_paginated(self.endpoints['courses'], params)

    def fetch_timetables(self, params=None):
        return self._get_paginated(self.endpoints['timetables'], params)

    def fetch_course_registrations(self, params=None):
        return self._get_paginated(self.endpoints['registrations'], params)

    def fetch_classrooms(self, params=None):
        return self._get_paginated(self.endpoints['classrooms'], params)

    def fetch_org_nodes(self, params=None):
        return self._get_paginated(self.endpoints['org_nodes'], params)

    def fetch_section_slots(self, params=None):
        return self._get_paginated(self.endpoints['section_slots'], params)

    def health_check(self) -> bool:
        if not self.base_url:
            self.last_error = 'Base URL is not configured.'
            return False
        try:
            response = self._request(
                'GET', f'{self.base_url}{self.endpoints["health"]}',
                timeout=min(self.timeout, 10), retries=1)
            if 200 <= response.status_code < 300:
                self.last_error = None
                return True
            self.last_error = f'Health endpoint returned HTTP {response.status_code}.'
            return False
        except Exception as exc:
            self.last_error = self._describe_error(exc)
            return False

    @classmethod
    def from_connection(cls, connection):
        return cls(
            base_url=connection.base_url,
            api_key=connection.get_api_key(),
            timeout=connection.timeout_seconds,
            auth_scheme=getattr(connection, 'auth_scheme', 'bearer') or 'bearer',
            api_key_header=getattr(connection, 'api_key_header_name', 'X-API-Key') or 'X-API-Key',
            auth_username=getattr(connection, 'auth_username', '') or '',
            endpoints=getattr(connection, 'endpoint_overrides', None) or None,
            verify_tls=getattr(connection, 'verify_tls', True),
        )

    @staticmethod
    def _describe_error(exc) -> str:
        """Turn a requests exception into a short, actionable message."""
        if isinstance(exc, requests.HTTPError):
            status = getattr(exc.response, 'status_code', None)
            hint = ''
            if status == 401:
                hint = ' — the API key was rejected. Rotate the API key and update the SMS.'
            elif status == 403:
                hint = ' — the SMS denied access for this API key.'
            elif status == 404:
                hint = ' — the endpoint does not exist on the SMS.'
            elif status == 409:
                hint = ' — the record already exists on the SMS.'
            elif status == 429:
                hint = ' — rate limited by the SMS. Backing off and retrying.'
            elif status and status >= 500:
                hint = ' — the SMS reported a server error.'
            return _USERINFO_RE.sub(r'\1***@', f'HTTP {status}{hint}')
        if isinstance(exc, requests.Timeout):
            return 'Request timed out — the SMS did not respond in time.'
        if isinstance(exc, requests.ConnectionError):
            return 'Could not connect — check the base URL and that the SMS is reachable.'
        return _USERINFO_RE.sub(r'\1***@', str(exc)[:300])


class CSVFileAdapter(SchoolSystemAdapter):
    """
    File-based adapter for real schools without a REST API.

    Reads the latest uploaded CSV per entity from ``ConnectorCSVFile``
    rows (see ``SMS_INTEGRATION.md`` §CSV). Read-only: attendance push is
    skipped because there is no school endpoint to receive it.
    """

    #: adapter fetch-method → ConnectorCSVFile entity
    ENTITY_MAP = {
        'students': 'students',
        'courses': 'courses',
        'timetables': 'timetables',
        'registrations': 'registrations',
        'classrooms': 'classrooms',
        'section_slots': 'section_slots',
        'org_nodes': 'org_nodes',
    }

    MAX_ROWS = 20000

    def __init__(self, connection):
        self.connection = connection
        self.last_error = None

    @classmethod
    def from_connection(cls, connection):
        return cls(connection)

    def _latest_file(self, entity: str):
        from .models import ConnectorCSVFile
        return (ConnectorCSVFile.objects
                .filter(connection=self.connection, entity=entity)
                .order_by('-created_at')
                .first())

    def _read_entity(self, entity: str) -> list:
        import csv as csv_module

        csv_file = self._latest_file(entity)
        if csv_file is None:
            return []
        try:
            csv_file.file.open('rb')
            try:
                raw = csv_file.file.read().decode('utf-8-sig')
            finally:
                csv_file.file.close()
            reader = csv_module.DictReader(raw.splitlines())
            rows = []
            for index, row in enumerate(reader):
                if index >= self.MAX_ROWS:
                    break
                cleaned = {(k or '').strip(): (v or '').strip()
                           for k, v in (row or {}).items() if (k or '').strip()}
                if any(cleaned.values()):
                    rows.append(cleaned)
            self.last_error = None
            return rows
        except Exception as exc:
            self.last_error = (
                f'Could not parse {entity} CSV '
                f'"{csv_file.original_filename or "upload"}": {exc}')
            logger.error('SMS CSV read failed (%s): %s', entity, exc)
            return []

    def push_attendance(self, attendance_data: dict) -> dict:
        return {'status': 'skipped', 'reason': 'csv_read_only'}

    def fetch_students(self, params=None): return self._read_entity('students')
    def fetch_courses(self, params=None): return self._read_entity('courses')
    def fetch_timetables(self, params=None): return self._read_entity('timetables')
    def fetch_course_registrations(self, params=None): return self._read_entity('registrations')
    def fetch_classrooms(self, params=None): return self._read_entity('classrooms')
    def fetch_section_slots(self, params=None): return self._read_entity('section_slots')
    def fetch_org_nodes(self, params=None): return self._read_entity('org_nodes')

    def health_check(self) -> bool:
        from .models import ConnectorCSVFile
        has_files = ConnectorCSVFile.objects.filter(
            connection=self.connection).exists()
        if has_files:
            self.last_error = None
            return True
        self.last_error = 'No CSV files uploaded for this connection yet.'
        return False


class SimulatedSMSAdapter(SchoolSystemAdapter):
    """
    Adapter for the in-repo Simulated SMS service (spec §17).
    Points to the simulated_sms service URL (default: http://localhost:8001).
    """

    def __init__(self, base_url: str = None):
        self.base_url = (base_url or
                         getattr(settings, 'SIMULATED_SMS_URL',
                                 'http://localhost:8001')).rstrip('/')
        self.last_error = None
        self._session = requests.Session()
        self._session.headers['Content-Type'] = 'application/json'

    def push_attendance(self, attendance_data: dict) -> dict:
        try:
            r = self._session.post(f'{self.base_url}/sms/attendance/',
                                   json=attendance_data, timeout=10)
            r.raise_for_status()
            self.last_error = None
            return {'status': 'success', 'response': r.json(), 'code': r.status_code}
        except Exception as e:
            self.last_error = RESTSchoolSystemAdapter._describe_error(e)
            return {'status': 'failed', 'error': self.last_error}

    def _get(self, path: str, params=None) -> list:
        try:
            r = self._session.get(f'{self.base_url}{path}', params=params, timeout=10)
            r.raise_for_status()
            self.last_error = None
            data = r.json()
            return data.get('results', data) if isinstance(data, dict) else data
        except Exception as e:
            self.last_error = RESTSchoolSystemAdapter._describe_error(e)
            logger.warning(f'SimulatedSMS GET {path}: {e}')
            return []

    def fetch_students(self, params=None): return self._get('/sms/students/', params)
    def fetch_courses(self, params=None): return self._get('/sms/courses/', params)
    def fetch_timetables(self, params=None): return self._get('/sms/timetables/', params)
    def fetch_course_registrations(self, params=None): return self._get('/sms/registrations/', params)
    def fetch_classrooms(self, params=None): return self._get('/sms/classrooms/', params)
    def fetch_org_nodes(self, params=None): return self._get('/sms/org-nodes/', params)
    def fetch_section_slots(self, params=None): return self._get('/sms/section-slots/', params)

    def health_check(self) -> bool:
        try:
            r = self._session.get(f'{self.base_url}/sms/health/', timeout=3)
            if r.status_code == 200:
                self.last_error = None
                return True
            self.last_error = f'Health endpoint returned HTTP {r.status_code}.'
            return False
        except Exception as e:
            self.last_error = RESTSchoolSystemAdapter._describe_error(e)
            return False


class MockSchoolSystemAdapter(SchoolSystemAdapter):
    """Empty stub for unit testing."""

    def push_attendance(self, d): return {'status': 'success', 'reference_id': 'MOCK-0001'}
    def fetch_students(self, p=None): return []
    def fetch_courses(self, p=None): return []
    def fetch_timetables(self, p=None): return []
    def fetch_course_registrations(self, p=None): return []
    def fetch_classrooms(self, p=None): return []
    def fetch_org_nodes(self, p=None): return []
    def fetch_section_slots(self, p=None): return []
    def health_check(self): return True


# ---------------------------------------------------------------------------
# Factories
# ---------------------------------------------------------------------------

def get_adapter_for_connection(connection) -> SchoolSystemAdapter:
    """Return the appropriate adapter for a SMSConnection instance."""
    t = connection.adapter_type
    if t == 'rest':
        return RESTSchoolSystemAdapter.from_connection(connection)
    if t == 'simulated':
        return SimulatedSMSAdapter(base_url=connection.base_url or None)
    if t == 'csv':
        return CSVFileAdapter.from_connection(connection)
    if t == 'mock':
        return MockSchoolSystemAdapter()
    return MockSchoolSystemAdapter()


def get_school_adapter() -> SchoolSystemAdapter:
    """Legacy global factory — uses env-var-based configuration."""
    adapter_class = getattr(settings, 'SCHOOL_SYSTEM_ADAPTER', 'mock')
    if adapter_class == 'rest':
        return RESTSchoolSystemAdapter(
            base_url=getattr(settings, 'SCHOOL_SYSTEM_BASE_URL', ''),
            api_key=getattr(settings, 'SCHOOL_SYSTEM_API_KEY', ''),
            timeout=getattr(settings, 'SCHOOL_SYSTEM_TIMEOUT', 30),
            auth_scheme=getattr(settings, 'SCHOOL_SYSTEM_AUTH_SCHEME', 'bearer') or 'bearer',
            api_key_header=getattr(settings, 'SCHOOL_SYSTEM_API_KEY_HEADER', 'X-API-Key') or 'X-API-Key',
            auth_username=getattr(settings, 'SCHOOL_SYSTEM_USERNAME', '') or '',
            verify_tls=getattr(settings, 'SCHOOL_SYSTEM_VERIFY_TLS', True),
        )
    if adapter_class == 'simulated':
        return SimulatedSMSAdapter()
    return MockSchoolSystemAdapter()


# ---------------------------------------------------------------------------
# Field mapping (Stage 6)
# ---------------------------------------------------------------------------

def apply_field_mapping(record: dict, mapping: dict) -> dict:
    """Return a copy of ``record`` with external field names normalised.

    ``mapping`` is ``{source_field: target_field}``: the value stored under
    ``source_field`` in the external record is exposed under ``target_field``.
    The original fields are kept so unmapped defaults still resolve.
    """
    if not isinstance(record, dict) or not mapping:
        return record
    mapped = dict(record)
    for src, dst in mapping.items():
        if src in record and dst:
            mapped[dst] = record[src]
    return mapped
