"""
Celery tasks for academic data synchronization and attendance push (spec §7, §15).

All sync operations are institution-scoped and work against a SMSConnection.
Idempotency key for attendance push: {institution_id}:{student_external_id}:{session_id}
"""
import logging
from celery import shared_task
from django.utils import timezone
from apps.integration.adapter import get_adapter_for_connection

logger = logging.getLogger('facetrack')


@shared_task(bind=True, queue='sync', max_retries=5, default_retry_delay=60)
def sync_attendance_record(self, record_id: str):
    """
    Push a single finalized attendance record to the external SMS.
    Uses an idempotency key to prevent duplicate records.
    """
    from apps.attendance.models import AttendanceRecord
    from apps.integration.models import SynchronizationLog, SMSConnection

    try:
        record = AttendanceRecord.objects.select_related(
            'student', 'course', 'session', 'session__institution').get(id=record_id)
    except AttendanceRecord.DoesNotExist:
        logger.error(f'AttendanceRecord {record_id} not found for sync')
        return

    # Find the active SMS connection for this institution
    connection = SMSConnection.objects.filter(
        institution=record.session.institution,
        is_active=True,
    ).first()
    if not connection:
        logger.warning(f'No active SMS connection for institution '
                       f'{record.session.institution_id}; skipping sync')
        return

    # Idempotency key (spec §15 — idempotent push)
    idempotency_key = (
        f'{record.session.institution_id}:'
        f'{record.student.external_id or record.student.student_id}:'
        f'{record.session_id}')

    sync_log, _ = SynchronizationLog.objects.get_or_create(
        attendance_record=record,
        defaults={
            'sync_status': 'pending',
            'idempotency_key': idempotency_key,
        },
    )
    sync_log.attempt_count += 1
    sync_log.last_attempt_at = timezone.now()
    sync_log.sync_status = 'retrying'
    sync_log.save()

    adapter = get_adapter_for_connection(connection)

    # Payload (spec §15)
    payload = {
        'institution_id': str(record.session.institution_id),
        'external_student_id': record.student.external_id or record.student.student_id,
        'external_course_id': record.course.external_id or record.course.course_code,
        'session_id': str(record.session_id),
        'session_date': str(record.session.session_date),
        'attendance_status': record.status,
        'attendance_percentage': record.attendance_percentage,
        'attended_seconds': record.attended_seconds,
        'eligible_seconds': record.eligible_seconds,
        'is_overridden': record.is_overridden,
        'facetrack_record_id': str(record.id),
        'idempotency_key': idempotency_key,
    }

    result = adapter.push_attendance(payload)

    if result.get('status') in ('success', 'skipped'):
        sync_log.sync_status = 'success'
        sync_log.response_code = result.get('code', 200)
        sync_log.response_body = result.get('response', result)
        sync_log.error_message = ''
        sync_log.save()

        record.sync_status = AttendanceRecord.SyncStatus.SYNCHRONIZED
        record.synchronized_at = timezone.now()
        record.sync_reference_id = (result.get('response', {}).get('reference_id', '')
                                     if isinstance(result.get('response'), dict) else '')
        record.save(update_fields=['sync_status', 'synchronized_at', 'sync_reference_id'])
        logger.info(f'Record {record_id} synchronized successfully')

    else:
        error_msg = result.get('error', 'Unknown error')
        sync_log.sync_status = 'failed'
        sync_log.error_message = error_msg
        sync_log.save()

        # Surface the failure on the connection so diagnostics show why the
        # last push failed, and the record stays retryable.
        SMSConnection.objects.filter(pk=connection.pk).update(
            connection_status='error', last_checked_at=timezone.now())
        if record.sync_status != AttendanceRecord.SyncStatus.SYNCHRONIZED:
            record.sync_status = AttendanceRecord.SyncStatus.SYNC_FAILED
            record.save(update_fields=['sync_status'])

        if sync_log.attempt_count >= 3:
            _notify_sync_failure(record, error_msg)

        raise self.retry(
            exc=Exception(error_msg),
            countdown=min(60 * (2 ** self.request.retries), 3600),
        )


@shared_task(bind=True, queue='sync')
def run_full_sync(self, connection_id: str):
    """
    Pull all academic data for one institution from its SMS.
    Syncs: students → courses → registrations → classrooms
    """
    from apps.integration.models import SMSConnection, SyncRun

    connection = SMSConnection.objects.select_related('institution').get(id=connection_id)
    run = SyncRun.objects.create(connection=connection, run_type='full')

    try:
        adapter = get_adapter_for_connection(connection)
        institution = connection.institution
        mapping = connection.field_mapping or {}

        c, u = _sync_students(adapter, institution, mapping)
        run.records_fetched += c + u
        run.records_created += c
        run.records_updated += u

        c, u = _sync_courses(adapter, institution, mapping)
        run.records_fetched += c + u
        run.records_created += c
        run.records_updated += u

        c, u = _sync_registrations(adapter, institution, mapping)
        run.records_fetched += c + u
        run.records_created += c
        run.records_updated += u

        c, u = _sync_classrooms(adapter, institution, mapping)
        run.records_fetched += c + u
        run.records_created += c
        run.records_updated += u

        if getattr(adapter, 'last_error', None):
            run.status = 'partial'
            run.error_detail = adapter.last_error
            connection.connection_status = 'error'
        else:
            run.status = 'success'
            connection.connection_status = 'active'

    except Exception as e:
        run.status = 'failed'
        run.error_detail = str(e)
        connection.connection_status = 'error'
        logger.error(f'Full sync failed for connection {connection_id}: {e}')

    finally:
        run.completed_at = timezone.now()
        run.save()
        connection.last_checked_at = timezone.now()
        connection.save(update_fields=['connection_status', 'last_checked_at'])

    return {
        'status': run.status,
        'connection_id': connection_id,
        'created': run.records_created,
        'updated': run.records_updated,
    }


def _sync_students(adapter, institution, mapping=None):
    from apps.students.models import Student
    from apps.institutions.models import Department
    from apps.integration.adapter import apply_field_mapping

    items = adapter.fetch_students()
    created, updated = 0, 0
    for raw in items:
        s = apply_field_mapping(raw, mapping)
        dept = None
        if s.get('department_name'):
            dept = Department.objects.filter(
                institution=institution, name=s['department_name']).first()

        obj, was_created = Student.objects.update_or_create(
            institution=institution,
            external_id=str(s.get('id', '')),
            defaults={
                'student_id': s.get('student_id', s.get('id', '')),
                'first_name': s.get('first_name', ''),
                'last_name': s.get('last_name', ''),
                'email': s.get('email', ''),
                'department': dept,
            },
        )
        if was_created:
            created += 1
        else:
            updated += 1
    return created, updated


def _sync_courses(adapter, institution, mapping=None):
    from apps.courses.models import Course
    from apps.institutions.models import Department
    from apps.integration.adapter import apply_field_mapping

    items = adapter.fetch_courses()
    created, updated = 0, 0
    for raw in items:
        c = apply_field_mapping(raw, mapping)
        dept = None
        if c.get('department_name'):
            dept = Department.objects.filter(
                institution=institution, name=c['department_name']).first()

        obj, was_created = Course.objects.update_or_create(
            institution=institution,
            external_id=str(c.get('id', '')),
            defaults={
                'course_code': c.get('course_code', ''),
                'course_title': c.get('title', c.get('course_title', '')),
                'department': dept,
                'credits': c.get('credits', 3),
            },
        )
        if was_created:
            created += 1
        else:
            updated += 1
    return created, updated


def _sync_registrations(adapter, institution, mapping=None):
    from apps.courses.models import CourseRegistration, Course
    from apps.students.models import Student
    from apps.integration.adapter import apply_field_mapping

    items = adapter.fetch_course_registrations()
    created, updated = 0, 0
    for raw in items:
        r = apply_field_mapping(raw, mapping)
        student = Student.objects.filter(
            institution=institution, external_id=str(r.get('student_id', ''))).first()
        course = Course.objects.filter(
            institution=institution, external_id=str(r.get('course_id', ''))).first()
        if not student or not course:
            continue
        obj, was_created = CourseRegistration.objects.get_or_create(
            institution=institution,
            student=student,
            course=course,
            semester=r.get('semester', ''),
            academic_year=r.get('academic_year', ''),
            defaults={'external_id': str(r.get('id', ''))},
        )
        if was_created:
            created += 1
        else:
            updated += 1
    return created, updated


def _sync_classrooms(adapter, institution, mapping=None):
    from apps.sessions.models import Classroom
    from apps.integration.adapter import apply_field_mapping

    items = adapter.fetch_classrooms()
    created, updated = 0, 0
    for raw in items:
        c = apply_field_mapping(raw, mapping)
        obj, was_created = Classroom.objects.update_or_create(
            institution=institution,
            external_id=str(c.get('id', '')),
            defaults={
                'code': c.get('code', ''),
                'name': c.get('name', ''),
                'capacity': c.get('capacity', 0),
            },
        )
        if was_created:
            created += 1
        else:
            updated += 1
    return created, updated


def _notify_sync_failure(record, error_msg: str):
    from apps.users.models import User
    from apps.notifications.services import NotificationService
    from apps.notifications.tasks import send_sync_failure_email

    institution = record.session.institution
    sync_log = record.sync_logs.order_by('-last_attempt_at').first()
    attempt_count = sync_log.attempt_count if sync_log else 3

    admins = User.objects.filter(
        institution=institution,
        role__in=['super_admin', 'school_admin'],
        is_active=True,
    )
    for admin in admins:
        NotificationService.create(
            recipient=admin,
            notification_type='sync_failure',
            title='Attendance Sync Failed',
            message=(f'Failed to sync attendance for '
                     f'{record.student.student_id} '
                     f'({record.course.course_code}): {error_msg}'),
            data={'record_id': str(record.id)},
        )

    # Email all school admins
    try:
        send_sync_failure_email.delay(
            str(institution.id), str(record.id), error_msg, attempt_count)
    except Exception as e:
        logger.error(f'sync failure email task dispatch failed: {e}')


# ── Legacy tasks (retained for backward compatibility) ──────────────────────

@shared_task(queue='sync')
def sync_students_from_school():
    """Legacy: sync students using global adapter config."""
    from apps.integration.adapter import get_school_adapter
    from apps.students.models import Student
    adapter = get_school_adapter()
    students = adapter.fetch_students()
    created, updated = 0, 0
    for s in students:
        obj, was_created = Student.objects.update_or_create(
            external_id=str(s.get('id', '')),
            defaults={
                'student_id': s.get('student_id', ''),
                'first_name': s.get('first_name', ''),
                'last_name': s.get('last_name', ''),
                'email': s.get('email', ''),
            },
        )
        if was_created:
            created += 1
        else:
            updated += 1
    return {'created': created, 'updated': updated}


@shared_task(queue='sync')
def sync_courses_from_school():
    """Legacy: sync courses using global adapter config."""
    from apps.integration.adapter import get_school_adapter
    from apps.courses.models import Course
    adapter = get_school_adapter()
    courses = adapter.fetch_courses()
    created, updated = 0, 0
    for c in courses:
        obj, was_created = Course.objects.update_or_create(
            external_id=str(c.get('id', '')),
            defaults={
                'course_code': c.get('course_code', ''),
                'course_title': c.get('title', ''),
                'credits': c.get('credits', 3),
            },
        )
        if was_created:
            created += 1
        else:
            updated += 1
    return {'created': created, 'updated': updated}
