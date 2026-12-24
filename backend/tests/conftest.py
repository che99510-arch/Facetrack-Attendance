"""
Pytest fixtures for FaceTrack tests — multi-tenant baseline (M2).
"""
import pytest
from django.utils import timezone
from apps.users.models import User
from apps.institutions.models import Institution, Faculty, Department, AcademicLevel
from apps.students.models import Student
from apps.courses.models import Course, CourseRegistration
from apps.cameras.models import CameraSource
from apps.sessions.models import AttendanceSession, Classroom
from apps.attendance.models import AttendanceRecord


@pytest.fixture
def institution(db):
    return Institution.objects.create(name='Test University', code='TESTU',
                                      status='active')


@pytest.fixture
def faculty(institution):
    return Faculty.objects.create(institution=institution, name='Engineering')


@pytest.fixture
def department(institution, faculty):
    return Department.objects.create(institution=institution, faculty=faculty,
                                     name='Computer Science')


@pytest.fixture
def academic_level(institution):
    return AcademicLevel.objects.create(institution=institution, name='300 Level', order=3)


@pytest.fixture
def admin_user(db):
    return User.objects.create_user(
        email='admin@test.com', username='admin',
        password='testpass123', role='super_admin'
    )


@pytest.fixture
def lecturer_fixture(db):
    return User.objects.create_user(
        email='lecturer@test.com', username='lecturer',
        password='testpass123', role='lecturer',
        first_name='Dr', last_name='Smith'
    )


@pytest.fixture
def student_user(db):
    return User.objects.create_user(
        email='student@test.com', username='student',
        password='testpass123', role='student'
    )


@pytest.fixture
def student_fixture(db, institution, department, student_user):
    return Student.objects.create(
        institution=institution,
        user=student_user,
        student_id='STU001',
        first_name='John',
        last_name='Doe',
        email='student@test.com',
        department=department,
    )


@pytest.fixture
def course_fixture(db, institution, department):
    return Course.objects.create(
        institution=institution,
        course_code='CS101',
        course_title='Introduction to Computer Science',
        department=department,
        credits=3,
    )


@pytest.fixture
def classroom_fixture(db, institution):
    return Classroom.objects.create(institution=institution, code='ROOM-101',
                                    name='Lecture Room 101', capacity=100)


@pytest.fixture
def session_fixture(db, institution, course_fixture, lecturer_fixture, classroom_fixture):
    return AttendanceSession.objects.create(
        institution=institution,
        course=course_fixture,
        lecturer=lecturer_fixture,
        classroom=classroom_fixture,
        session_date=timezone.localdate(),
        start_time=timezone.now(),
        status='active',
        trigger_type='manual',
        total_registered=30,
    )


@pytest.fixture
def pending_record_fixture(db, session_fixture, student_fixture, course_fixture):
    return AttendanceRecord.objects.create(
        session=session_fixture,
        student=student_fixture,
        course=course_fixture,
        status='pending_verification',
        attended_seconds=0.0,
        eligible_seconds=3600.0,
        attendance_percentage=0.0,
    )
