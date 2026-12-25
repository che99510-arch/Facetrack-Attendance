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

        from apps.integration.dead_letter import record_dead_letter_webhook
        record_dead_letter_webhook(
            institution=record.session.institution,
            source_type='attendance_push',
            endpoint=getattr(connection, 'base_url', ''),
            event_type='attendance.record.push',
            payload={
                'attendance_record_id': str(record.id),
                'student_code': record.student.student_id if record.student_id else (record.anonymized_label or ''),
                'course_code': record.course.course_code if record.course_id else '',
                'session_id': str(record.session_id),
                'idempotency_key': idempotency_key,
            },
            error_message=error_msg,
            response_code=result.get('code'),
            connection=connection,
            sync_log=sync_log,
        )

        if sync_log.attempt_count >= 3:
            _notify_sync_failure(record, error_msg)

        raise self.retry(
            exc=Exception(error_msg),
            countdown=min(60 * (2 ** self.request.retries), 3600),
        )


@shared_task(bind=True, queue='sync')
def run_full_sync(
    self,
    connection_id: str,
    dry_run: bool = False,
    force_override_hold: bool = False,
    mapping_override=None,
    max_enrollment_drop_pct=None,
):
    """
    Pull all academic data for one institution from its SMS using the canonical
    sync engine (dry-run diff, max_enrollment_drop_pct hold guard, SQLite-safe
    batched upserts).
    """
    from apps.integration.models import SMSConnection, SyncRun
    from apps.integration.sync_engine import execute_canonical_sync

    connection = SMSConnection.objects.select_related('institution').get(id=connection_id)

    try:
        adapter = get_adapter_for_connection(connection)
        institution = connection.institution
        res = execute_canonical_sync(
            institution=institution,
            adapter=adapter,
            connection=connection,
            dry_run=bool(dry_run),
            force_override_hold=bool(force_override_hold),
            mapping_override=mapping_override,
            max_enrollment_drop_pct=max_enrollment_drop_pct,
        )
        if getattr(adapter, 'last_error', None) and not dry_run and res['status'] != 'held':
            if res.get('sync_run_id'):
                SyncRun.objects.filter(pk=res['sync_run_id']).update(
                    status='partial', error_detail=adapter.last_error,
                )
            res['status'] = 'partial'
            connection.connection_status = 'error'
        elif not dry_run and res['status'] != 'held':
            connection.connection_status = 'active'
        connection.last_checked_at = timezone.now()
        connection.save(update_fields=['connection_status', 'last_checked_at'])
        return {
            'status': res['status'],
            'connection_id': connection_id,
            'dry_run': res.get('dry_run', False),
            'hold_triggered': res.get('hold_triggered', False),
            'hold_reason': res.get('hold_reason', ''),
            'created': res.get('records_created', 0),
            'updated': res.get('records_updated', 0),
            'sync_run_id': res.get('sync_run_id'),
            'enrollment_guard': res.get('enrollment_guard'),
        }
    except Exception as e:
        connection.connection_status = 'error'
        connection.last_checked_at = timezone.now()
        connection.save(update_fields=['connection_status', 'last_checked_at'])
        SyncRun.objects.create(
            connection=connection,
            run_type='full',
            status='failed',
            error_detail=str(e),
            completed_at=timezone.now(),
        )
        from apps.integration.dead_letter import record_dead_letter_webhook
        record_dead_letter_webhook(
            institution=connection.institution,
            source_type='sms_sync',
            endpoint=getattr(connection, 'base_url', ''),
            event_type='sms.full_sync',
            payload={'connection_id': str(connection.id)},
            error_message=str(e),
            connection=connection,
        )
        logger.error(f'Full sync failed for connection {connection_id}: {e}')
        return {'status': 'failed', 'connection_id': connection_id, 'error': str(e)}


def _sync_students(adapter, institution, mapping=None):
    from apps.students.models import Student
    from apps.institutions.models import Department
    from apps.integration.adapter import apply_field_mapping
    from apps.integration.batch_utils import batched_upsert

    items = adapter.fetch_students()
    dept_map = {
        (d.name or '').strip().lower(): d.id
        for d in Department.objects.filter(institution=institution)
    }
    rows = []
    for raw in items:
        s = apply_field_mapping(raw, mapping)
        ext = str(s.get('id', ''))
        if not ext:
            continue
        dept_id = dept_map.get((s.get('department_name') or '').strip().lower())
        rows.append({
            'institution_id': institution.id,
            'external_id': ext,
            'student_id': s.get('student_id', ext),
            'first_name': s.get('first_name', ''),
            'last_name': s.get('last_name', ''),
            'email': s.get('email', ''),
            'department_id': dept_id,
        })
    created, updated, _, _ = batched_upsert(
        Student,
        lookup_fields=('institution_id', 'external_id'),
        update_fields=('student_id', 'first_name', 'last_name', 'email', 'department_id'),
        rows=rows,
        count_unchanged_as_updated=True,
    )
    return created, updated


def _sync_courses(adapter, institution, mapping=None):
    from apps.courses.models import Course
    from apps.institutions.models import Department
    from apps.integration.adapter import apply_field_mapping
    from apps.integration.batch_utils import batched_upsert

    items = adapter.fetch_courses()
    dept_map = {
        (d.name or '').strip().lower(): d.id
        for d in Department.objects.filter(institution=institution)
    }
    rows = []
    for raw in items:
        c = apply_field_mapping(raw, mapping)
        ext = str(c.get('id', ''))
        code = c.get('course_code', '')
        if not ext and not code:
            continue
        dept_id = dept_map.get((c.get('department_name') or '').strip().lower())
        rows.append({
            'institution_id': institution.id,
            'external_id': ext or code,
            'course_code': code,
            'course_title': c.get('title', c.get('course_title', '')),
            'department_id': dept_id,
            'credits': int(c.get('credits', 3) or 3),
        })
    created, updated, _, _ = batched_upsert(
        Course,
        lookup_fields=('institution_id', 'external_id'),
        update_fields=('course_code', 'course_title', 'department_id', 'credits'),
        rows=rows,
        count_unchanged_as_updated=True,
    )
    return created, updated


def _sync_registrations(adapter, institution, mapping=None):
    from apps.courses.models import CourseRegistration, Course
    from apps.students.models import Student
    from apps.integration.adapter import apply_field_mapping
    from apps.integration.batch_utils import batched_upsert

    items = adapter.fetch_course_registrations()
    stu_map = {
        s.external_id: s.id
        for s in Student.objects.filter(institution=institution) if s.external_id
    }
    crs_map = {
        c.external_id: c.id
        for c in Course.objects.filter(institution=institution) if c.external_id
    }
    rows = []
    seen = set()
    for raw in items:
        r = apply_field_mapping(raw, mapping)
        sid = stu_map.get(str(r.get('student_id', '')))
        cid = crs_map.get(str(r.get('course_id', '')))
        sem = r.get('semester', '')
        yr = r.get('academic_year', '')
        if not sid or not cid:
            continue
        key = (sid, cid, sem, yr)
        if key in seen:
            continue
        seen.add(key)
        rows.append({
            'institution_id': institution.id,
            'student_id': sid,
            'course_id': cid,
            'semester': sem,
            'academic_year': yr,
            'external_id': str(r.get('id', '')),
        })
    # Pre-count existing so idempotent re-runs report updated instead of 0 (keeps test_integration contract exact).
    if not rows:
        return 0, 0
    existing_count = CourseRegistration.objects.filter(institution=institution).count()
    before_ids = set(
        CourseRegistration.objects.filter(institution=institution).values_list('id', flat=True)
    )
    created, updated, created_pks, updated_pks = batched_upsert(
        CourseRegistration,
        lookup_fields=('student_id', 'course_id', 'semester', 'academic_year'),
        update_fields=('external_id',),
        rows=rows,
        count_unchanged_as_updated=True,
    )
    return created, updated


def _sync_classrooms(adapter, institution, mapping=None):
    from apps.sessions.models import Classroom
    from apps.integration.adapter import apply_field_mapping
    from apps.integration.batch_utils import batched_upsert

    items = adapter.fetch_classrooms()
    rows = []
    for raw in items:
        c = apply_field_mapping(raw, mapping)
        ext = str(c.get('id', ''))
        code = c.get('code', '')
        if not ext and not code:
            continue
        rows.append({
            'institution_id': institution.id,
            'external_id': ext or code,
            'code': code,
            'name': c.get('name', ''),
            'capacity': int(c.get('capacity', 0) or 0),
        })
    created, updated, _, _ = batched_upsert(
        Classroom,
        lookup_fields=('institution_id', 'external_id'),
        update_fields=('code', 'name', 'capacity'),
        rows=rows,
        count_unchanged_as_updated=True,
    )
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
def sync_timetables_from_school():
    """
    Legacy: sync timetables using global adapter config.

    Rows whose course/lecturer cannot be resolved are skipped (counted),
    never created as garbage: run student/course sync first.
    """
    from datetime import time as dtime
    from apps.courses.models import Course
    from apps.integration.adapter import get_school_adapter
    from apps.sessions.models import Classroom
    from apps.timetables.models import Timetable
    from apps.users.models import User

    adapter = get_school_adapter()
    rows = adapter.fetch_timetables()
    created, updated, skipped = 0, 0, 0

    def _parse_time(value):
        if isinstance(value, dtime):
            return value
        try:
            parts = str(value or '').strip().split(':')
            return dtime(int(parts[0]), int(parts[1]),
                         int(parts[2]) if len(parts) > 2 else 0)
        except (ValueError, IndexError):
            return None

    for row in rows:
        course = Course.objects.filter(
            external_id=str(row.get('course_id') or row.get('course_external_id') or '')
        ).first() or Course.objects.filter(
            course_code=str(row.get('course_code') or '')
        ).first()
        lecturer = User.objects.filter(
            email__iexact=str(row.get('lecturer_email') or ''),
            role='lecturer',
        ).first()
        day = str(row.get('day_of_week') or '').strip().lower()
        start = _parse_time(row.get('start_time'))
        end = _parse_time(row.get('end_time'))
        if (course is None or lecturer is None
                or day not in dict(Timetable.DayOfWeek.choices)
                or start is None or end is None or start >= end):
            skipped += 1
            continue
        classroom = None
        classroom_code = str(row.get('classroom_code') or '').strip()
        if classroom_code:
            classroom = Classroom.objects.filter(
                institution=course.institution,
                code=classroom_code).first()
        external_id = str(row.get('id') or row.get('external_id') or '')
        lookup = {'institution': course.institution}
        if external_id:
            lookup['external_id'] = external_id
        else:
            # No school-system id: match on the natural key instead of
            # collapsing every row into external_id=''.
            lookup.update({
                'course': course, 'lecturer': lecturer,
                'day_of_week': day, 'start_time': start,
                'semester': str(row.get('semester') or ''),
                'academic_year': str(row.get('academic_year') or ''),
            })
        obj, was_created = Timetable.objects.update_or_create(
            defaults={
                'course': course,
                'lecturer': lecturer,
                'classroom': classroom,
                'day_of_week': day,
                'start_time': start,
                'end_time': end,
                'semester': str(row.get('semester') or ''),
                'academic_year': str(row.get('academic_year') or ''),
                'external_id': external_id,
                'is_active': bool(row.get('is_active', True)),
            },
            **lookup,
        )
        if was_created:
            created += 1
        else:
            updated += 1
    logger.info('Legacy timetable sync: %d created, %d updated, %d skipped',
                created, updated, skipped)
    return {'created': created, 'updated': updated, 'skipped': skipped}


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
