"""
Canonical Sync Engine — Dry-Run Diff Previews, max_enrollment_drop_pct Hold Guards,
and SQLite-Safe Batched Upserts across the 5 Canonical DTOs:
  OrgNode (read-only), Person, Course, SectionSlot (flat), Enrollment.
"""
from __future__ import annotations

from datetime import time as dt_time
from typing import Any, Dict, List, Optional, Tuple

from django.db import transaction
from django.utils import timezone

from apps.audit.services import AuditService
from apps.courses.models import Course, CourseRegistration
from apps.institutions.models import AcademicLevel, Department
from apps.students.models import Student
from apps.timetables.models import SectionSlot
from .batch_utils import batched_upsert
from .canonical import (
    CANONICAL_ENTITIES,
    CourseDTO,
    EnrollmentDTO,
    OrgNodeDTO,
    PersonDTO,
    SectionSlotDTO,
    map_raw_to_course,
    map_raw_to_enrollment,
    map_raw_to_org_node,
    map_raw_to_person,
    map_raw_to_section_slot,
)

DEFAULT_MAX_ENROLLMENT_DROP_PCT = 25.0


def _fetch_safe(adapter, method_name: str, default=None):
    fn = getattr(adapter, method_name, None)
    if callable(fn):
        try:
            res = fn()
            return res if res is not None else ([] if default is None else default)
        except TypeError:
            try:
                res = fn({})
                return res if res is not None else ([] if default is None else default)
            except Exception:
                return [] if default is None else default
        except Exception:
            return [] if default is None else default
    return [] if default is None else default


def _parse_time_str(val: str, fallback: dt_time) -> dt_time:
    try:
        parts = str(val or '').strip().split(':')
        return dt_time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)
    except (TypeError, ValueError, IndexError):
        return fallback


def resolve_drop_threshold(connection=None, mapping_config=None, override=None) -> float:
    """Resolve max_enrollment_drop_pct from explicit override, mapping JSON, or connector."""
    if override is not None:
        return max(0.0, min(100.0, float(override)))
    cfg = mapping_config if mapping_config is not None else (getattr(connection, 'field_mapping', None) or {})
    if isinstance(cfg, dict) and 'max_enrollment_drop_pct' in cfg and cfg['max_enrollment_drop_pct'] is not None:
        try:
            return max(0.0, min(100.0, float(cfg['max_enrollment_drop_pct'])))
        except (TypeError, ValueError):
            pass
    if connection is not None and getattr(connection, 'max_enrollment_drop_pct', None) is not None:
        return max(0.0, min(100.0, float(connection.max_enrollment_drop_pct)))
    return DEFAULT_MAX_ENROLLMENT_DROP_PCT


def _resolve_dept_map(institution) -> Dict[str, Department]:
    """Read-only lookup dict mapping uppercase dept name/code/id -> Department."""
    depts = Department.objects.filter(institution=institution).select_related('faculty')
    out: Dict[str, Department] = {}
    for d in depts:
        out[str(d.id).upper()] = d
        out[(d.name or '').strip().upper()] = d
        code = (getattr(d, 'code', '') or '').strip().upper()
        if code:
            out[code] = d
        initials = ''.join(w[0] for w in (d.name or '').split() if w).upper()
        if initials:
            out.setdefault(initials, d)
    return out


def _resolve_level_map(institution) -> Dict[str, AcademicLevel]:
    levels = AcademicLevel.objects.filter(institution=institution)
    out: Dict[str, AcademicLevel] = {}
    for lvl in levels:
        out[str(lvl.id).upper()] = lvl
        out[(lvl.name or '').strip().upper()] = lvl
    return out


def compute_sync_diff(
    institution,
    adapter,
    connection=None,
    mapping_override: Optional[Dict[str, Any]] = None,
    max_enrollment_drop_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Perform a ZERO-MUTATION dry-run diff preview across all 5 canonical DTOs
    and evaluate the ``max_enrollment_drop_pct`` hold guard.
    """
    mapping_config = (
        mapping_override
        if mapping_override is not None
        else (getattr(connection, 'field_mapping', None) or {})
    )
    drop_limit = resolve_drop_threshold(connection, mapping_config, max_enrollment_drop_pct)

    raw_org_nodes = _fetch_safe(adapter, 'fetch_org_nodes')
    raw_persons = _fetch_safe(adapter, 'fetch_students')
    raw_courses = _fetch_safe(adapter, 'fetch_courses')
    raw_sections = _fetch_safe(adapter, 'fetch_section_slots')
    raw_enrollments = _fetch_safe(adapter, 'fetch_course_registrations')

    org_dtos: List[OrgNodeDTO] = [map_raw_to_org_node(r, mapping_config) for r in raw_org_nodes if isinstance(r, dict)]
    person_dtos: List[PersonDTO] = [map_raw_to_person(r, mapping_config) for r in raw_persons if isinstance(r, dict)]
    course_dtos: List[CourseDTO] = [map_raw_to_course(r, mapping_config) for r in raw_courses if isinstance(r, dict)]
    section_dtos: List[SectionSlotDTO] = [map_raw_to_section_slot(r, mapping_config) for r in raw_sections if isinstance(r, dict)]
    enroll_dtos: List[EnrollmentDTO] = [map_raw_to_enrollment(r, mapping_config) for r in raw_enrollments if isinstance(r, dict)]

    # 1. OrgNode — strictly READ-ONLY hierarchy check against existing Faculty/Dept/Level
    dept_map = _resolve_dept_map(institution)
    level_map = _resolve_level_map(institution)
    existing_org_names = set(dept_map.keys()) | set(level_map.keys())
    org_matched = 0
    org_unmatched = 0
    for n in org_dtos:
        if (n.name or '').upper() in existing_org_names or (n.code or '').upper() in existing_org_names:
            org_matched += 1
        else:
            org_unmatched += 1

    # 2. Person diff against existing Student records
    existing_students = list(Student.objects.filter(institution=institution))
    stu_by_ext = {s.external_id: s for s in existing_students if s.external_id}
    stu_by_code = {s.student_id.upper(): s for s in existing_students if s.student_id}

    p_create, p_update, p_unchanged = [], [], 0
    for p in person_dtos:
        if not p.student_id and not p.external_id:
            continue
        existing = stu_by_ext.get(p.external_id) or stu_by_code.get((p.student_id or '').upper())
        if existing is None:
            p_create.append({
                'student_id': p.student_id, 'name': p.full_name, 'email': p.email,
                'department_code': p.department_code, 'level_name': p.level_name,
            })
        else:
            changed = (
                existing.first_name != p.first_name
                or existing.last_name != p.last_name
                or (p.email and existing.email != p.email)
                or (p.phone and existing.phone != p.phone)
            )
            if changed:
                p_update.append({
                    'student_id': existing.student_id, 'name': p.full_name,
                    'before': {'first_name': existing.first_name, 'last_name': existing.last_name, 'email': existing.email},
                    'after': {'first_name': p.first_name, 'last_name': p.last_name, 'email': p.email},
                })
            else:
                p_unchanged += 1

    # 3. Course diff against existing Course records
    existing_courses = list(Course.objects.filter(institution=institution))
    crs_by_ext = {c.external_id: c for c in existing_courses if c.external_id}
    crs_by_code = {c.course_code.upper(): c for c in existing_courses if c.course_code}

    c_create, c_update, c_unchanged = [], [], 0
    for c in course_dtos:
        if not c.course_code:
            continue
        existing = crs_by_ext.get(c.external_id) or crs_by_code.get(c.course_code.upper())
        if existing is None:
            c_create.append({
                'course_code': c.course_code, 'course_title': c.course_title,
                'credits': c.credits, 'department_code': c.department_code,
            })
        else:
            if existing.course_title != c.course_title or existing.credits != c.credits:
                c_update.append({
                    'course_code': existing.course_code,
                    'before': {'course_title': existing.course_title, 'credits': existing.credits},
                    'after': {'course_title': c.course_title, 'credits': c.credits},
                })
            else:
                c_unchanged += 1

    # 4. SectionSlot (flat!) diff against existing SectionSlot records
    existing_slots = list(SectionSlot.objects.filter(institution=institution))
    slot_by_ext = {s.external_id: s for s in existing_slots if s.external_id}
    slot_by_code = {s.slot_code.upper(): s for s in existing_slots if s.slot_code}

    s_create, s_update, s_unchanged = [], [], 0
    cross_listed_count = 0
    for s in section_dtos:
        if not s.slot_code:
            continue
        is_xl = len(s.course_codes) > 1 or s.is_cross_listed
        if is_xl:
            cross_listed_count += 1
        existing = slot_by_ext.get(s.external_id) or slot_by_code.get(s.slot_code.upper())
        if existing is None:
            s_create.append({
                'slot_code': s.slot_code, 'title': s.title,
                'course_codes': s.course_codes, 'is_cross_listed': is_xl,
                'day_of_week': s.day_of_week, 'start_time': s.start_time, 'end_time': s.end_time,
                'room_code': s.room_code, 'semester': s.semester, 'academic_year': s.academic_year,
            })
        else:
            if (existing.title != s.title
                    or list(existing.course_codes or []) != list(s.course_codes or [])
                    or existing.day_of_week != s.day_of_week
                    or existing.room_code != s.room_code):
                s_update.append({
                    'slot_code': existing.slot_code,
                    'before': {'course_codes': existing.course_codes, 'day_of_week': existing.day_of_week},
                    'after': {'course_codes': s.course_codes, 'day_of_week': s.day_of_week},
                })
            else:
                s_unchanged += 1

    # 5. Enrollment diff + max_enrollment_drop_pct HOLD GUARD
    existing_regs = list(
        CourseRegistration.objects.filter(institution=institution, status='enrolled')
        .select_related('student', 'course', 'section_slot')
    )
    current_enroll_keys = {
        (
            r.student.student_id.upper(),
            r.course.course_code.upper(),
            (r.semester or '').upper(),
            (r.academic_year or '').upper(),
        )
        for r in existing_regs
    }
    current_enroll_count = len(current_enroll_keys)

    # Build lookup of known incoming + existing students and courses so new ones count in diff
    incoming_stu_keys = set(stu_by_code.keys()) | {p.student_id.upper() for p in person_dtos if p.student_id}
    incoming_crs_keys = set(crs_by_code.keys()) | {c.course_code.upper() for c in course_dtos if c.course_code}

    incoming_enroll_keys = set()
    enroll_to_create = 0
    enroll_to_update = 0
    for e in enroll_dtos:
        if e.status == 'dropped':
            continue
        scode = (e.student_code or '').strip().upper()
        if not scode and e.student_external_id and e.student_external_id in stu_by_ext:
            scode = stu_by_ext[e.student_external_id].student_id.upper()
        ccode = (e.course_code or '').strip().upper()
        if not scode or not ccode:
            continue
        key = (scode, ccode, (e.semester or '').upper(), (e.academic_year or '').upper())
        incoming_enroll_keys.add(key)
        if key in current_enroll_keys:
            enroll_to_update += 1
        else:
            enroll_to_create += 1

    incoming_enroll_count = len(incoming_enroll_keys)
    enroll_to_drop = len(current_enroll_keys - incoming_enroll_keys) if current_enroll_count > 0 else 0
    delta_count = incoming_enroll_count - current_enroll_count

    if current_enroll_count > 0 and incoming_enroll_count < current_enroll_count:
        enrollment_drop_pct = round(
            ((current_enroll_count - incoming_enroll_count) / current_enroll_count) * 100.0,
            2,
        )
    else:
        enrollment_drop_pct = 0.0

    # Hold guard triggers whenever an existing institution's incoming enrollments
    # drop by MORE than max_enrollment_drop_pct (including an accidental empty feed -> 100% drop).
    hold_triggered = (current_enroll_count > 0) and (enrollment_drop_pct > drop_limit)
    hold_reason = ''
    if hold_triggered:
        hold_reason = (
            f'Sync held: incoming enrollments dropped by {enrollment_drop_pct}% '
            f'({current_enroll_count} -> {incoming_enroll_count}), exceeding the '
            f'max_enrollment_drop_pct guard of {drop_limit}%.'
        )

    return {
        'dry_run': True,
        'can_apply': not hold_triggered,
        'hold_triggered': hold_triggered,
        'hold_reason': hold_reason,
        'mapping_mode': 'canonical' if any(k in mapping_config for k in CANONICAL_ENTITIES) else ('flat' if mapping_config else 'default'),
        'enrollment_guard': {
            'current_enrollment_count': current_enroll_count,
            'incoming_enrollment_count': incoming_enroll_count,
            'to_drop_count': enroll_to_drop,
            'delta_count': delta_count,
            'enrollment_drop_pct': enrollment_drop_pct,
            'max_enrollment_drop_pct': drop_limit,
            'hold_triggered': hold_triggered,
            'reason': hold_reason,
        },
        'entities': {
            'OrgNode': {
                'read_only': True,
                'incoming': len(org_dtos),
                'matched_existing': org_matched,
                'unmatched_ignored': org_unmatched,
                'note': 'OrgNode is strictly read-only (Faculty -> Dept -> Level); sync never mutates org hierarchy.',
            },
            'Person': {
                'incoming': len(person_dtos),
                'to_create': len(p_create),
                'to_update': len(p_update),
                'unchanged': p_unchanged,
                'sample_creates': p_create[:10],
                'sample_updates': p_update[:10],
            },
            'Course': {
                'incoming': len(course_dtos),
                'to_create': len(c_create),
                'to_update': len(c_update),
                'unchanged': c_unchanged,
                'sample_creates': c_create[:10],
                'sample_updates': c_update[:10],
            },
            'SectionSlot': {
                'flat': True,
                'incoming': len(section_dtos),
                'cross_listed_count': cross_listed_count,
                'to_create': len(s_create),
                'to_update': len(s_update),
                'unchanged': s_unchanged,
                'sample_creates': s_create[:10],
                'sample_updates': s_update[:10],
            },
            'Enrollment': {
                'current': current_enroll_count,
                'incoming': incoming_enroll_count,
                'to_create': enroll_to_create,
                'to_update': enroll_to_update,
                'to_drop': enroll_to_drop,
                'delta_count': delta_count,
                'enrollment_drop_pct': enrollment_drop_pct,
            },
        },
        'totals': {
            'incoming_total': len(org_dtos) + len(person_dtos) + len(course_dtos) + len(section_dtos) + len(enroll_dtos),
            'to_create': len(p_create) + len(c_create) + len(s_create) + enroll_to_create,
            'to_update': len(p_update) + len(c_update) + len(s_update) + enroll_to_update,
        },
        '_dtos': {
            'persons': person_dtos,
            'courses': course_dtos,
            'sections': section_dtos,
            'enrollments': enroll_dtos,
        },
    }


def _public_diff(diff: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in diff.items() if k != '_dtos'}


def execute_canonical_sync(
    institution,
    adapter,
    connection=None,
    dry_run: bool = False,
    force_override_hold: bool = False,
    mapping_override: Optional[Dict[str, Any]] = None,
    max_enrollment_drop_pct: Optional[float] = None,
    actor=None,
    request=None,
) -> Dict[str, Any]:
    """
    Execute a dry-run diff preview OR guarded, SQLite-safe batched canonical sync.

    - ``dry_run=True``: returns diff preview with ZERO DB mutations.
    - ``dry_run=False``: enforces ``max_enrollment_drop_pct`` hold guard before any
      write; batches upserts via ``batched_upsert`` (SQLite & PostgreSQL safe).
    """
    from .models import SyncRun

    diff = compute_sync_diff(
        institution=institution,
        adapter=adapter,
        connection=connection,
        mapping_override=mapping_override,
        max_enrollment_drop_pct=max_enrollment_drop_pct,
    )
    public = _public_diff(diff)

    if dry_run:
        return {
            'status': 'preview',
            'dry_run': True,
            'hold_triggered': diff['hold_triggered'],
            'can_apply': diff['can_apply'],
            'hold_reason': diff['hold_reason'],
            'enrollment_guard': diff['enrollment_guard'],
            'diff': public,
            'sync_run_id': None,
        }

    # Hold guard enforcement before ANY mutation!
    if diff['hold_triggered'] and not force_override_hold:
        sync_run = None
        if connection is not None:
            sync_run = SyncRun.objects.create(
                connection=connection,
                run_type=SyncRun.RunType.FULL,
                status=SyncRun.RunStatus.HELD,
                dry_run=False,
                records_fetched=diff['totals']['incoming_total'],
                error_detail=diff['hold_reason'],
                hold_reason=diff['hold_reason'],
                diff_summary=public,
                completed_at=timezone.now(),
            )
        AuditService.log(
            user=actor,
            action='SYNC_HELD_ENROLLMENT_DROP',
            resource_type='sms_connection',
            resource_id=str(connection.id) if connection else '',
            request=request,
            extra_data={
                'enrollment_guard': diff['enrollment_guard'],
                'hold_reason': diff['hold_reason'],
                'sync_run_id': str(sync_run.id) if sync_run else None,
            },
        )
        return {
            'status': 'held',
            'dry_run': False,
            'hold_triggered': True,
            'can_apply': False,
            'hold_reason': diff['hold_reason'],
            'enrollment_guard': diff['enrollment_guard'],
            'diff': public,
            'sync_run_id': str(sync_run.id) if sync_run else None,
            'records_created': 0,
            'records_updated': 0,
        }

    # Perform SQLite-safe batched upserts across Person, Course, SectionSlot, Enrollment.
    dtos = diff['_dtos']
    dept_map = _resolve_dept_map(institution)
    level_map = _resolve_level_map(institution)

    total_created = 0
    total_updated = 0
    entity_counts: Dict[str, Dict[str, int]] = {}

    with transaction.atomic():
        # 1. Person -> Student (batched_upsert)
        student_rows = []
        for p in dtos['persons']:
            if not p.student_id:
                continue
            dept = dept_map.get((p.department_code or '').upper())
            lvl = level_map.get((p.level_name or '').upper())
            student_rows.append({
                'institution_id': institution.id,
                'student_id': p.student_id,
                'first_name': p.first_name or p.student_id,
                'last_name': p.last_name or '',
                'email': p.email or '',
                'phone': p.phone or '',
                'department_id': dept.id if dept else None,
                'level_id': lvl.id if lvl else None,
                'external_id': p.external_id or p.student_id,
                'is_active': p.is_active,
            })
        p_created, p_updated, _, _ = batched_upsert(
            Student,
            lookup_fields=('institution_id', 'student_id'),
            update_fields=('first_name', 'last_name', 'email', 'phone', 'department_id', 'level_id', 'external_id', 'is_active'),
            rows=student_rows,
        )
        entity_counts['Person'] = {'created': p_created, 'updated': p_updated}
        total_created += p_created
        total_updated += p_updated

        # 2. Course -> Course (batched_upsert)
        course_rows = []
        for c in dtos['courses']:
            if not c.course_code:
                continue
            dept = dept_map.get((c.department_code or '').upper())
            lvl = level_map.get((c.level_name or '').upper())
            course_rows.append({
                'institution_id': institution.id,
                'course_code': c.course_code,
                'course_title': c.course_title or c.course_code,
                'credits': c.credits,
                'department_id': dept.id if dept else None,
                'level_id': lvl.id if lvl else None,
                'external_id': c.external_id or c.course_code,
                'is_active': c.is_active,
            })
        c_created, c_updated, _, _ = batched_upsert(
            Course,
            lookup_fields=('institution_id', 'course_code'),
            update_fields=('course_title', 'credits', 'department_id', 'level_id', 'external_id', 'is_active'),
            rows=course_rows,
        )
        entity_counts['Course'] = {'created': c_created, 'updated': c_updated}
        total_created += c_created
        total_updated += c_updated

        # Reload course/student maps after upserts for SectionSlot & Enrollment linking
        courses_by_code = {
            crs.course_code.upper(): crs
            for crs in Course.objects.filter(institution=institution)
        }
        students_by_code = {
            s.student_id.upper(): s
            for s in Student.objects.filter(institution=institution)
        }
        students_by_ext = {
            s.external_id: s
            for s in Student.objects.filter(institution=institution) if s.external_id
        }

        # 3. SectionSlot (flat!) -> SectionSlot (batched_upsert)
        slot_rows = []
        for s in dtos['sections']:
            if not s.slot_code:
                continue
            codes = list(s.course_codes or [])
            primary_course = courses_by_code.get(codes[0].upper()) if codes else None
            dept = dept_map.get((s.department_code or '').upper()) or (primary_course.department if primary_course else None)
            lvl = level_map.get((s.level_name or '').upper()) or (primary_course.level if primary_course else None)
            slot_rows.append({
                'institution_id': institution.id,
                'slot_code': s.slot_code,
                'title': s.title or s.slot_code,
                'course_id': primary_course.id if primary_course else None,
                'course_codes': codes,
                'section_name': s.section_name or 'A',
                'department_id': dept.id if dept else None,
                'level_id': lvl.id if lvl else None,
                'instructor_name': s.instructor_name or '',
                'room_code': s.room_code or '',
                'day_of_week': s.day_of_week or 'monday',
                'start_time': _parse_time_str(s.start_time, dt_time(9, 0)),
                'end_time': _parse_time_str(s.end_time, dt_time(10, 0)),
                'semester': s.semester or 'Semester 1',
                'academic_year': s.academic_year or '2026/2027',
                'capacity': s.capacity,
                'is_cross_listed': len(codes) > 1 or bool(s.is_cross_listed),
                'is_active': s.is_active,
                'metadata': {'external_id': s.external_id},
            })
        s_created, s_updated, _, _ = batched_upsert(
            SectionSlot,
            lookup_fields=('institution_id', 'slot_code'),
            update_fields=(
                'title', 'course_id', 'course_codes', 'section_name', 'department_id',
                'level_id', 'instructor_name', 'room_code', 'day_of_week', 'start_time',
                'end_time', 'semester', 'academic_year', 'capacity', 'is_cross_listed',
                'is_active', 'metadata',
            ),
            rows=slot_rows,
        )
        entity_counts['SectionSlot'] = {'created': s_created, 'updated': s_updated}
        total_created += s_created
        total_updated += s_updated

        slots_by_code = {
            sl.slot_code.upper(): sl
            for sl in SectionSlot.objects.filter(institution=institution)
        }

        # 4. Enrollment -> CourseRegistration (batched_upsert)
        # For cross-listed section slots without an explicit course_code, enroll under primary course.
        enroll_rows = []
        for e in dtos['enrollments']:
            stu = (
                students_by_code.get((e.student_code or '').upper())
                or students_by_ext.get(e.student_external_id)
            )
            slot = slots_by_code.get((e.section_slot_code or '').upper()) if e.section_slot_code else None
            crs = courses_by_code.get((e.course_code or '').upper())
            if crs is None and slot is not None and slot.course_id:
                crs = slot.course
            if stu is None or crs is None:
                continue
            enroll_rows.append({
                'institution_id': institution.id,
                'student_id': stu.id,
                'course_id': crs.id,
                'semester': e.semester or 'Semester 1',
                'academic_year': e.academic_year or '2026/2027',
                'external_id': e.external_id or '',
                'section_slot_id': slot.id if slot else None,
                'status': e.status or 'enrolled',
            })
        e_created, e_updated, _, _ = batched_upsert(
            CourseRegistration,
            lookup_fields=('student_id', 'course_id', 'semester', 'academic_year'),
            update_fields=('external_id', 'section_slot_id', 'status'),
            rows=enroll_rows,
        )
        entity_counts['Enrollment'] = {'created': e_created, 'updated': e_updated}
        total_created += e_created
        total_updated += e_updated

    sync_run = None
    if connection is not None:
        sync_run = SyncRun.objects.create(
            connection=connection,
            run_type=SyncRun.RunType.FULL,
            status=SyncRun.RunStatus.SUCCESS,
            dry_run=False,
            records_fetched=diff['totals']['incoming_total'],
            records_created=total_created,
            records_updated=total_updated,
            records_failed=0,
            diff_summary=public,
            completed_at=timezone.now(),
        )

    AuditService.log(
        user=actor,
        action='CANONICAL_SYNC_APPLIED',
        resource_type='sms_connection',
        resource_id=str(connection.id) if connection else '',
        request=request,
        extra_data={
            'force_override_hold': bool(force_override_hold and diff['hold_triggered']),
            'entity_counts': entity_counts,
            'enrollment_guard': diff['enrollment_guard'],
        },
    )

    return {
        'status': 'success',
        'dry_run': False,
        'hold_triggered': False,
        'hold_overridden': bool(force_override_hold and diff['hold_triggered']),
        'can_apply': True,
        'records_created': total_created,
        'records_updated': total_updated,
        'entity_counts': entity_counts,
        'enrollment_guard': diff['enrollment_guard'],
        'diff': public,
        'sync_run_id': str(sync_run.id) if sync_run else None,
    }
