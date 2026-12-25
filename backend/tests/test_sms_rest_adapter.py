"""
Production REST school-system connector tests (real school deployments).

Covers apps.integration.adapter.RESTSchoolSystemAdapter:
  - configurable auth schemes (bearer / api_key header / basic)
  - retries with backoff + Retry-After on transient failures
  - pagination following (next links, results/data/items envelopes)
  - per-connection endpoint overrides
  - idempotent attendance push (Idempotency-Key header + 409 handling)
  - TLS verification control
  - secret-safe errors (API keys never leak into errors/logs)

Plus: SMSConnection serializer validation for the new connector options,
production startup-check validation of SCHOOL_SYSTEM_AUTH_SCHEME, and the
HMAC-signed inbound webhook receiver (apps.integration.webhooks + view).
"""
import json
import time

import pytest
import requests
from unittest.mock import patch

from apps.integration.adapter import (
    RESTSchoolSystemAdapter,
    get_adapter_for_connection,
)


def _resp(status=200, payload=None, headers=None):
    r = requests.Response()
    r.status_code = status
    body = {} if payload is None else payload
    r._content = json.dumps(body).encode('utf-8')
    r.headers.update(headers or {})
    r.url = 'https://sis.test/api/x/'
    return r


def _adapter(**kwargs):
    kwargs.setdefault('retry_backoff', 0)
    return RESTSchoolSystemAdapter(
        base_url='https://sis.test', api_key='SECRET-API-KEY-12345', **kwargs)


# ── Auth schemes ────────────────────────────────────────────────────────────

class TestRestAuthSchemes:

    def test_bearer_is_default(self):
        a = _adapter()
        assert a.auth_scheme == 'bearer'
        assert a.session.headers['Authorization'] == 'Bearer SECRET-API-KEY-12345'

    def test_api_key_header_scheme(self):
        a = _adapter(auth_scheme='api_key')
        assert 'Authorization' not in a.session.headers
        assert a.session.headers['X-API-Key'] == 'SECRET-API-KEY-12345'

    def test_api_key_custom_header_name(self):
        a = _adapter(auth_scheme='api_key', api_key_header='X-School-Token')
        assert a.session.headers['X-School-Token'] == 'SECRET-API-KEY-12345'

    def test_basic_scheme_sets_session_auth(self):
        a = _adapter(auth_scheme='basic', auth_username='sis-svc')
        assert 'Authorization' not in a.session.headers
        assert a.session.auth == ('sis-svc', 'SECRET-API-KEY-12345')

    def test_unknown_scheme_raises_value_error(self):
        with pytest.raises(ValueError) as exc:
            _adapter(auth_scheme='oauth2')
        assert 'auth_scheme' in str(exc.value)


# ── Retries ─────────────────────────────────────────────────────────────────

class TestRestRetries:

    def test_retries_timeouts_then_succeeds(self):
        a = _adapter(max_retries=2)
        with patch.object(a.session, 'request', side_effect=[
                requests.Timeout('t1'),
                requests.ConnectionError('c1'),
                _resp(200, {'results': [], 'next': None}),
        ]) as mock_req:
            assert a.fetch_students() == []
            assert a.last_error is None
            assert mock_req.call_count == 3

    def test_retries_503_then_succeeds(self):
        a = _adapter(max_retries=2)
        with patch.object(a.session, 'request', side_effect=[
                _resp(503, {'detail': 'down'}),
                _resp(200, {'results': [{'id': '1'}], 'next': None}),
        ]) as mock_req:
            assert a.fetch_students() == [{'id': '1'}]
            assert mock_req.call_count == 2

    def test_retry_after_header_is_honoured(self):
        a = RESTSchoolSystemAdapter(
            base_url='https://sis.test', api_key='k',
            max_retries=1, retry_backoff=0)
        with patch.object(a.session, 'request', side_effect=[
                _resp(429, {}, headers={'Retry-After': '2'}),
                _resp(200, {'status': 'ok'}),
        ]):
            with patch('time.sleep') as mock_sleep:
                assert a.health_check() is True
        mock_sleep.assert_called_once_with(2.0)

    def test_no_retry_on_401(self):
        a = _adapter(max_retries=3)
        with patch.object(a.session, 'request',
                          return_value=_resp(401, {'detail': 'bad key'})) as mock_req:
            assert a.fetch_students() == []
            assert mock_req.call_count == 1
            assert 'HTTP 401' in a.last_error
            assert 'API key was rejected' in a.last_error

    def test_gives_up_after_max_retries(self):
        a = _adapter(max_retries=1)
        with patch.object(a.session, 'request',
                          side_effect=requests.Timeout('slow')) as mock_req:
            assert a.fetch_courses() == []
            assert mock_req.call_count == 2
            assert 'timed out' in a.last_error


# ── Pagination ──────────────────────────────────────────────────────────────

class TestRestPagination:

    def test_follows_next_links(self):
        a = _adapter()
        with patch.object(a.session, 'request', side_effect=[
                _resp(200, {'results': [{'id': '1'}], 'next': '/api/students/?page=2'}),
                _resp(200, {'results': [{'id': '2'}], 'next': None}),
        ]) as mock_req:
            assert a.fetch_students() == [{'id': '1'}, {'id': '2'}]
            assert mock_req.call_count == 2
            second_url = mock_req.call_args[0][1]
            assert second_url.startswith('https://sis.test/api/students/')

    def test_follows_absolute_next_url(self):
        a = _adapter()
        with patch.object(a.session, 'request', side_effect=[
                _resp(200, {'data': [{'id': '1'}],
                            'next': 'https://sis.test/api/students/?page=2'}),
                _resp(200, {'data': [{'id': '2'}], 'next': None}),
        ]):
            assert a.fetch_students() == [{'id': '1'}, {'id': '2'}]

    def test_plain_list_and_items_envelope(self):
        a = _adapter()
        with patch.object(a.session, 'request', return_value=_resp(200, [{'id': '9'}])):
            assert a.fetch_courses() == [{'id': '9'}]
        with patch.object(a.session, 'request',
                          return_value=_resp(200, {'items': [{'id': '8'}]})):
            assert a.fetch_courses() == [{'id': '8'}]

    def test_page_cap_stops_runaway_pagination(self):
        a = _adapter(max_pages=3)
        page = _resp(200, {'results': [{'id': 'x'}], 'next': '/api/students/?page=9'})
        with patch.object(a.session, 'request', return_value=page) as mock_req:
            assert len(a.fetch_students()) == 3
            assert mock_req.call_count == 3


# ── Endpoint overrides / org + slots / TLS ──────────────────────────────────

class TestRestEndpointsAndTls:

    def test_endpoint_overrides_are_honoured(self):
        a = _adapter(endpoints={'students': '/v1/learners',
                                'attendance_push': '/v1/att'})
        with patch.object(a.session, 'request',
                          return_value=_resp(200, [])) as mock_req:
            a.fetch_students()
            assert mock_req.call_args[0][1] == 'https://sis.test/v1/learners'
        with patch.object(a.session, 'request',
                          return_value=_resp(201, {'reference_id': 'R1'})) as mock_req:
            res = a.push_attendance({'idempotency_key': 'k'})
            assert res['status'] == 'success'
            assert mock_req.call_args[0][1] == 'https://sis.test/v1/att'

    def test_unknown_override_keys_ignored(self):
        a = _adapter(endpoints={'nope': '/x', 'students': ''})
        assert a.endpoints['students'] == '/api/students/'

    def test_rest_supports_org_nodes_and_section_slots(self):
        a = _adapter()
        with patch.object(a.session, 'request',
                          return_value=_resp(200, [{'id': 'org-1'}])) as mock_req:
            assert a.fetch_org_nodes() == [{'id': 'org-1'}]
            assert mock_req.call_args[0][1].endswith('/api/org-nodes/')
        with patch.object(a.session, 'request',
                          return_value=_resp(200, [{'slot_code': 'CS101-A'}])):
            assert a.fetch_section_slots() == [{'slot_code': 'CS101-A'}]

    def test_verify_tls_false_is_passed_through_with_warning(self):
        with patch('apps.integration.adapter.logger') as mock_logger:
            a = _adapter(verify_tls=False)
        mock_logger.warning.assert_called_once()
        assert 'TLS verification DISABLED' in mock_logger.warning.call_args[0][0]
        with patch.object(a.session, 'request',
                          return_value=_resp(200, [])) as mock_req:
            a.fetch_courses()
            assert mock_req.call_args[1]['verify'] is False

    def test_verify_tls_defaults_true(self):
        a = _adapter()
        with patch.object(a.session, 'request',
                          return_value=_resp(200, [])) as mock_req:
            a.fetch_courses()
            assert mock_req.call_args[1]['verify'] is True


# ── Attendance push ─────────────────────────────────────────────────────────

class TestRestAttendancePush:

    def test_push_sends_idempotency_key_header(self):
        a = _adapter()
        with patch.object(a.session, 'request',
                          return_value=_resp(201, {'reference_id': 'R-1'})) as mock_req:
            res = a.push_attendance({'idempotency_key': 'inst:stu:sess'})
            assert res['status'] == 'success'
            assert res['code'] == 201
            sent_headers = mock_req.call_args[1]['headers']
            assert sent_headers['Idempotency-Key'] == 'inst:stu:sess'

    def test_push_409_is_idempotent_success(self):
        a = _adapter()
        with patch.object(a.session, 'request',
                          return_value=_resp(409, {'detail': 'exists'})):
            res = a.push_attendance({'idempotency_key': 'k'})
            assert res['status'] == 'success'
            assert res['duplicate'] is True
            assert a.last_error is None

    def test_push_empty_body_does_not_crash(self):
        a = _adapter()
        empty = _resp(201, None)
        empty._content = b''
        with patch.object(a.session, 'request', return_value=empty):
            res = a.push_attendance({'idempotency_key': 'k'})
            assert res['status'] == 'success'

    def test_push_failure_reports_actionable_error(self):
        a = _adapter()
        with patch.object(a.session, 'request',
                          return_value=_resp(500, {'detail': 'boom'})):
            res = a.push_attendance({'idempotency_key': 'k'})
            assert res['status'] == 'failed'
            assert 'HTTP 500' in res['error']

    def test_push_without_base_url_is_skipped(self):
        a = RESTSchoolSystemAdapter(base_url='', api_key='')
        assert a.push_attendance({}) == {'status': 'skipped', 'reason': 'not_configured'}


# ── Health + secret safety ──────────────────────────────────────────────────

class TestRestHealthAndSecretSafety:

    def test_health_true_on_2xx(self):
        a = _adapter()
        with patch.object(a.session, 'request', return_value=_resp(200, {'status': 'ok'})):
            assert a.health_check() is True
            assert a.last_error is None

    def test_health_false_on_500(self):
        a = _adapter()
        with patch.object(a.session, 'request', return_value=_resp(500, {})):
            assert a.health_check() is False
            assert 'HTTP 500' in a.last_error

    def test_health_uses_short_timeout(self):
        a = _adapter(timeout=30)
        with patch.object(a.session, 'request',
                          return_value=_resp(200, {})) as mock_req:
            a.health_check()
            assert mock_req.call_args[1]['timeout'] == 10

    def test_api_key_never_leaks_into_errors_or_logs(self):
        secret = 'ULTRA-SECRET-SMS-KEY-ABCDEF'
        a = RESTSchoolSystemAdapter(
            base_url='https://sis.test', api_key=secret, retry_backoff=0,
            max_retries=0)
        boom = requests.ConnectionError(
            f'https://user:{secret}@sis.test refused key {secret}')
        with patch('apps.integration.adapter.logger') as mock_logger:
            with patch.object(a.session, 'request', side_effect=boom):
                res = a.push_attendance({'idempotency_key': 'k'})
        assert res['status'] == 'failed'
        assert secret not in res['error']
        assert secret not in (a.last_error or '')
        # The failure MUST have been logged (non-vacuous) — but redacted.
        assert mock_logger.error.called
        for m in (mock_logger.error, mock_logger.warning,
                  mock_logger.info, mock_logger.exception):
            for call in m.call_args_list:
                assert secret not in ' '.join(str(x) for x in call.args)

    def test_userinfo_urls_redacted_in_describe_error(self):
        msg = RESTSchoolSystemAdapter._describe_error(
            Exception('failed for https://admin:p4ss@sis.test/api/x'))
        assert 'p4ss' not in msg
        assert '***@' in msg


# ── Connection factory ──────────────────────────────────────────────────────

@pytest.mark.django_db
class TestAdapterFromConnection:

    def test_from_connection_reads_rest_options(self, institution):
        from apps.integration.models import SMSConnection
        conn = SMSConnection.objects.create(
            institution=institution, name='Real SIS', adapter_type='rest',
            base_url='https://sis.school.edu', auth_scheme='api_key',
            api_key_header_name='X-School-Token', verify_tls=False,
            endpoint_overrides={'students': '/v9/pupils'})
        conn.set_api_key('conn-secret-key')
        conn.save()
        adapter = get_adapter_for_connection(conn)
        assert isinstance(adapter, RESTSchoolSystemAdapter)
        assert adapter.auth_scheme == 'api_key'
        assert adapter.session.headers['X-School-Token'] == 'conn-secret-key'
        assert adapter.verify_tls is False
        assert adapter.endpoints['students'] == '/v9/pupils'


# ── Serializer validation ───────────────────────────────────────────────────

@pytest.mark.django_db
class TestRestConnectionSerializer:

    def _payload(self, **overrides):
        base = {'name': 'SIS', 'adapter_type': 'rest',
                'base_url': 'https://sis.school.edu'}
        base.update(overrides)
        return base

    def test_valid_rest_options_pass(self):
        from apps.integration.serializers import SMSConnectionSerializer
        s = SMSConnectionSerializer(data=self._payload(
            auth_scheme='basic', auth_username='svc',
            api_key_header_name='X-Token',
            endpoint_overrides={'students': '/v1/learners'},
            verify_tls=False))
        assert s.is_valid(), s.errors
        assert s.validated_data['auth_scheme'] == 'basic'
        assert s.validated_data['endpoint_overrides'] == {'students': '/v1/learners'}

    def test_invalid_auth_scheme_rejected(self):
        from apps.integration.serializers import SMSConnectionSerializer
        s = SMSConnectionSerializer(data=self._payload(auth_scheme='oauth2'))
        assert not s.is_valid()
        assert 'auth_scheme' in s.errors

    def test_basic_without_username_rejected(self):
        from apps.integration.serializers import SMSConnectionSerializer
        s = SMSConnectionSerializer(data=self._payload(auth_scheme='basic'))
        assert not s.is_valid()
        assert 'auth_username' in s.errors

    def test_bad_header_name_rejected(self):
        from apps.integration.serializers import SMSConnectionSerializer
        s = SMSConnectionSerializer(data=self._payload(
            api_key_header_name='Bad Header!'))
        assert not s.is_valid()
        assert 'api_key_header_name' in s.errors

    def test_unknown_endpoint_key_rejected(self):
        from apps.integration.serializers import SMSConnectionSerializer
        s = SMSConnectionSerializer(data=self._payload(
            endpoint_overrides={'nope': '/x'}))
        assert not s.is_valid()
        assert 'endpoint_overrides' in s.errors

    def test_relative_endpoint_path_rejected(self):
        from apps.integration.serializers import SMSConnectionSerializer
        s = SMSConnectionSerializer(data=self._payload(
            endpoint_overrides={'students': 'v1/learners'}))
        assert not s.is_valid()
        assert 'endpoint_overrides' in s.errors


# ── Production startup check: SCHOOL_SYSTEM_AUTH_SCHEME ────────────────────

class TestProductionCheckSmsAuthScheme:

    def _cfg(self, **overrides):
        import types
        base = {
            'SCHOOL_SYSTEM_ADAPTER': 'rest',
            'SCHOOL_SYSTEM_BASE_URL': 'https://sis.school.edu',
            'SCHOOL_SYSTEM_API_KEY': 'real-school-key-abc123',
            'SCHOOL_SYSTEM_AUTH_SCHEME': 'bearer',
            'SCHOOL_SYSTEM_USERNAME': '',
        }
        base.update(overrides)
        return types.SimpleNamespace(**base)

    def test_invalid_auth_scheme_fails_fast(self):
        from facetrack.production_checks import validate_production_settings
        cfg = self._cfg(SCHOOL_SYSTEM_AUTH_SCHEME='oauth2')
        errors = validate_production_settings(settings_obj=cfg, env={})
        assert any('SCHOOL_SYSTEM_AUTH_SCHEME' in e for e in errors)

    def test_basic_without_username_fails_fast(self):
        from facetrack.production_checks import validate_production_settings
        cfg = self._cfg(SCHOOL_SYSTEM_AUTH_SCHEME='basic',
                        SCHOOL_SYSTEM_USERNAME='')
        errors = validate_production_settings(settings_obj=cfg, env={})
        assert any('SCHOOL_SYSTEM_USERNAME' in e for e in errors)

    def test_valid_rest_auth_schemes_pass(self):
        from facetrack.production_checks import validate_production_settings
        for scheme, user in (('bearer', ''), ('api_key', ''), ('basic', 'svc')):
            cfg = self._cfg(SCHOOL_SYSTEM_AUTH_SCHEME=scheme,
                            SCHOOL_SYSTEM_USERNAME=user)
            errors = validate_production_settings(settings_obj=cfg, env={})
            assert not [e for e in errors if 'SCHOOL_SYSTEM' in e]


# ── Inbound webhooks ────────────────────────────────────────────────────────

@pytest.mark.django_db
class TestInboundWebhooks:

    @pytest.fixture
    def api(self):
        from rest_framework.test import APIClient
        return APIClient()

    @pytest.fixture
    def rest_conn(self, institution):
        from apps.integration.models import SMSConnection
        conn = SMSConnection.objects.create(
            institution=institution, name='Real SIS', adapter_type='rest',
            base_url='https://sis.school.edu')
        conn.set_webhook_secret('whsec-test-secret-123')
        conn.save()
        return conn

    def _signed_post(self, api, conn, event, data, secret='whsec-test-secret-123',
                     timestamp=None):
        from apps.integration.webhooks import compute_signature
        body = json.dumps({'event': event, 'data': data}).encode('utf-8')
        ts = str(timestamp if timestamp is not None else int(time.time()))
        sig = compute_signature(secret, ts, body)
        return api.post(
            f'/api/v1/integration/connections/{conn.id}/inbound-webhook/',
            data=body, content_type='application/json',
            HTTP_X_FACETRACK_TIMESTAMP=ts, HTTP_X_FACETRACK_SIGNATURE=sig)

    def test_student_upserted_creates_student(self, api, rest_conn, institution,
                                              department):
        r = self._signed_post(api, rest_conn, 'student.upserted', {
            'student_id': 'UBa26CS0007', 'first_name': 'Amina',
            'last_name': 'Nfor', 'email': 'amina@school.edu',
            'department_code': department.code or department.name,
            'external_id': 'SIS-777',
        })
        assert r.status_code == 200, r.content
        assert r.data['status'] == 'applied'
        from apps.students.models import Student
        stu = Student.objects.get(institution=institution, student_id='UBa26CS0007')
        assert stu.first_name == 'Amina'
        assert stu.external_id == 'SIS-777'

    def test_student_deactivated_disables_student(self, api, rest_conn,
                                                  student_fixture):
        assert student_fixture.is_active is True
        r = self._signed_post(api, rest_conn, 'student.deactivated',
                              {'student_id': student_fixture.student_id})
        assert r.status_code == 200, r.content
        student_fixture.refresh_from_db()
        assert student_fixture.is_active is False

    def test_course_upserted(self, api, rest_conn, institution):
        r = self._signed_post(api, rest_conn, 'course.upserted', {
            'course_code': 'CS301', 'course_title': 'Networks', 'credits': 4})
        assert r.status_code == 200, r.content
        from apps.courses.models import Course
        course = Course.objects.get(institution=institution, course_code='CS301')
        assert course.course_title == 'Networks'
        assert course.credits == 4

    def test_enrollment_upserted(self, api, rest_conn, student_fixture,
                                 course_fixture):
        r = self._signed_post(api, rest_conn, 'enrollment.upserted', {
            'student_id': student_fixture.student_id,
            'course_code': course_fixture.course_code,
            'semester': 'Semester 1', 'academic_year': '2026/2027'})
        assert r.status_code == 200, r.content
        from apps.courses.models import CourseRegistration
        assert CourseRegistration.objects.filter(
            student=student_fixture, course=course_fixture,
            semester='Semester 1', academic_year='2026/2027').exists()

    def test_unknown_event_is_acked_as_ignored(self, api, rest_conn):
        r = self._signed_post(api, rest_conn, 'grade.published', {'x': 1})
        assert r.status_code == 200, r.content
        assert r.data['status'] == 'ignored'

    def test_bad_signature_rejected(self, api, rest_conn):
        r = self._signed_post(api, rest_conn, 'student.upserted',
                              {'student_id': 'X'}, secret='wrong-secret')
        assert r.status_code == 401

    def test_stale_timestamp_rejected(self, api, rest_conn):
        r = self._signed_post(api, rest_conn, 'student.upserted',
                              {'student_id': 'X'},
                              timestamp=int(time.time()) - 3600)
        assert r.status_code == 401

    def test_missing_headers_rejected(self, api, rest_conn):
        r = api.post(
            f'/api/v1/integration/connections/{rest_conn.id}/inbound-webhook/',
            data={'event': 'student.upserted'}, format='json')
        assert r.status_code == 401

    def test_missing_webhook_secret_conflicts(self, api, institution):
        from apps.integration.models import SMSConnection
        conn = SMSConnection.objects.create(
            institution=institution, name='NoSecret', adapter_type='rest',
            base_url='https://sis.school.edu')
        r = self._signed_post(api, conn, 'student.upserted', {}, secret='')
        assert r.status_code == 409

    def test_non_rest_connection_404s(self, api, institution):
        from apps.integration.models import SMSConnection
        conn = SMSConnection.objects.create(
            institution=institution, name='Mock', adapter_type='mock')
        r = self._signed_post(api, conn, 'student.upserted', {})
        assert r.status_code == 404

    def test_malformed_event_dead_letters_with_400(self, api, rest_conn):
        r = self._signed_post(api, rest_conn, 'student.upserted', {'no_id': True})
        assert r.status_code == 400
        from apps.integration.models import DeadLetterWebhook
        assert DeadLetterWebhook.objects.filter(
            connection=rest_conn, event_type='student.upserted').exists()

    def test_webhook_secret_never_leaks_in_responses(self, api, rest_conn):
        r = self._signed_post(api, rest_conn, 'student.upserted',
                              {'student_id': 'X'}, secret='wrong-secret')
        assert r.status_code == 401
        assert 'whsec-test-secret-123' not in r.content.decode()
