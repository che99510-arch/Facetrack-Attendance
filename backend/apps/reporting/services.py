"""
Reporting services — institution-scoped aggregation over finalized attendance.
All queries are read-only; no data is mutated here.
"""
from django.db.models import Count, Q

# Eligibility computed from fewer finalized sessions than this is flagged
# provisional (early-semester volatility): the number is shown, but the UI
# badges it as not-yet-decisive.
PROVISIONAL_MIN_SESSIONS = 3


def student_attendance_summary(student, institution, semester=None, academic_year=None):
    """
    Attendance summary for one student across all courses.
    Returns list of dicts: one per course with percentage and eligibility.
    """
    from apps.attendance.models import AttendanceRecord, AttendancePolicy

    qs = AttendanceRecord.objects.filter(
        student=student,
        session__institution=institution,
    ).select_related('course', 'session')

    if semester:
        qs = qs.filter(session__timetable__semester=semester)
    if academic_year:
        qs = qs.filter(session__timetable__academic_year=academic_year)

    # Group by course
    from collections import defaultdict
    by_course = defaultdict(list)
    for rec in qs:
        by_course[rec.course_id].append(rec)

    results = []
    for course_id, records in by_course.items():
        course = records[0].course
        policy = AttendancePolicy.for_session(records[0].session)
        total_sessions = len(records)
        present_count = sum(1 for r in records if r.status in ('present', 'late'))
        # Exam-eligibility model: share of SESSIONS attended (present/late),
        # not average share of session-time. 1 of 2 sessions = 50%,
        # regardless of minutes seen inside each session.
        avg_pct = (present_count / total_sessions * 100) if total_sessions else 0.0
        eligible = avg_pct >= policy.min_eligibility_percent
        results.append({
            'course_id': str(course_id),
            'course_code': course.course_code,
            'course_title': course.course_title,
            'total_sessions': total_sessions,
            'attended': present_count,
            'absent': total_sessions - present_count,
            'average_percentage': round(avg_pct, 1),
            'is_exam_eligible': eligible,
            'is_provisional': total_sessions < PROVISIONAL_MIN_SESSIONS,
            'eligibility_threshold': policy.min_eligibility_percent,
        })
    return sorted(results, key=lambda r: r['course_code'])


def course_attendance_summary(course, institution):
    """
    Attendance summary for one course: per-student percentages and eligibility.
    """
    from apps.attendance.models import AttendanceRecord, AttendancePolicy
    from apps.courses.models import CourseRegistration

    registrations = CourseRegistration.objects.filter(
        course=course, institution=institution
    ).select_related('student')

    total_sessions = course.sessions.filter(
        institution=institution, status='finalized').count()

    results = []
    for reg in registrations:
        student = reg.student
        records = AttendanceRecord.objects.filter(
            student=student, course=course,
            session__institution=institution,
            session__status='finalized',
        )
        attended = records.filter(
            status__in=('present', 'late')).count()
        # Ratio model: attended sessions / finalized sessions (e.g. 9/10
        # = 90%). The per-record time-fraction field is NOT averaged here.
        avg_pct = (attended / total_sessions * 100) if total_sessions else 0.0

        # Use the first session's policy
        first_session = course.sessions.filter(
            institution=institution, status='finalized').first()
        policy = (AttendancePolicy.for_session(first_session)
                  if first_session else None)
        eligible = (avg_pct >= policy.min_eligibility_percent
                    if policy else avg_pct >= 75.0)

        results.append({
            'student_id': str(student.id),
            'student_number': student.student_id,
            'student_name': student.full_name,
            'total_sessions': total_sessions,
            'attended': attended,
            'absent': total_sessions - attended,
            'average_percentage': round(avg_pct, 1),
            'is_exam_eligible': eligible,
            'is_provisional': total_sessions < PROVISIONAL_MIN_SESSIONS,
        })
    return sorted(results, key=lambda r: r['student_number'])


def department_attendance_report(department, institution, academic_year=None):
    """
    Aggregate attendance stats grouped by course for a department.
    """
    from apps.attendance.models import AttendanceRecord
    from apps.courses.models import Course

    courses = Course.objects.filter(
        institution=institution, department=department, is_active=True)

    rows = []
    for course in courses:
        qs = AttendanceRecord.objects.filter(
            course=course, session__institution=institution,
            session__status='finalized')
        if academic_year:
            qs = qs.filter(
                session__timetable__academic_year=academic_year)
        agg = qs.aggregate(
            total=Count('id'),
            present=Count('id', filter=Q(status__in=('present', 'late'))),
        )
        total = agg['total'] or 0
        present = agg['present'] or 0
        avg_pct = (present / total * 100) if total else 0.0
        rows.append({
            'course_id': str(course.id),
            'course_code': course.course_code,
            'course_title': course.course_title,
            'total_records': total,
            'present_records': present,
            'average_percentage': round(avg_pct, 1),
        })
    return rows


def institution_analytics(institution, department_id=None):
    """
    Platform-level aggregate stats for an institution.

    When ``department_id`` is given (department_admin callers), every
    count is scoped to that department; otherwise institution-wide.
    """
    from apps.attendance.models import AttendanceRecord
    from apps.courses.models import Course
    from apps.embeddings.models import DataDeletionReceipt
    from apps.sessions.models import AttendanceSession
    from apps.students.models import Student

    student_qs = Student.objects.filter(institution=institution, is_active=True)
    course_qs = Course.objects.filter(institution=institution, is_active=True)
    session_qs = AttendanceSession.objects.filter(institution=institution)
    record_qs = AttendanceRecord.objects.filter(session__institution=institution)
    if department_id is not None:
        student_qs = student_qs.filter(department_id=department_id)
        course_qs = course_qs.filter(department_id=department_id)
        session_qs = session_qs.filter(course__department_id=department_id)
        record_qs = record_qs.filter(course__department_id=department_id)

    total_students = student_qs.count()
    total_courses = course_qs.count()
    total_sessions = session_qs.count()
    finalized_sessions = session_qs.filter(status='finalized').count()

    all_records = record_qs
    agg = all_records.aggregate(
        total_records=Count('id'),
        present=Count('id', filter=Q(status__in=('present', 'late'))),
    )
    total_records = agg['total_records'] or 0
    present_records = agg['present'] or 0
    platform_avg = (present_records / total_records * 100) if total_records else 0.0
    anonymized_records = all_records.filter(is_anonymized=True).count()
    deletion_receipts_count = DataDeletionReceipt.objects.filter(institution=institution).count()

    return {
        'total_students': total_students,
        'total_courses': total_courses,
        'total_sessions': total_sessions,
        'finalized_sessions': finalized_sessions,
        'total_attendance_records': total_records,
        'present_records': present_records,
        'anonymized_historical_records': anonymized_records,
        'deletion_receipts_count': deletion_receipts_count,
        'platform_avg_attendance_pct': round(platform_avg, 1),
    }


def weekly_attendance_trend(institution, weeks=8, department_id=None):
    """
    Per-week attendance totals for the trailing ``weeks`` weeks.

    Returns a list of dicts (oldest first):
    [{week_start, week_label, sessions, present, total, attendance_pct}].
    Weeks are computed in UTC from finalized + closed sessions.
    When ``department_id`` is given, records are scoped to that department.
    """
    from datetime import timedelta
    from django.utils import timezone
    from apps.attendance.models import AttendanceRecord

    weeks = max(1, min(int(weeks or 8), 26))
    today = timezone.now().date()
    # Monday of the current week (UTC)
    this_monday = today - timedelta(days=today.weekday())

    trend = []
    for offset in range(weeks - 1, -1, -1):
        week_start = this_monday - timedelta(weeks=offset)
        week_end = week_start + timedelta(days=7)
        records = AttendanceRecord.objects.filter(
            session__institution=institution,
            session__status__in=('finalized', 'closed'),
            session__start_time__date__gte=week_start,
            session__start_time__date__lt=week_end,
        )
        if department_id is not None:
            records = records.filter(course__department_id=department_id)
        agg = records.aggregate(
            total=Count('id'),
            present=Count('id', filter=Q(status__in=('present', 'late'))),
        )
        total = agg['total'] or 0
        present = agg['present'] or 0
        trend.append({
            'week_start': week_start.isoformat(),
            'week_label': week_start.strftime('%b %d'),
            'sessions': records.values('session_id').distinct().count(),
            'present': present,
            'total': total,
            'attendance_pct': round(present / total * 100, 1) if total else 0.0,
        })
    return trend


def department_league_table(institution, weeks=8, min_sessions=3,
                            department_id=None):
    """
    Per-department attendance standings + weekly series for overlay charts.

    Current window: trailing 4 weeks of finalized/closed sessions.
    Delta: current-window pct minus the preceding 4-week pct (None when the
    department has no prior-window records). Departments with fewer than
    ``min_sessions`` sessions in the current window are listed as
    provisional (unranked) so one lucky session cannot top the table.
    """
    from datetime import timedelta
    from django.utils import timezone
    from apps.attendance.models import AttendanceRecord
    from apps.institutions.models import Department

    weeks = max(2, min(int(weeks or 8), 26))
    min_sessions = max(1, int(min_sessions or 3))
    today = timezone.now().date()
    this_monday = today - timedelta(days=today.weekday())
    window = 4
    cur_start = this_monday - timedelta(weeks=window - 1)
    prev_start = cur_start - timedelta(weeks=window)

    depts = Department.objects.filter(
        institution=institution).order_by('name')
    if department_id is not None:
        depts = depts.filter(pk=department_id)

    rows = []
    for dept in depts:
        base = AttendanceRecord.objects.filter(
            session__institution=institution,
            session__status__in=('finalized', 'closed'),
            course__department_id=dept.id,
        )
        cur = base.filter(session__start_time__date__gte=cur_start)
        prev = base.filter(session__start_time__date__gte=prev_start,
                           session__start_time__date__lt=cur_start)
        cur_agg = cur.aggregate(
            total=Count('id'),
            present=Count('id', filter=Q(status__in=('present', 'late'))))
        prev_agg = prev.aggregate(
            total=Count('id'),
            present=Count('id', filter=Q(status__in=('present', 'late'))))
        total = cur_agg['total'] or 0
        present = cur_agg['present'] or 0
        pct = round(present / total * 100, 1) if total else 0.0
        prev_total = prev_agg['total'] or 0
        prev_pct = (round((prev_agg['present'] or 0) / prev_total * 100, 1)
                  if prev_total else None)
        rows.append({
            'id': str(dept.id),
            'name': dept.name,
            'code': dept.code,
            'sessions': cur.values('session_id').distinct().count(),
            'present': present,
            'total': total,
            'attendance_pct': pct,
            'delta_pts': (round(pct - prev_pct, 1)
                          if prev_pct is not None else None),
            'qualified': False,  # set below
            'rank': None,        # set below
            'trend': weekly_attendance_trend(
                institution, weeks=weeks, department_id=dept.id),
        })

    for row in rows:
        row['qualified'] = row['sessions'] >= min_sessions
    ranked = sorted((r for r in rows if r['qualified']),
                    key=lambda r: (-r['attendance_pct'], r['name']))
    for pos, row in enumerate(ranked, 1):
        row['rank'] = pos
    unranked = sorted((r for r in rows if not r['qualified']),
                      key=lambda r: r['name'])
    return {
        'window_weeks': window,
        'min_sessions': min_sessions,
        'departments': ranked + unranked,
    }


def compliance_eligibility_overview(institution, user):
    """
    Aggregated Recharts + drill-down dataset for /compliance/reports.
    Strictly institution- and department-scoped; portable across SQLite & PostgreSQL.
    """
    from collections import defaultdict
    from datetime import timedelta
    from django.utils import timezone
    from apps.attendance.models import AttendancePolicy, AttendanceRecord
    from apps.courses.models import Course
    from apps.embeddings.models import DataDeletionReceipt
    from apps.institutions.models import Department
    from apps.sessions.models import AttendanceSession
    from apps.students.models import Student
    from facetrack.tenancy import lecturer_course_ids, scope_to_department

    courses_qs = scope_to_department(
        Course.objects.filter(institution=institution, is_active=True).select_related('department'),
        user,
    )
    if user.role == 'lecturer':
        cids = lecturer_course_ids(user)
        courses_qs = courses_qs.filter(id__in=cids)
    courses = list(courses_qs)

    students_qs = scope_to_department(
        Student.objects.filter(institution=institution, is_active=True).select_related('department'),
        user,
    )
    students = list(students_qs)

    depts_qs = Department.objects.filter(institution=institution)
    if user.role == 'department_admin':
        dept_ids_from_courses = {c.department_id for c in courses if c.department_id}
        depts_qs = depts_qs.filter(id__in=dept_ids_from_courses)
    elif user.role == 'lecturer':
        dept_ids_from_courses = {c.department_id for c in courses if c.department_id}
        depts_qs = depts_qs.filter(id__in=dept_ids_from_courses)
    departments = list(depts_qs)

    courses_payload = []
    dept_buckets = {
        str(d.id): {
            'id': str(d.id),
            'name': d.name,
            'course_count': 0,
            'student_ids': set(),
            'total_records': 0,
            'present_records': 0,
            'anonymized_records': 0,
            'pct_sum': 0.0,
            'pct_count': 0,
            'eligible_count': 0,
            'ineligible_count': 0,
        }
        for d in departments
    }

    total_eligible = 0
    total_ineligible = 0

    for course in courses:
        rows = course_attendance_summary(course, institution)
        c_recs = AttendanceRecord.objects.filter(
            course=course, session__institution=institution, session__status='finalized'
        )
        c_total = c_recs.count()
        c_present = c_recs.filter(status__in=('present', 'late')).count()
        c_anon = c_recs.filter(is_anonymized=True).count()
        c_elig = sum(1 for r in rows if r['is_exam_eligible'])
        c_inelig = len(rows) - c_elig
        c_avg = (
            round(sum(r['average_percentage'] for r in rows) / len(rows), 1)
            if rows else (
                round(c_present / c_total * 100, 1) if c_total else 0.0
            )
        )
        c_sessions = AttendanceSession.objects.filter(
            course=course, institution=institution, status='finalized'
        ).count()
        elig_rate = round((c_elig / len(rows) * 100), 1) if rows else 0.0

        total_eligible += c_elig
        total_ineligible += c_inelig
        dept_id_str = str(course.department_id) if course.department_id else ''
        dept_name = course.department.name if course.department_id else 'Unassigned'

        courses_payload.append({
            'id': str(course.id),
            'course_code': course.course_code,
            'course_title': course.course_title,
            'department_id': dept_id_str or None,
            'department_name': dept_name,
            'total_students': len(rows),
            'eligible_count': c_elig,
            'ineligible_count': c_inelig,
            'eligibility_rate_pct': elig_rate,
            'total_sessions': c_sessions,
            'total_records': c_total,
            'present_records': c_present,
            'anonymized_records': c_anon,
            'average_percentage': c_avg,
        })

        if dept_id_str and dept_id_str in dept_buckets:
            b = dept_buckets[dept_id_str]
            b['course_count'] += 1
            b['total_records'] += c_total
            b['present_records'] += c_present
            b['anonymized_records'] += c_anon
            b['eligible_count'] += c_elig
            b['ineligible_count'] += c_inelig
            for r in rows:
                b['student_ids'].add(r['student_id'])
                b['pct_sum'] += r['average_percentage']
                b['pct_count'] += 1

    departments_payload = []
    for b in dept_buckets.values():
        departments_payload.append({
            'id': b['id'],
            'name': b['name'],
            'course_count': b['course_count'],
            'student_count': len(b['student_ids']),
            'total_records': b['total_records'],
            'present_records': b['present_records'],
            'anonymized_records': b['anonymized_records'],
            'average_percentage': round(b['pct_sum'] / b['pct_count'], 1) if b['pct_count'] else 0.0,
            'eligible_count': b['eligible_count'],
            'ineligible_count': b['ineligible_count'],
        })
    departments_payload.sort(key=lambda x: (-x['average_percentage'], x['name']))
    courses_payload.sort(key=lambda x: x['course_code'])

    # Daily attendance trend across last 14 days (portable Python grouping)
    since = timezone.now().date() - timedelta(days=13)
    trend_qs = AttendanceRecord.objects.filter(
        session__institution=institution,
        session__status='finalized',
        session__session_date__gte=since,
    )
    if user.role == 'department_admin':
        dept_courses = [c.id for c in courses]
        trend_qs = trend_qs.filter(course_id__in=dept_courses)
    elif user.role == 'lecturer':
        trend_qs = trend_qs.filter(course_id__in=[c.id for c in courses])

    by_day = defaultdict(lambda: {'total': 0, 'present': 0})
    for rec in trend_qs.values('session__session_date', 'status'):
        day_key = str(rec['session__session_date'])
        bucket = by_day[day_key]
        bucket['total'] += 1
        if rec['status'] in ('present', 'late'):
            bucket['present'] += 1

    trend_payload = [
        {
            'date': day,
            'total_records': v['total'],
            'present_records': v['present'],
            'average_percentage': round(v['present'] / v['total'] * 100, 1) if v['total'] else 0.0,
        }
        for day, v in sorted(by_day.items())
    ]

    all_inst_recs = AttendanceRecord.objects.filter(session__institution=institution)
    total_records = all_inst_recs.count()
    present_records = all_inst_recs.filter(status__in=('present', 'late')).count()
    anonymized_historical = all_inst_recs.filter(is_anonymized=True).count()
    avg_pct = (
        round(present_records / total_records * 100, 1)
        if total_records else 0.0
    )
    graded_students = total_eligible + total_ineligible
    elig_rate = round((total_eligible / graded_students * 100), 1) if graded_students else 0.0

    default_policy = AttendancePolicy.objects.filter(institution=institution, is_active=True).first()
    threshold = default_policy.min_eligibility_percent if default_policy else 75.0

    return {
        'eligibility_threshold_pct': threshold,
        'kpis': {
            'total_students': len(students),
            'total_courses': len(courses),
            'total_departments': len(departments),
            'total_records': total_records,
            'present_records': present_records,
            'anonymized_historical_records': anonymized_historical,
            'deletion_receipts_count': DataDeletionReceipt.objects.filter(institution=institution).count(),
            'average_attendance_pct': avg_pct,
            'total_eligible': total_eligible,
            'total_ineligible': total_ineligible,
            'eligibility_rate_pct': elig_rate,
        },
        'departments': departments_payload,
        'courses': courses_payload,
        'trend': trend_payload,
    }


def export_eligibility_summary_csv(institution, user):
    """Generate authenticated CSV bytes summarizing course & department eligibility."""
    import csv
    import io

    overview = compliance_eligibility_overview(institution, user)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        'course_code', 'course_title', 'department', 'total_students',
        'eligible_count', 'ineligible_count', 'eligibility_rate_pct',
        'average_percentage', 'total_sessions', 'total_records',
        'anonymized_historical_records',
    ])
    for c in overview['courses']:
        writer.writerow([
            c['course_code'],
            c['course_title'],
            c['department_name'],
            c['total_students'],
            c['eligible_count'],
            c['ineligible_count'],
            c['eligibility_rate_pct'],
            c['average_percentage'],
            c['total_sessions'],
            c['total_records'],
            c['anonymized_records'],
        ])
    return buf.getvalue().encode('utf-8')


def exam_eligibility_report(course, institution):
    """
    List of students with their eligibility status for exam entry.
    """
    return course_attendance_summary(course, institution)


def export_attendance_csv(course, institution):
    """
    Generate CSV bytes for a course's attendance records.
    """
    import io
    import csv

    rows = course_attendance_summary(course, institution)
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=['student_id', 'student_number', 'student_name', 'total_sessions',
                    'attended', 'absent', 'average_percentage', 'is_exam_eligible'],
        extrasaction='ignore',
    )
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode('utf-8')
