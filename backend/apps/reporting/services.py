"""
Reporting services — institution-scoped aggregation over finalized attendance.
All queries are read-only; no data is mutated here.
"""
from django.db.models import Avg, Count, Sum, Q, FloatField
from django.db.models.functions import Coalesce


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
        avg_pct = sum(r.attendance_percentage for r in records) / total_sessions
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
        avg_pct = (records.aggregate(a=Avg('attendance_percentage'))['a'] or 0.0)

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
            avg_pct=Avg('attendance_percentage'),
            total=Count('id'),
            present=Count('id', filter=Q(status__in=('present', 'late'))),
        )
        rows.append({
            'course_code': course.course_code,
            'course_title': course.course_title,
            'total_records': agg['total'] or 0,
            'present_records': agg['present'] or 0,
            'average_percentage': round(agg['avg_pct'] or 0.0, 1),
        })
    return rows


def institution_analytics(institution):
    """
    Platform-level aggregate stats for an institution.
    """
    from apps.attendance.models import AttendanceRecord
    from apps.students.models import Student
    from apps.courses.models import Course
    from apps.sessions.models import AttendanceSession

    total_students = Student.objects.filter(
        institution=institution, is_active=True).count()
    total_courses = Course.objects.filter(
        institution=institution, is_active=True).count()
    total_sessions = AttendanceSession.objects.filter(
        institution=institution).count()
    finalized_sessions = AttendanceSession.objects.filter(
        institution=institution, status='finalized').count()

    agg = AttendanceRecord.objects.filter(
        session__institution=institution
    ).aggregate(
        avg_pct=Avg('attendance_percentage'),
        total_records=Count('id'),
        present=Count('id', filter=Q(status__in=('present', 'late'))),
    )

    return {
        'total_students': total_students,
        'total_courses': total_courses,
        'total_sessions': total_sessions,
        'finalized_sessions': finalized_sessions,
        'total_attendance_records': agg['total_records'] or 0,
        'present_records': agg['present'] or 0,
        'platform_avg_attendance_pct': round(agg['avg_pct'] or 0.0, 1),
    }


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
