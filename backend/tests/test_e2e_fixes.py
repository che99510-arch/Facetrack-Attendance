"""Regression tests for E2E-loop findings (Dec 2026).

E2E-01: ``HasPermission.message`` / ``CanGradeAttendance.message`` were bound
methods; DRF stringified them into the 403 response body. They must be strings.
E2E-02: ``FACE_ENGINE_BACKEND=stub`` test double — deterministic embeddings,
blank-frame handling, and fail-closed refusal when DEBUG=False.
"""
import numpy as np
import pytest
from django.test import RequestFactory, override_settings

from facetrack.permissions import CanGradeAttendance, HasPermission


class _Anon:
    is_authenticated = False
    role = ''


class _User:
    is_authenticated = True

    def __init__(self, role, **flags):
        self.role = role
        for key, value in flags.items():
            setattr(self, f'effective_{key}', value)


def _request():
    return RequestFactory().post('/api/v1/attendance/records/x/override/')


@pytest.mark.django_db
class TestPermissionMessages:
    def test_base_message_is_string(self):
        assert isinstance(HasPermission.message, str)
        assert not callable(HasPermission.message)

    def test_grade_message_is_string(self):
        assert isinstance(CanGradeAttendance.message, str)
        assert not callable(CanGradeAttendance.message)

    def test_operator_gets_operator_message(self):
        perm = CanGradeAttendance('can_override_attendance')
        request = _request()
        request.user = _User('technical_operator', can_override_attendance=True)
        assert perm.has_permission(request, None) is False
        assert 'Technical operators' in perm.message

    def test_non_operator_gets_generic_message(self):
        perm = CanGradeAttendance('can_override_attendance')
        request = _request()
        request.user = _User('lecturer', can_override_attendance=False)
        assert perm.has_permission(request, None) is False
        assert perm.message == HasPermission.message
        assert 'bound method' not in str(perm.message)

    def test_flagged_user_passes(self):
        perm = CanGradeAttendance('can_override_attendance')
        request = _request()
        request.user = _User('school_admin', can_override_attendance=True)
        assert perm.has_permission(request, None) is True


@pytest.mark.django_db
class TestStubEngineBackend:
    def _reset(self, monkeypatch, debug, backend='stub'):
        from apps.embeddings import engine as eng
        monkeypatch.setattr(eng, '_insight_app', None)
        monkeypatch.setitem(eng.FACE_SETTINGS, 'ENGINE_BACKEND', backend)
        return eng

    def test_stub_refuses_without_debug(self, monkeypatch):
        eng = self._reset(monkeypatch, debug=False)
        with override_settings(DEBUG=False):
            with pytest.raises(RuntimeError, match='refuses to run'):
                eng._get_insight_app()

    def test_stub_deterministic_with_debug(self, monkeypatch):
        eng = self._reset(monkeypatch, debug=True)
        with override_settings(DEBUG=True):
            app = eng._get_insight_app()
        rng = np.random.RandomState(3)
        img = (rng.rand(120, 160, 3) * 255).astype(np.uint8)
        faces1 = app.get(img)
        faces2 = app.get(img.copy())
        assert len(faces1) == 1 == len(faces2)
        assert faces1[0].normed_embedding.shape == (512,)
        assert np.allclose(faces1[0].normed_embedding,
                           faces2[0].normed_embedding)
        assert faces1[0].bbox.shape == (4,)

    def test_stub_blank_frame_has_no_faces(self, monkeypatch):
        eng = self._reset(monkeypatch, debug=True)
        with override_settings(DEBUG=True):
            app = eng._get_insight_app()
        assert app.get(np.zeros((120, 160, 3), np.uint8)) == []

    def test_stub_distinct_images_differ(self, monkeypatch):
        eng = self._reset(monkeypatch, debug=True)
        with override_settings(DEBUG=True):
            app = eng._get_insight_app()
        a = (np.random.RandomState(11).rand(120, 160, 3) * 255).astype(np.uint8)
        b = (np.random.RandomState(77).rand(120, 160, 3) * 255).astype(np.uint8)
        va = app.get(a)[0].normed_embedding
        vb = app.get(b)[0].normed_embedding
        assert float(np.dot(va, vb)) < 0.35
