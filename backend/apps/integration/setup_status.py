"""
5 DB-Verified Setup Wizard status builder for the Academic & Canonical Sync Hub.

Every step is verified directly against live institution-scoped database
records — never a client-toggled "Mark as done" flag.
"""
from __future__ import annotations

from typing import Any, Dict, Optional


def build_db_verified_setup_status(institution) -> Dict[str, Any]:
    """
    Query the database for real institution-scoped counts across the 5
    canonical setup steps and return structured verification state.
    """
    from apps.attendance.models import AttendancePolicy
    from apps.courses.models import Course, CourseRegistration
    from apps.embeddings.models import BulkEnrollmentJob, FaceEmbedding
    from apps.institutions.models import AcademicLevel, Department, Faculty
    from apps.integration.models import SMSConnection, SyncRun
    from apps.sessions.models import Classroom
    from apps.students.models import Student
    from apps.timetables.models import SectionSlot, Timetable

    faculties_count = Faculty.objects.filter(institution=institution).count()
    depts_count = Department.objects.filter(institution=institution).count()
    levels_count = AcademicLevel.objects.filter(institution=institution).count()

    active_connections = SMSConnection.objects.filter(institution=institution, is_active=True).count()
    successful_syncs = SyncRun.objects.filter(
        connection__institution=institution, status__in=['success', 'partial']
    ).count()

    active_students = Student.objects.filter(institution=institution, is_active=True).count()
    active_courses = Course.objects.filter(institution=institution, is_active=True).count()
    active_enrollments = CourseRegistration.objects.filter(
        institution=institution, status='enrolled'
    ).count()

    classrooms_count = Classroom.objects.filter(institution=institution).count()
    active_timetables = Timetable.objects.filter(institution=institution, is_active=True).count()
    active_section_slots = SectionSlot.objects.filter(institution=institution, is_active=True).count()

    trained_students = Student.objects.filter(
        institution=institution, is_active=True, embedding_trained=True
    ).count()
    # Also count distinct students with stored FaceEmbedding rows (in case flag wasn't synced)
    if trained_students == 0 and active_students > 0:
        trained_students = FaceEmbedding.objects.filter(
            student__institution=institution, student__is_active=True
        ).values('student_id').distinct().count()
    bulk_jobs_count = BulkEnrollmentJob.objects.filter(institution=institution).count()

    active_policies = AttendancePolicy.objects.filter(institution=institution, is_active=True).count()

    step1_ok = (active_connections > 0) or (depts_count > 0 and faculties_count > 0)
    step2_ok = (active_students > 0) and (active_courses > 0) and (active_enrollments > 0)
    step3_ok = (classrooms_count > 0) and ((active_timetables > 0) or (active_section_slots > 0))
    step4_ok = (trained_students > 0) and (trained_students >= active_students if active_students > 0 else False)
    step5_ok = active_policies > 0

    verified_steps = [
        {
            'key': 'sms_connection',
            'step_id': 'connection',
            'order': 1,
            'title': 'Connect SMS / Org Structure',
            'description': 'Configure an active SMS connector or define faculties & departments.',
            'verified': step1_ok,
            'db_metric': (
                f'{active_connections} active SMS connector(s), '
                f'{faculties_count} faculty/faculties, {depts_count} department(s), {levels_count} level(s)'
            ),
            'counts': {
                'active_connections': active_connections,
                'faculties': faculties_count,
                'departments': depts_count,
                'levels': levels_count,
            },
            'action_tab': 'connectors',
        },
        {
            'key': 'roster_courses',
            'step_id': 'sync',
            'order': 2,
            'title': 'Import Roster, Courses & Enrollments',
            'description': 'Sync or create active students, courses, and course enrollments.',
            'verified': step2_ok,
            'db_metric': (
                f'{active_students} student(s), {active_courses} course(s), '
                f'{active_enrollments} enrollment(s), {successful_syncs} sync run(s)'
            ),
            'counts': {
                'students': active_students,
                'courses': active_courses,
                'enrollments': active_enrollments,
                'sync_runs': successful_syncs,
            },
            'action_tab': 'roster',
        },
        {
            'key': 'timetables_rooms',
            'step_id': 'enrollment',
            'order': 3,
            'title': 'Schedule Timetables, Sections & Rooms',
            'description': 'Add at least one classroom and a timetable slot or flat section slot.',
            'verified': step3_ok,
            'db_metric': (
                f'{classrooms_count} classroom(s), {active_timetables} timetable slot(s), '
                f'{active_section_slots} flat section slot(s)'
            ),
            'counts': {
                'classrooms': classrooms_count,
                'timetables': active_timetables,
                'section_slots': active_section_slots,
            },
            'action_tab': 'timetables',
        },
        {
            'key': 'biometrics_enrollment',
            'step_id': 'enrollment',
            'order': 4,
            'title': 'Enroll Biometric Templates (Roster / Bulk ZIP)',
            'description': 'Train face embeddings for active students via Bulk ZIP or individual enrollment.',
            'verified': step4_ok,
            'db_metric': f'{trained_students} / {active_students} active students trained ({bulk_jobs_count} bulk ZIP job(s))',
            'counts': {
                'trained_students': trained_students,
                'total_students': active_students,
                'bulk_jobs': bulk_jobs_count,
            },
            'action_tab': 'roster',
        },
        {
            'key': 'attendance_policy',
            'step_id': 'policy',
            'order': 5,
            'title': 'Configure Attendance Policy',
            'description': 'Save an active attendance policy and verify rules with the live sample-session preview.',
            'verified': step5_ok,
            'db_metric': f'{active_policies} active attendance policy configured',
            'counts': {
                'active_policies': active_policies,
            },
            'action_tab': 'policies',
        },
    ]

    verified_count = sum(1 for s in verified_steps if s['verified'])
    first_unverified: Optional[Dict[str, Any]] = next((s for s in verified_steps if not s['verified']), None)

    return {
        'db_verified': True,
        'total_steps': len(verified_steps),
        'verified_count': verified_count,
        'verified_complete': verified_count == len(verified_steps),
        'next_unverified_step': first_unverified['key'] if first_unverified else None,
        'verified_steps': verified_steps,
        'canonical_counts': {
            'org_nodes': faculties_count + depts_count + levels_count,
            'persons': active_students,
            'courses': active_courses,
            'section_slots': active_section_slots,
            'timetables': active_timetables,
            'classrooms': classrooms_count,
            'enrollments': active_enrollments,
            'active_connections': active_connections,
            'active_policies': active_policies,
        },
    }
