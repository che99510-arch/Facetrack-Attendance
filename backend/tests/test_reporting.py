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
        # Ratio model (Cameroon exam rule): average_percentage =
        # attended sessions / finalized sessions. Time-fractions inside a
        # session do NOT leak into the course percentage.
        sessions_pcts = [
            [80, 90, 70, 85, 60],   # present: 0, 1, 3
            [80, 60, 70, 85, 90],   # present: 0, 3, 4
            [80, 90, 70, 85, 60],   # present: 0, 1, 3
            [80, 90, 70, 85, 90],   # present: 0, 1, 3, 4
        ]
        for offset, pcts in enumerate(sessions_pcts):
            session = _make_session(report_institution, report_course,
                                     report_lecturer, report_classroom,
                                     offset_days=offset * 7)
            _make_records(session, five_students, pcts)

        from apps.reporting.services import course_attendance_summary
        rows = course_attendance_summary(report_course, report_institution)
        by_number = {r['student_number']: r for r in rows}

        # attended / 4 sessions -> percentage (75% threshold)
        expected = [
            (4, 100.0, True),   # 4/4
            (3, 75.0, True),    # 3/4 — exactly at the 7.5/10-style cutoff
            (0, 0.0, False),    # 0/4
            (4, 100.0, True),   # 4/4
            (2, 50.0, False),   # 2/4 — time-fractions avg 75 but ratio is 50
        ]
        for student, (attended, pct, eligible) in zip(five_students, expected):
            row = by_number[student.student_id]
            assert row['attended'] == attended
            assert row['total_sessions'] == 4
            assert row['average_percentage'] == pytest.approx(pct, abs=0.01)
            assert row['is_exam_eligible'] is eligible
            assert row['is_provisional'] is False  # 4 >= 3 sessions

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


# ---------------------------------------------------------------------------
# League table + provisional eligibility
# ---------------------------------------------------------------------------

def _make_dept_with_data(report_institution, report_faculty, code, name,
                         sessions_spec, lecturer, classroom):
    """Build a department + course + students + finalized sessions.

    sessions_spec: list of (offset_days_ago, [percentages]).
    """
    from apps.courses.models import Course, CourseRegistration
    dept = Department.objects.create(institution=report_institution,
                                     faculty=report_faculty,
                                     name=name, code=code)
    course = Course.objects.create(
        institution=report_institution, course_code=f'{code}101',
        course_title=f'{name} intro', department=dept, credits=3)
    width = max(len(pcts) for _, pcts in sessions_spec)
    students = []
    for i in range(width):
        s = Student.objects.create(
            institution=report_institution, student_id=f'{code}{i:03d}',
            first_name='S', last_name=f'{i}',
            email=f'{code.lower()}{i}@rpt.edu', department=dept)
        CourseRegistration.objects.create(
            institution=report_institution, student=s, course=course,
            semester='S1', academic_year='2024/25')
        students.append(s)
    for offset, pcts in sessions_spec:
        sess = _make_session(report_institution, course, lecturer,
                             classroom, offset_days=offset)
        _make_records(sess, students[:len(pcts)], pcts)
    return dept, course, students


@pytest.mark.django_db
class TestProvisionalEligibility:

    def test_two_sessions_flagged_provisional(self, report_institution,
                                              report_course, report_lecturer,
                                              report_classroom, five_students,
                                              report_policy):
        from apps.reporting.services import course_attendance_summary
        for offset in (1, 2):
            sess = _make_session(report_institution, report_course,
                                 report_lecturer, report_classroom,
                                 offset_days=offset)
            _make_records(sess, five_students, [80, 90, 70, 85, 60])
        rows = course_attendance_summary(report_course, report_institution)
        assert rows and all(r['is_provisional'] for r in rows)

    def test_three_sessions_clears_provisional(self, report_institution,
                                               report_course, report_lecturer,
                                               report_classroom, five_students,
                                               report_policy):
        from apps.reporting.services import course_attendance_summary
        for offset in (1, 2, 3):
            sess = _make_session(report_institution, report_course,
                                 report_lecturer, report_classroom,
                                 offset_days=offset)
            _make_records(sess, five_students, [80, 90, 70, 85, 60])
        rows = course_attendance_summary(report_course, report_institution)
        assert rows and not any(r['is_provisional'] for r in rows)

    def test_student_summary_flags_provisional(self, report_institution,
                                               report_course, report_lecturer,
                                               report_classroom, five_students,
                                               report_policy):
        from apps.reporting.services import student_attendance_summary
        sess = _make_session(report_institution, report_course,
                             report_lecturer, report_classroom)
        _make_records(sess, five_students, [80, 90, 70, 85, 60])
        rows = student_attendance_summary(five_students[0], report_institution)
        assert len(rows) == 1 and rows[0]['is_provisional'] is True


@pytest.mark.django_db
class TestDepartmentLeague:

    def _seed(self, report_institution, report_faculty, report_lecturer,
              report_classroom):
        alpha, _, _ = _make_dept_with_data(
            report_institution, report_faculty, 'AA', 'Alpha',
            [(1, [80, 80]), (2, [80, 80]), (3, [80, 80]),
             (30, [80, 60]), (31, [80, 60])],
            report_lecturer, report_classroom)
        beta, _, _ = _make_dept_with_data(
            report_institution, report_faculty, 'BB', 'Beta',
            [(1, [90, 90])],
            report_lecturer, report_classroom)
        return alpha, beta

    def test_ranking_and_qualifier(self, report_institution, report_faculty,
                                   report_lecturer, report_classroom):
        from apps.reporting.services import department_league_table
        alpha, beta = self._seed(report_institution, report_faculty,
                                 report_lecturer, report_classroom)
        payload = department_league_table(report_institution)
        assert payload['window_weeks'] == 4
        assert payload['min_sessions'] == 3
        rows = payload['departments']
        assert [r['name'] for r in rows] == ['Alpha', 'Beta']
        assert (rows[0]['rank'], rows[0]['qualified']) == (1, True)
        assert rows[0]['sessions'] == 3
        assert rows[0]['attendance_pct'] == 100.0
        # One 100% session must NOT top the table: unranked provisional.
        assert (rows[1]['rank'], rows[1]['qualified']) == (None, False)

    def test_delta_compares_windows(self, report_institution, report_faculty,
                                    report_lecturer, report_classroom):
        from apps.reporting.services import department_league_table
        self._seed(report_institution, report_faculty,
                   report_lecturer, report_classroom)
        rows = department_league_table(report_institution)['departments']
        alpha = next(r for r in rows if r['name'] == 'Alpha')
        # Current window 4/4 present (100%), prior window 2/4 (50%).
        assert alpha['delta_pts'] == 50.0
        beta = next(r for r in rows if r['name'] == 'Beta')
        assert beta['delta_pts'] is None  # no prior-window records

    def test_series_and_scoping(self, report_institution, report_faculty,
                                report_lecturer, report_classroom):
        from apps.reporting.services import department_league_table
        alpha, beta = self._seed(report_institution, report_faculty,
                                 report_lecturer, report_classroom)
        rows = department_league_table(report_institution)['departments']
        assert all(len(r['trend']) == 8 for r in rows)
        scoped = department_league_table(
            report_institution, department_id=beta.id)['departments']
        assert [r['name'] for r in scoped] == ['Beta']

    def test_department_trends_endpoint(self, report_institution,
                                        report_faculty, report_lecturer,
                                        report_classroom):
        from rest_framework.test import APIClient
        from apps.institutions.models import InstitutionMembership
        self._seed(report_institution, report_faculty,
                   report_lecturer, report_classroom)
        admin = User.objects.create_user(
            email='repadmin@rpt.edu', username='repadmin', password='p',
            role='school_admin', institution=report_institution,
            is_verified=True)
        InstitutionMembership.objects.create(
            user=admin, institution=report_institution,
            role='school_admin', is_default=True)
        client = APIClient()
        client.force_authenticate(user=admin)
        r = client.get('/api/v1/reporting/trends/departments/')
        assert r.status_code == 200, r.content[:400]
        assert [d['name'] for d in r.data['departments']] == ['Alpha', 'Beta']


@pytest.mark.django_db
class TestRatioEligibility:
    """Exam rule = attended sessions / total sessions (Cameroon 7.5/10 model)."""

    def _manual_record(self, session, student, status, pct):
        return AttendanceRecord.objects.create(
            session=session, student=student,
            course=session.course, status=status,
            attended_seconds=pct * 36,
            eligible_seconds=3600.0,
            attendance_percentage=pct,
        )

    def test_status_not_minutes_drives_ratio(self, report_institution,
                                             report_course, report_lecturer,
                                             report_classroom, five_students,
                                             report_policy):
        # A barely-present session (75.0% of minutes) counts exactly the
        # same as a full session; a 74.9% session counts as absent.
        s0 = _make_session(report_institution, report_course,
                           report_lecturer, report_classroom, offset_days=7)
        s1 = _make_session(report_institution, report_course,
                           report_lecturer, report_classroom, offset_days=0)
        self._manual_record(s0, five_students[0], 'present', 75.0)
        self._manual_record(s1, five_students[0], 'present', 100.0)
        self._manual_record(s0, five_students[1], 'absent', 74.9)
        self._manual_record(s1, five_students[1], 'present', 100.0)

        from apps.reporting.services import course_attendance_summary
        rows = course_attendance_summary(report_course, report_institution)
        by_number = {r['student_number']: r for r in rows}

        assert by_number[five_students[0].student_id]['average_percentage'] == 100.0
        assert by_number[five_students[0].student_id]['is_exam_eligible'] is True
        assert by_number[five_students[1].student_id]['average_percentage'] == 50.0
        assert by_number[five_students[1].student_id]['is_exam_eligible'] is False

    def test_late_counts_as_attended(self, report_institution, report_course,
                                     report_lecturer, report_classroom,
                                     five_students, report_policy):
        s0 = _make_session(report_institution, report_course,
                           report_lecturer, report_classroom, offset_days=7)
        s1 = _make_session(report_institution, report_course,
                           report_lecturer, report_classroom, offset_days=0)
        self._manual_record(s0, five_students[0], 'late', 80.0)
        self._manual_record(s1, five_students[0], 'absent', 10.0)

        from apps.reporting.services import course_attendance_summary
        rows = course_attendance_summary(report_course, report_institution)
        row = next(r for r in rows
                   if r['student_number'] == five_students[0].student_id)
        assert row['attended'] == 1
        assert row['average_percentage'] == 50.0

    def test_student_summary_uses_ratio(self, report_institution, report_course,
                                        report_lecturer, report_classroom,
                                        five_students, report_policy):
        for offset in (21, 14, 7, 0):
            sess = _make_session(report_institution, report_course,
                                 report_lecturer, report_classroom,
                                 offset_days=offset)
            # Student 0 present every time; student 4 only twice.
            pcts = [90, 90, 90, 90, 90] if offset in (21, 0) else [90, 60, 60, 60, 60]
            _make_records(sess, five_students, pcts)

        from apps.reporting.services import student_attendance_summary
        rows = student_attendance_summary(five_students[4], report_institution)
        assert len(rows) == 1
        assert rows[0]['attended'] == 2
        assert rows[0]['total_sessions'] == 4
        assert rows[0]['average_percentage'] == 50.0
        assert rows[0]['is_exam_eligible'] is False
        assert rows[0]['is_provisional'] is False

    def test_platform_avg_is_ratio(self, report_institution, report_course,
                                   report_lecturer, report_classroom,
                                   five_students, report_policy):
        session = _make_session(report_institution, report_course,
                                 report_lecturer, report_classroom)
        _make_records(session, five_students, [80, 90, 70, 85, 60])

        from apps.reporting.services import institution_analytics
        stats = institution_analytics(report_institution)
        # 3 of 5 records present -> 60%, not the 77.0 time-fraction mean.
        assert stats['platform_avg_attendance_pct'] == 60.0
