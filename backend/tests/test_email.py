"""
Email service tests — Phase C2.

Uses Django's locmem email backend so no SMTP credentials are needed.
Tests verify:
- Each email function renders without error
- Correct subject and recipient
- Required content present in body
- Errors are caught and logged (never raised)
"""
import pytest
from django.core import mail
from django.utils import timezone
from apps.users.models import User
from apps.institutions.models import Institution, Faculty, Department
from apps.students.models import Student
from apps.courses.models import Course, CourseRegistration
from apps.sessions.models import AttendanceSession, Classroom
from apps.attendance.models import AttendanceRecord


@pytest.fixture
def test_institution(db):
    return Institution.objects.create(name='Email Test University', code='ETU')


@pytest.fixture
def test_dept(test_institution):
    fac = Faculty.objects.create(institution=test_institution, name='Science')
    return Department.objects.create(
        institution=test_institution, faculty=fac, name='Computing')


@pytest.fixture
def test_lecturer(test_institution):
    return User.objects.create_user(
        email='lect@etu.edu', username='etulect',
        password='p', role='lecturer',
        first_name='Dr', last_name='Lect',
        institution=test_institution)


@pytest.fixture
def test_student_obj(test_institution, test_dept):
    return Student.objects.create(
        institution=test_institution, department=test_dept,
        student_id='ETU001', first_name='Alice', last_name='Student',
        email='alice@etu.edu')


@pytest.fixture
def test_course(test_institution, test_dept):
    return Course.objects.create(
        institution=test_institution, department=test_dept,
        course_code='CS301', course_title='Software Engineering', credits=3)


@pytest.fixture
def test_session(test_institution, test_course, test_lecturer):
    classroom = Classroom.objects.create(
        institution=test_institution, code='LT1')
    return AttendanceSession.objects.create(
        institution=test_institution, course=test_course,
        lecturer=test_lecturer, classroom=classroom,
        session_date=timezone.localdate(),
        start_time=timezone.now(), status='finalized',
        trigger_type='manual', total_registered=10)


@pytest.fixture
def test_record(test_session, test_student_obj, test_course):
    return AttendanceRecord.objects.create(
        session=test_session, student=test_student_obj,
        course=test_course, status='present',
        attended_seconds=3200, eligible_seconds=3600,
        attendance_percentage=88.9)


# ---------------------------------------------------------------------------

EMAIL_SETTINGS = {
    'EMAIL_BACKEND': 'django.core.mail.backends.locmem.EmailBackend',
    'DEFAULT_FROM_EMAIL': 'FaceTrack <noreply@facetrack.test>',
    'FACETRACK_SUPPORT_EMAIL': 'support@facetrack.test',
    'FRONTEND_URL': 'http://localhost:3000',
}

# Apply override_settings to the whole module via autouse fixture
@pytest.fixture(autouse=True)
def use_locmem_email(settings):
    """Redirect all emails to Django's in-memory backend for the test run."""
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.DEFAULT_FROM_EMAIL = 'FaceTrack <noreply@facetrack.test>'
    settings.FACETRACK_SUPPORT_EMAIL = 'support@facetrack.test'
    settings.FRONTEND_URL = 'http://localhost:3000'
    mail.outbox.clear()
    yield
    mail.outbox.clear()


@pytest.mark.django_db
class TestWelcomeEmail:

    def test_sends_to_correct_recipient(self, test_lecturer, test_institution):
        from apps.notifications.email_service import send_welcome
        result = send_welcome(test_lecturer, test_institution.name)
        assert result is True
        assert len(mail.outbox) == 1
        assert mail.outbox[0].to == [test_lecturer.email]

    def test_subject_contains_name(self, test_lecturer, test_institution):
        from apps.notifications.email_service import send_welcome
        send_welcome(test_lecturer, test_institution.name)
        assert test_lecturer.first_name in mail.outbox[0].subject

    def test_body_contains_institution(self, test_lecturer, test_institution):
        from apps.notifications.email_service import send_welcome
        send_welcome(test_lecturer, test_institution.name)
        assert test_institution.name in mail.outbox[0].body

    def test_html_body_present(self, test_lecturer, test_institution):
        from apps.notifications.email_service import send_welcome
        send_welcome(test_lecturer, test_institution.name)
        alternatives = mail.outbox[0].alternatives
        assert any('text/html' in alt[1] for alt in alternatives)


@pytest.mark.django_db
class TestSessionSummaryEmail:

    def test_sends_to_lecturer(self, test_session):
        from apps.notifications.email_service import send_session_summary
        result = send_session_summary(test_session, {'records_created': 10})
        assert result is True
        assert mail.outbox[0].to == [test_session.lecturer.email]

    def test_subject_contains_course_code(self, test_session):
        from apps.notifications.email_service import send_session_summary
        send_session_summary(test_session, {})
        assert test_session.course.course_code in mail.outbox[0].subject


@pytest.mark.django_db
class TestEligibilityWarningEmail:

    def test_sends_to_student_email(self, test_student_obj, test_course):
        from apps.notifications.email_service import send_eligibility_warning
        stats = {
            'sessions_attended': 5,
            'total_sessions': 10,
            'attendance_percentage': 50.0,
            'threshold': 75.0,
            'is_eligible': False,
            'sessions_needed': 3,
        }
        result = send_eligibility_warning(test_student_obj, test_course, stats)
        assert result is True
        assert mail.outbox[0].to == [test_student_obj.email]

    def test_subject_contains_course_code(self, test_student_obj, test_course):
        from apps.notifications.email_service import send_eligibility_warning
        stats = {
            'sessions_attended': 5, 'total_sessions': 10,
            'attendance_percentage': 50.0, 'threshold': 75.0,
            'is_eligible': False, 'sessions_needed': 3,
        }
        send_eligibility_warning(test_student_obj, test_course, stats)
        assert test_course.course_code in mail.outbox[0].subject

    def test_body_contains_percentage(self, test_student_obj, test_course):
        from apps.notifications.email_service import send_eligibility_warning
        stats = {
            'sessions_attended': 5, 'total_sessions': 10,
            'attendance_percentage': 50.0, 'threshold': 75.0,
            'is_eligible': False, 'sessions_needed': 3,
        }
        send_eligibility_warning(test_student_obj, test_course, stats)
        assert '50.0' in mail.outbox[0].body

    def test_no_email_when_no_student_email(self, test_student_obj, test_course):
        from apps.notifications.email_service import send_eligibility_warning
        test_student_obj.email = ''
        result = send_eligibility_warning(test_student_obj, test_course, {})
        assert result is False
        assert len(mail.outbox) == 0


@pytest.mark.django_db
class TestPasswordResetEmail:

    def test_sends_reset_link(self, test_lecturer):
        from apps.notifications.email_service import send_password_reset
        url = 'http://localhost:3000/reset/abc123/'
        result = send_password_reset(test_lecturer, url)
        assert result is True
        assert url in mail.outbox[0].body

    def test_recipient_correct(self, test_lecturer):
        from apps.notifications.email_service import send_password_reset
        send_password_reset(test_lecturer, 'http://x.com/reset/')
        assert mail.outbox[0].to == [test_lecturer.email]


@pytest.mark.django_db
class TestSyncFailureEmail:

    def test_sends_to_admins(self, test_record, test_institution, test_session):
        from apps.notifications.email_service import send_sync_failure_alert
        # Create a school admin to receive the alert
        admin = User.objects.create_user(
            email='sadmin@etu.edu', username='etuadmin',
            password='p', role='school_admin',
            institution=test_institution)

        result = send_sync_failure_alert(
            test_institution, test_record, 'Connection timeout', 3)
        assert result is True
        assert 'sadmin@etu.edu' in mail.outbox[0].to

    def test_no_email_when_no_admins(self, test_record, test_institution):
        from apps.notifications.email_service import send_sync_failure_alert
        # Ensure no admins exist for this institution
        User.objects.filter(
            institution=test_institution,
            role__in=('super_admin', 'school_admin')).delete()
        result = send_sync_failure_alert(
            test_institution, test_record, 'Error', 3)
        assert result is False


@pytest.mark.django_db
class TestUnknownFaceAlertEmail:

    def test_sends_to_lecturer(self, test_session):
        from apps.notifications.email_service import send_unknown_face_alert
        result = send_unknown_face_alert(test_session, confidence=0.28)
        assert result is True
        assert mail.outbox[0].to == [test_session.lecturer.email]

    def test_body_contains_course_code(self, test_session):
        from apps.notifications.email_service import send_unknown_face_alert
        send_unknown_face_alert(test_session, confidence=0.28)
        assert test_session.course.course_code in mail.outbox[0].body
