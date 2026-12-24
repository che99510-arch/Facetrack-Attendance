"""
Reporting service tests (Milestone 6 gate, spec §5-F).
Tests verify correctness of aggregate computations against a seeded dataset.
"""
import pytest
from django.utils import timezone
from apps.institutions.models import Institution, Faculty, Department
from apps.students.models import Student
from apps.courses.models import Course, CourseRegistration
from apps.sessions.models import AttendanceSession, Classroom
from apps.attendance.models import AttendanceRecord, AttendancePolicy
from apps.users.models import User


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def report_institution(db):
    return Institution.objects.create(name='Report Test Uni', code='RPT')


@pytest.fixture
def report_faculty(report_institution):
    return Faculty.objects.create(institution=report_institution,
                                   name='Faculty of Science')


@pytest.fixture
def report_dept(report_institution, report_faculty):
    return Department.objects.create(institution=report_institution,
                                      faculty=report_faculty,
                                      name='Computer Science')


@pytest.fixture
def report_course(report_institution, report_dept):
    return Course.objects.create(
        institution=report_institution, course_code='CS401',
        course_title='Advanced SE', department=report_dept, credits=3)


@pytest.fixture
def report_policy(report_institution):
    return AttendancePolicy.objects.create(
        institution=report_institution,
        min_eligibility_percent=75.0,
        min_presence_ratio=0.75,
    )


@pytest.fixture
def report_lecturer(db, report_institution):
    return User.objects.create_user(
        email='lect@rpt.edu', username='rpt_lect',
        password='p', role='lecturer', institution=report_institution)


@pytest.fixture
def report_classroom(report_institution):
    return Classroom.objects.create(
        institution=report_institution, code='RPT-101')


@pytest.fixture
def five_students(db, report_institution, report_dept, report_course):
    students = []
    for i in range(5):
        s = Student.objects.create(
            institution=report_institution,
            student_id=f'RPT{i:03d}',
            first_name=f'Student', last_name=f'{i}',
            email=f's{i}@rpt.edu',
            department=report_dept,
        )
        CourseRegistration.objects.create(
            institution=report_institution, student=s,
            course=report_course, semester='S1', academic_year='2024/25')
        students.append(s)
    return students


def _make_session(report_institution, report_course, report_lecturer,
                   report_classroom, offset_days=0):
    from datetime import timedelta
    start = timezone.now() - timedelta(days=offset_days)
    return AttendanceSession.objects.create(
        institution=report_institution, course=report_course,
        lecturer=report_lecturer, classroom=report_classroom,
        session_date=start.date(), start_time=start,
        end_time=start + timedelta(hours=1),
        status='finalized', trigger_type='manual',
        total_registered=5)


def _make_records(session, students, percentages):
    """Create finalized attendance records for students with given percentages."""
    records = []
    for student, pct in zip(students, percentages):
        status = 'present' if pct >= 75 else 'absent'
        records.append(AttendanceRecord.objects.create(
            session=session, student=student,
            course=session.course, status=status,
            attended_seconds=pct * 36,
            eligible_seconds=3600.0,
            attendance_percentage=pct,
        ))
    return records


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCourseSummary:

    def test_all_students_appear_in_summary(self, report_institution, report_course,
                                              report_lecturer, report_classroom,
                                              five_students, report_policy):
        session = _make_session(report_institution, report_course,
                                 report_lecturer, report_classroom)
        _make_records(session, five_students, [80, 90, 70, 85, 60])

        from apps.reporting.services import course_attendance_summary
        rows = course_attendance_summary(report_course, report_institution)
        assert len(rows) == 5

    def test_percentages_match_records(self, report_institution, report_course,
                                        report_lecturer, report_classroom,
                                        five_students, report_policy):
        session = _make_session(report_institution, report_course,
                                 report_lecturer, report_classroom)
        pcts = [80.0, 90.0, 70.0, 85.0, 60.0]
        _make_records(session, five_students, pcts)

        from apps.reporting.services import course_attendance_summary
        rows = course_attendance_summary(report_course, report_institution)
        actual_pcts = {r['student_number']: r['average_percentage'] for r in rows}

        for student, expected_pct in zip(five_students, pcts):
            assert actual_pcts[student.student_id] == pytest.approx(expected_pct, abs=0.1)

    def test_exam_eligibility_correct(self, report_institution, report_course,
                                       report_lecturer, report_classroom,
                                       five_students, report_policy):
        session = _make_session(report_institution, report_course,
                                 report_lecturer, report_classroom)
        # Only students with >= 75% should be eligible
        _make_records(session, five_students, [80, 90, 70, 85, 60])

        from apps.reporting.services import exam_eligibility_report
        rows = exam_eligibility_report(report_course, report_institution)

        eligible_numbers = {r['student_number'] for r in rows if r['is_exam_eligible']}
        ineligible_numbers = {r['student_number'] for r in rows if not r['is_exam_eligible']}

        assert five_students[0].student_id in eligible_numbers   # 80%
        assert five_students[1].student_id in eligible_numbers   # 90%
        assert five_students[2].student_id in ineligible_numbers  # 70%
        assert five_students[4].student_id in ineligible_numbers  # 60%


@pytest.mark.django_db
class TestInstitutionAnalytics:

    def test_analytics_counts_correct(self, report_institution, report_course,
                                       report_lecturer, report_classroom,
                                       five_students, report_policy):
        session = _make_session(report_institution, report_course,
                                 report_lecturer, report_classroom)
        _make_records(session, five_students, [80, 90, 70, 85, 60])

        from apps.reporting.services import institution_analytics
        stats = institution_analytics(report_institution)

        assert stats['total_students'] == 5
        assert stats['total_courses'] == 1
        assert stats['finalized_sessions'] == 1
        assert stats['total_attendance_records'] == 5
        assert stats['present_records'] == 3  # 80%, 90%, 85% = present


@pytest.mark.django_db
class TestCSVExport:

    def test_csv_export_has_correct_headers_and_rows(
            self, report_institution, report_course,
            report_lecturer, report_classroom,
            five_students, report_policy):
        session = _make_session(report_institution, report_course,
                                 report_lecturer, report_classroom)
        _make_records(session, five_students, [80, 90, 70, 85, 60])

        from apps.reporting.services import export_attendance_csv
        csv_bytes = export_attendance_csv(report_course, report_institution)
        content = csv_bytes.decode('utf-8')
        lines = content.strip().split('\n')

        # Header row
        assert 'student_number' in lines[0]
        assert 'is_exam_eligible' in lines[0]
        assert 'student_id' in lines[0]
        # 5 data rows + 1 header = 6 lines
        assert len(lines) == 6
