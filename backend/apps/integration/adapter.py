"""
School System Adapter — pluggable adapter architecture (spec §7).

The adapter ABC defines the interface. Concrete implementations:
  RESTSchoolSystemAdapter  — connects to an external SMS REST API
  SimulatedSMSAdapter      — in-repo demo SMS with seeded data
  MockSchoolSystemAdapter  — empty stub for testing

Factory:
  get_adapter_for_connection(connection) — returns the right adapter for a
  SMSConnection instance. This is the primary factory used in sync tasks.

  get_school_adapter() — legacy global factory (retained for backward compat).

Stage 6: adapters record the *reason* a call failed (``last_error``) and the
last response metadata, so the integration diagnostics endpoint can show
actionable error details instead of a generic "connection failed".
"""
import logging
import requests
from abc import ABC, abstractmethod
from django.conf import settings

logger = logging.getLogger('facetrack')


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
    """REST API adapter. Configured from a SMSConnection instance or env vars."""

    def __init__(self, base_url: str, api_key: str, timeout: int = 30):
        self.base_url = (base_url or '').rstrip('/')
        self.timeout = timeout
        self.last_error = None
        self.session = requests.Session()
        self.session.headers.update({
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'X-Source': 'FaceTrack',
        })

    @classmethod
    def from_connection(cls, connection):
        return cls(
            base_url=connection.base_url,
            api_key=connection.get_api_key(),
            timeout=connection.timeout_seconds,
        )

    def push_attendance(self, attendance_data: dict) -> dict:
        if not self.base_url:
            self.last_error = 'Base URL is not configured.'
            return {'status': 'skipped', 'reason': 'not_configured'}
        try:
            r = self.session.post(f'{self.base_url}/api/attendance/',
                                  json=attendance_data, timeout=self.timeout)
            r.raise_for_status()
            self.last_error = None
            return {'status': 'success', 'response': r.json(), 'code': r.status_code}
        except requests.RequestException as e:
            self.last_error = self._describe_error(e)
            logger.error(f'SMS push failed: {e}')
            return {'status': 'failed', 'error': self.last_error}

    def _get(self, path: str, params: dict = None) -> list:
        try:
            r = self.session.get(f'{self.base_url}{path}', params=params,
                                 timeout=self.timeout)
            r.raise_for_status()
            self.last_error = None
            data = r.json()
            return data.get('results', data if isinstance(data, list) else [])
        except Exception as e:
            self.last_error = self._describe_error(e)
            logger.error(f'SMS GET {path} failed: {e}')
            return []

    def fetch_students(self, params=None): return self._get('/api/students/', params)
    def fetch_courses(self, params=None): return self._get('/api/courses/', params)
    def fetch_timetables(self, params=None): return self._get('/api/timetables/', params)
    def fetch_course_registrations(self, params=None): return self._get('/api/registrations/', params)
    def fetch_classrooms(self, params=None): return self._get('/api/classrooms/', params)

    def health_check(self) -> bool:
        if not self.base_url:
            self.last_error = 'Base URL is not configured.'
            return False
        try:
            r = self.session.get(f'{self.base_url}/api/health/', timeout=5)
            if r.status_code == 200:
                self.last_error = None
                return True
            self.last_error = f'Health endpoint returned HTTP {r.status_code}.'
            return False
        except Exception as e:
            self.last_error = self._describe_error(e)
            return False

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
            elif status and status >= 500:
                hint = ' — the SMS reported a server error.'
            return f'HTTP {status}{hint}'
        if isinstance(exc, requests.Timeout):
            return 'Request timed out — the SMS did not respond in time.'
        if isinstance(exc, requests.ConnectionError):
            return 'Could not connect — check the base URL and that the SMS is reachable.'
        return str(exc)[:300]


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
