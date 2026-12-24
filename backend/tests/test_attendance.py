"""
Attendance service tests — updated for interval-based model (M3).
"""
import pytest
from unittest.mock import patch
from django.utils import timezone


@pytest.mark.django_db
class TestObservationRecording:
    def test_observation_created_high_confidence(self, session_fixture, student_fixture):
        """High-confidence detection creates an accepted observation."""
        from apps.attendance.services import AttendanceService
        from apps.attendance.models import AttendanceObservation, AttendancePolicy

        AttendancePolicy.objects.create(
            institution=session_fixture.institution,
            high_confidence_threshold=0.95,
            low_confidence_threshold=0.80,
        )

        with patch('apps.attendance.services.AttendanceService._broadcast_observation'):
            obs = AttendanceService.record_observation(
                session=session_fixture,
                student_id=str(student_fixture.id),
                confidence=0.97,
                source='auto_high',
            )

        assert obs is not None
        assert obs.verification_state == AttendanceObservation.VerificationState.ACCEPTED

    def test_low_confidence_observation_is_unverified(self, session_fixture, student_fixture):
        """Low-confidence detection creates an unverified observation."""
        from apps.attendance.services import AttendanceService
        from apps.attendance.models import AttendanceObservation, AttendancePolicy

        AttendancePolicy.objects.create(
            institution=session_fixture.institution,
            high_confidence_threshold=0.95,
            low_confidence_threshold=0.80,
        )

        with patch('apps.attendance.services.AttendanceService._broadcast_observation'):
            obs = AttendanceService.record_observation(
                session=session_fixture,
                student_id=str(student_fixture.id),
                confidence=0.85,
                source='auto_low',
            )

        assert obs is not None
        assert obs.verification_state == AttendanceObservation.VerificationState.UNVERIFIED

    def test_below_threshold_returns_none(self, session_fixture, student_fixture):
        """Confidence below low threshold is not recorded as an observation."""
        from apps.attendance.services import AttendanceService
        from apps.attendance.models import AttendancePolicy

        AttendancePolicy.objects.create(
            institution=session_fixture.institution,
            high_confidence_threshold=0.95,
            low_confidence_threshold=0.80,
        )

        with patch('apps.attendance.services.AttendanceService._broadcast_observation'):
            obs = AttendanceService.record_observation(
                session=session_fixture,
                student_id=str(student_fixture.id),
                confidence=0.60,
            )

        assert obs is None


@pytest.mark.django_db
class TestApprovalWorkflow:
    def test_verify_observation_accepted(self, session_fixture, student_fixture, lecturer_fixture):
        from apps.attendance.services import AttendanceService
        from apps.attendance.models import AttendanceObservation, AttendancePolicy

        AttendancePolicy.objects.create(institution=session_fixture.institution)

        obs = AttendanceObservation.objects.create(
            session=session_fixture,
            student=student_fixture,
            observed_at=timezone.now(),
            confidence_score=0.85,
            source='auto_low',
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        )

        result = AttendanceService.verify_observation(obs, accepted=True,
                                                       verified_by=lecturer_fixture)

        assert result.verification_state == AttendanceObservation.VerificationState.ACCEPTED
        assert result.verified_by == lecturer_fixture

    def test_verify_observation_rejected(self, session_fixture, student_fixture, lecturer_fixture):
        from apps.attendance.services import AttendanceService
        from apps.attendance.models import AttendanceObservation, AttendancePolicy

        AttendancePolicy.objects.create(institution=session_fixture.institution)

        obs = AttendanceObservation.objects.create(
            session=session_fixture,
            student=student_fixture,
            observed_at=timezone.now(),
            confidence_score=0.85,
            source='auto_low',
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        )

        result = AttendanceService.verify_observation(obs, accepted=False,
                                                       verified_by=lecturer_fixture)

        assert result.verification_state == AttendanceObservation.VerificationState.REJECTED
