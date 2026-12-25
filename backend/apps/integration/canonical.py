"""
Canonical Academic DTOs, JSON Mapping Config, Read-Only OrgNode Tree, and Flat SectionSlot Normalizer.

The 5 canonical DTOs for the Academic & Canonical Sync Hub:
  1. OrgNode      — read-only hierarchy/filter tree (Faculty -> Dept -> Level)
  2. Person       — student / learner / staff identity record
  3. Course       — course catalogue entry
  4. SectionSlot  — flat schedule slot supporting cross-listed / shared classes
  5. Enrollment   — student-to-course / section enrollment record
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Sequence, Tuple


CANONICAL_ENTITIES = ('OrgNode', 'Person', 'Course', 'SectionSlot', 'Enrollment')

CANONICAL_ENTITY_SCHEMAS: Dict[str, Dict[str, Any]] = {
    'OrgNode': {
        'description': 'Read-only academic hierarchy/filter node (Faculty -> Department -> Level).',
        'read_only': True,
        'fields': {
            'id': 'string (external or canonical key)',
            'node_type': 'faculty | department | level',
            'code': 'string (short code)',
            'name': 'string (display name)',
            'parent_id': 'string | null (parent node id)',
            'parent_name': 'string | null (parent display name)',
        },
    },
    'Person': {
        'description': 'Canonical learner/person record aligned with Student.',
        'read_only': False,
        'fields': {
            'external_id': 'string (SMS primary key)',
            'student_id': 'string (matric / registration number)',
            'first_name': 'string',
            'last_name': 'string',
            'email': 'string',
            'phone': 'string',
            'department_code': 'string (maps read-only to OrgNode department)',
            'level_name': 'string (maps read-only to OrgNode level)',
            'role': 'student | lecturer | staff',
            'is_active': 'boolean',
        },
    },
    'Course': {
        'description': 'Canonical course catalogue entry aligned with courses.Course.',
        'read_only': False,
        'fields': {
            'external_id': 'string',
            'course_code': 'string',
            'course_title': 'string',
            'credits': 'integer',
            'department_code': 'string',
            'level_name': 'string',
            'is_active': 'boolean',
        },
    },
    'SectionSlot': {
        'description': 'Flat schedule slot supporting cross-listed/shared classes without rigid hierarchy.',
        'read_only': False,
        'flat': True,
        'fields': {
            'external_id': 'string',
            'slot_code': 'string',
            'title': 'string',
            'course_codes': 'list[string] (1 or more course codes for cross-listed/shared classes)',
            'section_name': 'string',
            'department_code': 'string',
            'level_name': 'string',
            'instructor_name': 'string',
            'room_code': 'string',
            'day_of_week': 'monday..sunday',
            'start_time': 'HH:MM',
            'end_time': 'HH:MM',
            'semester': 'string',
            'academic_year': 'string',
            'capacity': 'integer | null',
            'is_active': 'boolean',
        },
    },
    'Enrollment': {
        'description': 'Canonical student-to-course / flat section enrollment.',
        'read_only': False,
        'fields': {
            'external_id': 'string',
            'student_external_id': 'string',
            'student_code': 'string (matric)',
            'course_code': 'string',
            'section_slot_code': 'string (optional flat section slot code)',
            'semester': 'string',
            'academic_year': 'string',
            'status': 'enrolled | dropped | completed',
        },
    },
}

DEFAULT_CANONICAL_MAPPING: Dict[str, Dict[str, str]] = {
    'OrgNode': {
        'id': 'id',
        'node_type': 'node_type',
        'code': 'code',
        'name': 'name',
        'parent_id': 'parent_id',
        'parent_name': 'parent_name',
    },
    'Person': {
        'external_id': 'external_id',
        'student_id': 'student_id',
        'first_name': 'first_name',
        'last_name': 'last_name',
        'email': 'email',
        'phone': 'phone',
        'department_code': 'department_code',
        'level_name': 'level_name',
        'is_active': 'is_active',
    },
    'Course': {
        'external_id': 'external_id',
        'course_code': 'course_code',
        'course_title': 'course_title',
        'credits': 'credits',
        'department_code': 'department_code',
        'level_name': 'level_name',
        'is_active': 'is_active',
    },
    'SectionSlot': {
        'external_id': 'external_id',
        'slot_code': 'slot_code',
        'title': 'title',
        'course_codes': 'course_codes',
        'section_name': 'section_name',
        'department_code': 'department_code',
        'level_name': 'level_name',
        'instructor_name': 'instructor_name',
        'room_code': 'room_code',
        'day_of_week': 'day_of_week',
        'start_time': 'start_time',
        'end_time': 'end_time',
        'semester': 'semester',
        'academic_year': 'academic_year',
        'capacity': 'capacity',
        'is_active': 'is_active',
    },
    'Enrollment': {
        'external_id': 'external_id',
        'student_external_id': 'student_external_id',
        'student_code': 'student_code',
        'course_code': 'course_code',
        'section_slot_code': 'section_slot_code',
        'semester': 'semester',
        'academic_year': 'academic_year',
        'status': 'status',
    },
}

VALID_DAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


# ---------------------------------------------------------------------------
# Canonical DTO dataclasses
# ---------------------------------------------------------------------------

@dataclass
class OrgNodeDTO:
    id: str
    entity_id: Optional[str]
    node_type: str  # faculty | department | level
    code: str
    name: str
    parent_id: Optional[str] = None
    parent_name: Optional[str] = None
    path: List[str] = field(default_factory=list)
    faculty_id: Optional[str] = None
    department_id: Optional[str] = None
    level_id: Optional[str] = None
    student_count: int = 0
    course_count: int = 0
    read_only: bool = True
    children: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PersonDTO:
    external_id: str
    student_id: str
    first_name: str
    last_name: str
    email: str = ''
    phone: str = ''
    department_code: str = ''
    department_id: Optional[str] = None
    department_name: str = ''
    level_name: str = ''
    level_id: Optional[str] = None
    role: str = 'student'
    is_active: bool = True
    source_system: str = 'sms'
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def full_name(self) -> str:
        return f'{self.first_name} {self.last_name}'.strip()

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d['full_name'] = self.full_name
        return d


@dataclass
class CourseDTO:
    external_id: str
    course_code: str
    course_title: str
    credits: int = 3
    department_code: str = ''
    department_id: Optional[str] = None
    department_name: str = ''
    level_name: str = ''
    level_id: Optional[str] = None
    is_active: bool = True
    source_system: str = 'sms'
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SectionSlotDTO:
    """Flat section schedule slot — supports cross-listed/shared classes."""
    external_id: str
    slot_code: str
    title: str = ''
    course_codes: List[str] = field(default_factory=list)
    section_name: str = 'A'
    department_code: str = ''
    department_id: Optional[str] = None
    level_name: str = ''
    level_id: Optional[str] = None
    instructor_name: str = ''
    room_code: str = ''
    day_of_week: str = 'monday'
    start_time: str = '09:00'
    end_time: str = '10:00'
    semester: str = ''
    academic_year: str = ''
    capacity: Optional[int] = None
    is_cross_listed: bool = False
    is_active: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d['is_cross_listed'] = len(self.course_codes) > 1 or bool(self.is_cross_listed)
        d['flat'] = True
        return d


@dataclass
class EnrollmentDTO:
    external_id: str = ''
    student_external_id: str = ''
    student_code: str = ''
    course_code: str = ''
    section_slot_code: str = ''
    semester: str = ''
    academic_year: str = ''
    status: str = 'enrolled'
    source_system: str = 'sms'
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# JSON mapping config validation & application
# ---------------------------------------------------------------------------

def validate_mapping_config(mapping: Any) -> Dict[str, Any]:
    """
    Validate a JSON mapping config stored in ``SMSConnection.field_mapping``.

    Accepts BOTH:
      1. Legacy flat field mapping: ``{"student_id": "matric_no", "first_name": "fname"}``
      2. Canonical 5-entity mapping:
         ``{"Person": {"student_id": "matric_no"}, "Course": {...},
            "SectionSlot": {...}, "Enrollment": {...}, "OrgNode": {...},
            "max_enrollment_drop_pct": 20.0}``
    """
    if mapping in (None, ''):
        return {}
    if not isinstance(mapping, dict):
        raise ValueError('field_mapping must be a JSON object.')

    cleaned: Dict[str, Any] = {}
    for key, val in mapping.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError('Mapping keys must be non-empty strings.')
        key = key.strip()
        if key in CANONICAL_ENTITIES:
            if not isinstance(val, dict):
                raise ValueError(f'Mapping section "{key}" must be an object of target -> source field names.')
            sec = {}
            for target_field, source_field in val.items():
                if not isinstance(target_field, str) or not isinstance(source_field, str):
                    raise ValueError(f'Mapping entries under "{key}" must map strings to strings.')
                t, s = target_field.strip(), source_field.strip()
                if not t:
                    raise ValueError(f'Empty target field name under "{key}".')
                if len(t) > 80 or len(s) > 80:
                    raise ValueError(f'Field names under "{key}" must be 80 characters or fewer.')
                if s:
                    sec[t] = s
            cleaned[key] = sec
        elif key == 'max_enrollment_drop_pct':
            try:
                pct = float(val)
            except (TypeError, ValueError):
                raise ValueError('max_enrollment_drop_pct must be a number between 0 and 100.')
            if pct < 0.0 or pct > 100.0:
                raise ValueError('max_enrollment_drop_pct must be between 0 and 100.')
            cleaned[key] = pct
        elif key == 'version':
            cleaned[key] = str(val)[:20]
        else:
            # Legacy flat mapping: target_field -> source_field (string -> string)
            if not isinstance(val, str):
                raise ValueError(f'Mapping value for "{key}" must be a string (or a section object for {CANONICAL_ENTITIES}).')
            k, v = key.strip(), val.strip()
            if len(k) > 80 or len(v) > 80:
                raise ValueError('Field mapping names must be 80 characters or fewer.')
            if v:
                cleaned[k] = v
    return cleaned


def _extract_entity_mapping(mapping_config: Optional[Dict[str, Any]], entity_type: str) -> Dict[str, str]:
    """
    Resolve target_field -> source_field mapping for one canonical entity.

    Supports structured ``mapping_config[entity_type]`` AND falls back to
    legacy flat ``mapping_config`` keys when entity_type == 'Person' (and
    shared flat keys for other entities).
    """
    resolved = dict(DEFAULT_CANONICAL_MAPPING.get(entity_type, {}))
    if not mapping_config or not isinstance(mapping_config, dict):
        return resolved

    # Structured section takes precedence
    section = mapping_config.get(entity_type)
    if isinstance(section, dict):
        for target_field, source_field in section.items():
            if source_field:
                resolved[target_field] = source_field
        return resolved

    # Flat legacy mapping applies to Person primarily, and any matching target key elsewhere
    for k, v in mapping_config.items():
        if k in CANONICAL_ENTITIES or k in ('max_enrollment_drop_pct', 'version'):
            continue
        if isinstance(v, str) and k in resolved:
            resolved[k] = v
    return resolved


def _pick(raw: Dict[str, Any], candidates: Sequence[str], default: Any = '') -> Any:
    """Return the first non-empty value found in ``raw`` for ``candidates``."""
    if not isinstance(raw, dict):
        return default
    for key in candidates:
        if '.' in key:
            cur: Any = raw
            ok = True
            for part in key.split('.'):
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    ok = False
                    break
            if ok and cur is not None and cur != '':
                return cur
        elif key in raw and raw[key] is not None and raw[key] != '':
            return raw[key]
    return default


def _as_bool(val: Any, default: bool = True) -> bool:
    if val is None or val == '':
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    return str(val).strip().lower() not in ('false', '0', 'no', 'inactive')


def _as_course_codes(val: Any, fallback_code: Any = None) -> List[str]:
    codes: List[str] = []
    if isinstance(val, (list, tuple)):
        parts = [str(x).strip().upper() for x in val]
    elif isinstance(val, str) and val.strip():
        parts = [p.strip().upper() for p in val.replace(';', ',').replace('/', ',').split(',')]
    else:
        parts = []
    if fallback_code:
        parts.append(str(fallback_code).strip().upper())
    for p in parts:
        if p and p not in codes:
            codes.append(p)
    return codes


def map_raw_to_org_node(raw: Dict[str, Any], mapping_config: Optional[Dict[str, Any]] = None) -> OrgNodeDTO:
    m = _extract_entity_mapping(mapping_config, 'OrgNode')
    node_type = str(_pick(raw, [m.get('node_type', 'node_type'), 'type', 'org_type'], 'department')).strip().lower()
    if node_type not in ('faculty', 'department', 'level'):
        node_type = 'department'
    name = str(_pick(raw, [m.get('name', 'name'), 'title', 'department_name', 'faculty_name'], '')).strip()
    code = str(_pick(raw, [m.get('code', 'code'), 'dept_code', 'faculty_code'], '')).strip().upper()
    if not code and name:
        code = ''.join(w[0] for w in name.split() if w)[:10].upper()
    ext_id = str(_pick(raw, [m.get('id', 'id'), 'external_id', 'org_id'], code or name)).strip()
    parent_id = _pick(raw, [m.get('parent_id', 'parent_id'), 'parent_code', 'faculty_code'], None)
    parent_name = _pick(raw, [m.get('parent_name', 'parent_name'), 'faculty_name', 'parent'], None)
    return OrgNodeDTO(
        id=ext_id,
        entity_id=None,
        node_type=node_type,
        code=code,
        name=name,
        parent_id=str(parent_id) if parent_id not in (None, '') else None,
        parent_name=str(parent_name).strip() if parent_name not in (None, '') else None,
    )


def map_raw_to_person(raw: Dict[str, Any], mapping_config: Optional[Dict[str, Any]] = None) -> PersonDTO:
    m = _extract_entity_mapping(mapping_config, 'Person')
    student_id = str(_pick(raw, [
        m.get('student_id', 'student_id'), 'student_id', 'matric_no', 'matricule', 'reg_no', 'student_number',
    ])).strip()
    ext_id = str(_pick(raw, [
        m.get('external_id', 'external_id'), 'external_id', 'sms_id', 'id', 'student_pk', 'student_id',
    ], student_id)).strip()
    first_name = str(_pick(raw, [
        m.get('first_name', 'first_name'), 'first_name', 'firstname', 'given_name',
    ])).strip()
    last_name = str(_pick(raw, [
        m.get('last_name', 'last_name'), 'last_name', 'lastname', 'surname', 'family_name',
    ])).strip()
    full = str(_pick(raw, ['full_name', 'name'])).strip()
    if (not first_name and not last_name) and full:
        parts = full.split(None, 1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else ''
    email = str(_pick(raw, [m.get('email', 'email'), 'email', 'email_addr'])).strip().lower()
    phone = str(_pick(raw, [m.get('phone', 'phone'), 'phone', 'telephone', 'mobile'])).strip()
    dept_code = str(_pick(raw, [
        m.get('department_code', 'department_code'), 'department_code', 'department', 'dept_code', 'dept',
    ])).strip()
    level_name = str(_pick(raw, [
        m.get('level_name', 'level_name'), 'level_name', 'level', 'year', 'study_year', 'academic_level',
    ])).strip()
    is_active = _as_bool(_pick(raw, [m.get('is_active', 'is_active'), 'is_active', 'active'], True), True)
    return PersonDTO(
        external_id=ext_id or student_id,
        student_id=student_id or ext_id,
        first_name=first_name,
        last_name=last_name,
        email=email,
        phone=phone,
        department_code=dept_code,
        level_name=level_name,
        is_active=is_active,
    )


def map_raw_to_course(raw: Dict[str, Any], mapping_config: Optional[Dict[str, Any]] = None) -> CourseDTO:
    m = _extract_entity_mapping(mapping_config, 'Course')
    code = str(_pick(raw, [
        m.get('course_code', 'course_code'), 'course_code', 'code', 'course_id', 'module_code',
    ])).strip().upper()
    ext_id = str(_pick(raw, [
        m.get('external_id', 'external_id'), 'external_id', 'id', 'course_pk', 'course_code', 'code',
    ], code)).strip()
    title = str(_pick(raw, [
        m.get('course_title', 'course_title'), 'course_title', 'title', 'name', 'course_name',
    ], code)).strip()
    try:
        credits = int(_pick(raw, [m.get('credits', 'credits'), 'credits', 'credit_units', 'units'], 3) or 3)
    except (TypeError, ValueError):
        credits = 3
    dept_code = str(_pick(raw, [
        m.get('department_code', 'department_code'), 'department_code', 'department', 'dept_code', 'dept',
    ])).strip()
    level_name = str(_pick(raw, [
        m.get('level_name', 'level_name'), 'level_name', 'level', 'academic_level',
    ])).strip()
    is_active = _as_bool(_pick(raw, [m.get('is_active', 'is_active'), 'is_active', 'active'], True), True)
    return CourseDTO(
        external_id=ext_id or code,
        course_code=code,
        course_title=title or code,
        credits=max(1, min(credits, 30)),
        department_code=dept_code,
        level_name=level_name,
        is_active=is_active,
    )


def map_raw_to_section_slot(raw: Dict[str, Any], mapping_config: Optional[Dict[str, Any]] = None) -> SectionSlotDTO:
    m = _extract_entity_mapping(mapping_config, 'SectionSlot')
    raw_codes = _pick(raw, [
        m.get('course_codes', 'course_codes'), 'course_codes', 'cross_listed_courses', 'courses', 'course_code', 'course',
    ])
    course_codes = _as_course_codes(raw_codes, _pick(raw, ['primary_course_code', 'course_code']))
    slot_code = str(_pick(raw, [
        m.get('slot_code', 'slot_code'), 'slot_code', 'section_code', 'section_id', 'code',
    ])).strip().upper()
    if not slot_code:
        base = '-'.join(course_codes) if course_codes else 'SEC'
        sec = str(_pick(raw, [m.get('section_name', 'section_name'), 'section_name', 'section'], 'A')).strip().upper()
        slot_code = f'{base}-{sec}'
    ext_id = str(_pick(raw, [
        m.get('external_id', 'external_id'), 'external_id', 'id', 'slot_id', 'section_code', 'slot_code',
    ], slot_code)).strip()
    title = str(_pick(raw, [m.get('title', 'title'), 'title', 'name', 'section_title'], '')).strip()
    section_name = str(_pick(raw, [m.get('section_name', 'section_name'), 'section_name', 'section'], 'A')).strip() or 'A'
    dept_code = str(_pick(raw, [
        m.get('department_code', 'department_code'), 'department_code', 'department', 'dept_code',
    ])).strip()
    level_name = str(_pick(raw, [
        m.get('level_name', 'level_name'), 'level_name', 'level',
    ])).strip()
    instructor_name = str(_pick(raw, [
        m.get('instructor_name', 'instructor_name'), 'instructor_name', 'lecturer_name', 'lecturer', 'instructor',
    ])).strip()
    room_code = str(_pick(raw, [
        m.get('room_code', 'room_code'), 'room_code', 'room', 'classroom', 'room_number',
    ])).strip()
    day = str(_pick(raw, [
        m.get('day_of_week', 'day_of_week'), 'day_of_week', 'weekday', 'day',
    ], 'monday')).strip().lower()
    if day not in VALID_DAYS:
        day = 'monday'
    start_t = str(_pick(raw, [m.get('start_time', 'start_time'), 'start_time', 'start'], '09:00')).strip()[:5]
    end_t = str(_pick(raw, [m.get('end_time', 'end_time'), 'end_time', 'end'], '10:00')).strip()[:5]
    semester = str(_pick(raw, [m.get('semester', 'semester'), 'semester', 'term'], '')).strip()
    academic_year = str(_pick(raw, [
        m.get('academic_year', 'academic_year'), 'academic_year', 'session_year', 'year',
    ], '')).strip()
    cap_raw = _pick(raw, [m.get('capacity', 'capacity'), 'capacity'], None)
    try:
        capacity = int(cap_raw) if cap_raw not in (None, '') else None
    except (TypeError, ValueError):
        capacity = None
    is_active = _as_bool(_pick(raw, [m.get('is_active', 'is_active'), 'is_active', 'active'], True), True)
    return SectionSlotDTO(
        external_id=ext_id,
        slot_code=slot_code,
        title=title or (f'{"/".join(course_codes)} Section {section_name}' if course_codes else slot_code),
        course_codes=course_codes,
        section_name=section_name,
        department_code=dept_code,
        level_name=level_name,
        instructor_name=instructor_name,
        room_code=room_code,
        day_of_week=day,
        start_time=start_t or '09:00',
        end_time=end_t or '10:00',
        semester=semester,
        academic_year=academic_year,
        capacity=capacity,
        is_cross_listed=len(course_codes) > 1,
        is_active=is_active,
    )


def map_raw_to_enrollment(raw: Dict[str, Any], mapping_config: Optional[Dict[str, Any]] = None) -> EnrollmentDTO:
    m = _extract_entity_mapping(mapping_config, 'Enrollment')
    stu_ext = str(_pick(raw, [
        m.get('student_external_id', 'student_external_id'), 'student_external_id', 'student_sms_id',
    ])).strip()
    stu_code = str(_pick(raw, [
        m.get('student_code', 'student_code'), 'student_code', 'student_id', 'matric_no', 'student_number',
    ])).strip()
    course_code = str(_pick(raw, [
        m.get('course_code', 'course_code'), 'course_code', 'code',
    ])).strip().upper()
    slot_code = str(_pick(raw, [
        m.get('section_slot_code', 'section_slot_code'), 'section_slot_code', 'slot_code', 'section_code',
    ])).strip().upper()
    semester = str(_pick(raw, [
        m.get('semester', 'semester'), 'semester', 'term',
    ], '')).strip()
    academic_year = str(_pick(raw, [
        m.get('academic_year', 'academic_year'), 'academic_year', 'session_year',
    ], '')).strip()
    ext_id = str(_pick(raw, [
        m.get('external_id', 'external_id'), 'external_id', 'id', 'reg_id',
    ], f'{stu_code or stu_ext}:{course_code}:{semester}:{academic_year}')).strip()
    status = str(_pick(raw, [
        m.get('status', 'status'), 'status', 'enrollment_status',
    ], 'enrolled')).strip().lower() or 'enrolled'
    return EnrollmentDTO(
        external_id=ext_id,
        student_external_id=stu_ext,
        student_code=stu_code,
        course_code=course_code,
        section_slot_code=slot_code,
        semester=semester,
        academic_year=academic_year,
        status=status,
    )


# ---------------------------------------------------------------------------
# Read-only OrgNode hierarchy/filter tree builder (Faculty -> Dept -> Level)
# ---------------------------------------------------------------------------

def _slug_code(name: str, explicit: str = '') -> str:
    if explicit:
        return explicit.upper()
    words = [w for w in (name or '').split() if w]
    return ''.join(w[0] for w in words)[:8].upper() if words else ''


def build_readonly_org_nodes(
    institution,
    node_type: Optional[str] = None,
    parent_id: Optional[str] = None,
    faculty_id: Optional[str] = None,
    department_id: Optional[str] = None,
    search: Optional[str] = None,
    as_tree: bool = False,
) -> List[Dict[str, Any]]:
    """
    Build the strictly read-only OrgNode hierarchy/filter tree:
      Faculty -> Department -> AcademicLevel

    Never mutates organization structure — used exclusively for filtering,
    scope inspection, and canonical sync mapping alignment.
    """
    from apps.institutions.models import Faculty, Department, AcademicLevel
    from apps.students.models import Student
    from apps.courses.models import Course
    from django.db.models import Count

    faculties_qs = Faculty.objects.filter(institution=institution).order_by('name')
    if faculty_id:
        faculties_qs = faculties_qs.filter(pk=faculty_id)
    faculties = list(faculties_qs)

    depts_qs = Department.objects.filter(institution=institution).select_related('faculty').order_by('name')
    if faculty_id:
        depts_qs = depts_qs.filter(faculty_id=faculty_id)
    if department_id:
        depts_qs = depts_qs.filter(pk=department_id)
    departments = list(depts_qs)

    levels = list(AcademicLevel.objects.filter(institution=institution).order_by('order', 'name'))

    # Aggregate student and course counts without N+1 queries (SQLite + Postgres safe).
    stu_by_dept = {
        str(row['department_id']): row['c']
        for row in Student.objects.filter(institution=institution, is_active=True, department__isnull=False)
        .values('department_id').annotate(c=Count('id'))
    }
    stu_by_level = {
        str(row['level_id']): row['c']
        for row in Student.objects.filter(institution=institution, is_active=True, level__isnull=False)
        .values('level_id').annotate(c=Count('id'))
    }
    stu_total_unscoped = Student.objects.filter(institution=institution, is_active=True, department__isnull=True).count()

    crs_by_dept = {
        str(row['department_id']): row['c']
        for row in Course.objects.filter(institution=institution, is_active=True, department__isnull=False)
        .values('department_id').annotate(c=Count('id'))
    }
    crs_by_level = {
        str(row['level_id']): row['c']
        for row in Course.objects.filter(institution=institution, is_active=True, level__isnull=False)
        .values('level_id').annotate(c=Count('id'))
    }

    # Assemble canonical OrgNodeDTO items.
    faculty_nodes: Dict[str, OrgNodeDTO] = {}
    dept_nodes_by_fac: Dict[str, List[OrgNodeDTO]] = {}
    all_flat: List[OrgNodeDTO] = []

    for fac in faculties:
        fid = str(fac.id)
        fac_code = _slug_code(fac.name, getattr(fac, 'code', ''))
        fac_node = OrgNodeDTO(
            id=f'faculty:{fid}',
            entity_id=fid,
            node_type='faculty',
            code=fac_code,
            name=fac.name,
            parent_id=None,
            parent_name=None,
            path=[fac.name],
            faculty_id=fid,
            department_id=None,
            level_id=None,
            student_count=0,
            course_count=0,
            read_only=True,
        )
        faculty_nodes[fid] = fac_node
        dept_nodes_by_fac[fid] = []

    for dept in departments:
        did = str(dept.id)
        fid = str(dept.faculty_id) if dept.faculty_id else None
        fac_name = dept.faculty.name if dept.faculty else None
        dept_code = _slug_code(dept.name, getattr(dept, 'code', ''))
        sc = stu_by_dept.get(did, 0)
        cc = crs_by_dept.get(did, 0)
        parent_node_id = f'faculty:{fid}' if fid else None
        path = ([fac_name] if fac_name else []) + [dept.name]
        dept_node = OrgNodeDTO(
            id=f'department:{did}',
            entity_id=did,
            node_type='department',
            code=dept_code,
            name=dept.name,
            parent_id=parent_node_id,
            parent_name=fac_name,
            path=path,
            faculty_id=fid,
            department_id=did,
            level_id=None,
            student_count=sc,
            course_count=cc,
            read_only=True,
        )
        if fid and fid in faculty_nodes:
            faculty_nodes[fid].student_count += sc
            faculty_nodes[fid].course_count += cc
            dept_nodes_by_fac[fid].append(dept_node)
        else:
            all_flat.append(dept_node)

    for fid, fac_node in faculty_nodes.items():
        all_flat.append(fac_node)
        all_flat.extend(dept_nodes_by_fac[fid])

    # Academic levels attach under their relevant department (when filtered by dept/faculty)
    # or appear as top-level academic-level nodes when browsing the whole institution.
    if department_id:
        parent_dept = next((d for d in departments if str(d.id) == str(department_id)), None)
        for lvl in levels:
            lid = str(lvl.id)
            lvl_node = OrgNodeDTO(
                id=f'level:{lid}',
                entity_id=lid,
                node_type='level',
                code=f'L{lvl.order}' if lvl.order is not None else _slug_code(lvl.name),
                name=lvl.name,
                parent_id=f'department:{parent_dept.id}' if parent_dept else None,
                parent_name=parent_dept.name if parent_dept else None,
                path=(([parent_dept.faculty.name] if parent_dept and parent_dept.faculty else [])
                      + ([parent_dept.name] if parent_dept else []) + [lvl.name]),
                faculty_id=str(parent_dept.faculty_id) if parent_dept and parent_dept.faculty_id else None,
                department_id=str(parent_dept.id) if parent_dept else None,
                level_id=lid,
                student_count=stu_by_level.get(lid, 0),
                course_count=crs_by_level.get(lid, 0),
                read_only=True,
            )
            all_flat.append(lvl_node)
    else:
        for lvl in levels:
            lid = str(lvl.id)
            lvl_node = OrgNodeDTO(
                id=f'level:{lid}',
                entity_id=lid,
                node_type='level',
                code=f'L{lvl.order}' if lvl.order is not None else _slug_code(lvl.name),
                name=lvl.name,
                parent_id=None,
                parent_name=None,
                path=[lvl.name],
                faculty_id=None,
                department_id=None,
                level_id=lid,
                student_count=stu_by_level.get(lid, 0),
                course_count=crs_by_level.get(lid, 0),
                read_only=True,
            )
            all_flat.append(lvl_node)

    # Apply filters
    nt = (node_type or '').strip().lower()
    q = (search or '').strip().lower()

    if as_tree:
        # Build hierarchical tree: Faculty -> Departments -> Levels (each dept exposes level filters)
        level_dicts = [
            n.to_dict() for n in all_flat
            if n.node_type == 'level' and (not q or q in n.name.lower() or q in n.code.lower())
        ]
        if nt == 'level':
            return level_dicts

        tree: List[Dict[str, Any]] = []
        for fid, fac_node in faculty_nodes.items():
            fd = fac_node.to_dict()
            if nt == 'department':
                dept_dicts = []
                for dn in dept_nodes_by_fac[fid]:
                    if q and q not in dn.name.lower() and q not in dn.code.lower():
                        continue
                    dd = dn.to_dict()
                    dd['children'] = []
                    dept_dicts.append(dd)
                if dept_dicts:
                    tree.extend(dept_dicts)
                continue

            children = []
            for dn in dept_nodes_by_fac[fid]:
                if q and q not in dn.name.lower() and q not in dn.code.lower() and q not in fac_node.name.lower():
                    continue
                dd = dn.to_dict()
                dd['children'] = []
                children.append(dd)
            if q and q not in fac_node.name.lower() and q not in fac_node.code.lower() and not children:
                continue
            fd['children'] = children
            tree.append(fd)

        if nt == 'faculty':
            return tree

        # Include standalone levels bucket when not filtered to department
        if level_dicts and not department_id:
            tree.append({
                'id': 'levels:root',
                'entity_id': None,
                'node_type': 'level_group',
                'code': 'LEVELS',
                'name': 'Academic Levels',
                'parent_id': None,
                'parent_name': None,
                'path': ['Academic Levels'],
                'faculty_id': None,
                'department_id': None,
                'level_id': None,
                'student_count': sum(x['student_count'] for x in level_dicts),
                'course_count': sum(x['course_count'] for x in level_dicts),
                'read_only': True,
                'children': level_dicts,
            })
        return tree

    # Flat filtered list
    results = []
    for n in all_flat:
        if nt and n.node_type != nt:
            continue
        if parent_id and n.parent_id != parent_id:
            continue
        if q and q not in n.name.lower() and q not in n.code.lower():
            continue
        results.append(n.to_dict())
    return results
