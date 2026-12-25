"""
DRF Serializers for the 5 Canonical Academic DTOs + JSON Mapping Config + Flat SectionSlot.

  1. OrgNodeSerializer           — strictly read-only hierarchy/filter node
  2. PersonCanonicalSerializer   — canonical Person view over Student
  3. CourseCanonicalSerializer   — canonical Course view over Course
  4. SectionSlotSerializer       — flat schedule slot supporting cross-listed/shared classes
  5. EnrollmentCanonicalSerializer — canonical Enrollment view over CourseRegistration
  6. CanonicalMappingConfigSerializer — JSON mapping config validator
"""
from rest_framework import serializers

from apps.students.models import Student
from apps.courses.models import Course, CourseRegistration
from apps.timetables.models import SectionSlot
from .canonical import validate_mapping_config


class OrgNodeSerializer(serializers.Serializer):
    """Canonical OrgNode DTO — strictly read-only (Faculty -> Dept -> Level)."""
    id = serializers.CharField(read_only=True)
    entity_id = serializers.CharField(allow_null=True, read_only=True)
    node_type = serializers.CharField(read_only=True)
    code = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    parent_id = serializers.CharField(allow_null=True, read_only=True)
    parent_name = serializers.CharField(allow_null=True, read_only=True)
    path = serializers.ListField(child=serializers.CharField(), read_only=True)
    faculty_id = serializers.CharField(allow_null=True, read_only=True)
    department_id = serializers.CharField(allow_null=True, read_only=True)
    level_id = serializers.CharField(allow_null=True, read_only=True)
    student_count = serializers.IntegerField(read_only=True)
    course_count = serializers.IntegerField(read_only=True)
    read_only = serializers.BooleanField(default=True, read_only=True)
    children = serializers.ListField(child=serializers.DictField(), required=False, read_only=True)


class PersonCanonicalSerializer(serializers.ModelSerializer):
    """Canonical Person DTO aligned with Student."""
    canonical_type = serializers.SerializerMethodField()
    external_id = serializers.CharField(read_only=True)
    student_id = serializers.CharField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    full_name = serializers.ReadOnlyField()
    email = serializers.EmailField(allow_blank=True, required=False)
    phone = serializers.CharField(allow_blank=True, required=False)
    department_id = serializers.UUIDField(source='department.id', read_only=True, allow_null=True)
    department_code = serializers.SerializerMethodField()
    department_name = serializers.CharField(source='department.name', read_only=True, default=None)
    level_id = serializers.UUIDField(source='level.id', read_only=True, allow_null=True)
    level_name = serializers.CharField(source='level.name', read_only=True, default=None)
    role = serializers.SerializerMethodField()
    is_active = serializers.BooleanField(read_only=True)
    embedding_trained = serializers.BooleanField(read_only=True)
    source_system = serializers.SerializerMethodField()

    class Meta:
        model = Student
        fields = [
            'id', 'canonical_type', 'external_id', 'student_id',
            'first_name', 'last_name', 'full_name', 'email', 'phone',
            'role', 'department_id', 'department_code', 'department_name',
            'level_id', 'level_name', 'is_active', 'embedding_trained',
            'source_system', 'created_at', 'updated_at',
        ]
        read_only_fields = fields

    def get_canonical_type(self, obj):
        return 'Person'

    def get_department_code(self, obj):
        dept = getattr(obj, 'department', None)
        if not dept:
            return ''
        return getattr(dept, 'code', '') or _initials(dept.name)

    def get_role(self, obj):
        return 'student'

    def get_source_system(self, obj):
        return 'sms' if obj.external_id else 'local'


class CourseCanonicalSerializer(serializers.ModelSerializer):
    """Canonical Course DTO aligned with courses.Course."""
    canonical_type = serializers.SerializerMethodField()
    external_id = serializers.CharField(read_only=True)
    course_code = serializers.CharField()
    course_title = serializers.CharField()
    credits = serializers.IntegerField(read_only=True)
    department_id = serializers.UUIDField(source='department.id', read_only=True, allow_null=True)
    department_code = serializers.SerializerMethodField()
    department_name = serializers.CharField(source='department.name', read_only=True, default=None)
    level_id = serializers.UUIDField(source='level.id', read_only=True, allow_null=True)
    level_name = serializers.CharField(source='level.name', read_only=True, default=None)
    is_active = serializers.BooleanField(read_only=True)
    source_system = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = [
            'id', 'canonical_type', 'external_id', 'course_code', 'course_title',
            'credits', 'department_id', 'department_code', 'department_name',
            'level_id', 'level_name', 'is_active', 'source_system',
            'created_at', 'updated_at',
        ]
        read_only_fields = fields

    def get_canonical_type(self, obj):
        return 'Course'

    def get_department_code(self, obj):
        dept = getattr(obj, 'department', None)
        if not dept:
            return ''
        return getattr(dept, 'code', '') or _initials(dept.name)

    def get_source_system(self, obj):
        return 'sms' if obj.external_id else 'local'


class SectionSlotSerializer(serializers.ModelSerializer):
    """
    Flat canonical SectionSlot serializer — supports cross-listed / shared
    classes without requiring a rigid single-course or single-lecturer hierarchy.
    """
    canonical_type = serializers.SerializerMethodField()
    course_codes = serializers.ListField(
        child=serializers.CharField(max_length=30),
        required=False,
        default=list,
    )
    instructor_display = serializers.SerializerMethodField()
    classroom_code = serializers.CharField(source='classroom.code', read_only=True, default=None)
    department_name = serializers.CharField(source='department.name', read_only=True, default=None)
    level_name = serializers.CharField(source='level.name', read_only=True, default=None)
    is_currently_active = serializers.SerializerMethodField()
    enrollment_count = serializers.SerializerMethodField()

    class Meta:
        model = SectionSlot
        fields = [
            'id', 'canonical_type', 'institution', 'external_id', 'slot_code',
            'title', 'course', 'course_codes', 'shared_course_ids',
            'section_name', 'department', 'department_name', 'level', 'level_name',
            'instructor', 'instructor_name', 'instructor_display',
            'classroom', 'classroom_code', 'room_code',
            'day_of_week', 'start_time', 'end_time', 'semester', 'academic_year',
            'capacity', 'is_cross_listed', 'is_active', 'metadata',
            'is_currently_active', 'enrollment_count', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'canonical_type', 'institution', 'is_cross_listed',
                            'is_currently_active', 'enrollment_count',
                            'created_at', 'updated_at']

    def get_canonical_type(self, obj):
        return 'SectionSlot'

    def get_instructor_display(self, obj):
        if obj.instructor:
            full = f'{obj.instructor.first_name} {obj.instructor.last_name}'.strip()
            return full or obj.instructor.email
        return obj.instructor_name or ''

    def get_is_currently_active(self, obj):
        return obj.is_currently_active()

    def get_enrollment_count(self, obj):
        if hasattr(obj, 'enrollment_count_annotated'):
            return obj.enrollment_count_annotated
        return obj.course_registrations.count()

    def validate_day_of_week(self, value):
        v = (value or '').strip().lower()
        valid = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
        if v not in valid:
            raise serializers.ValidationError(f'day_of_week must be one of {valid}.')
        return v

    def validate_course_codes(self, value):
        if isinstance(value, str):
            parts = [p.strip().upper() for p in value.replace(';', ',').replace('/', ',').split(',')]
        elif isinstance(value, (list, tuple)):
            parts = [str(p).strip().upper() for p in value]
        else:
            parts = []
        out = []
        for p in parts:
            if p and p not in out:
                out.append(p)
        return out

    def validate(self, attrs):
        start = attrs.get('start_time', getattr(self.instance, 'start_time', None))
        end = attrs.get('end_time', getattr(self.instance, 'end_time', None))
        if start and end and start >= end:
            raise serializers.ValidationError('start_time must be before end_time.')
        course = attrs.get('course', getattr(self.instance, 'course', None))
        codes = attrs.get('course_codes', getattr(self.instance, 'course_codes', []) or [])
        if not codes and not course:
            # Allow slot_code as fallback so cross-listed/custom seminars never fail unnecessarily,
            # or derive from slot_code.
            slot_code = attrs.get('slot_code', getattr(self.instance, 'slot_code', ''))
            if slot_code:
                attrs['course_codes'] = [slot_code.strip().upper()]
        return attrs


class EnrollmentCanonicalSerializer(serializers.ModelSerializer):
    """Canonical Enrollment DTO aligned with courses.CourseRegistration."""
    canonical_type = serializers.SerializerMethodField()
    external_id = serializers.CharField(read_only=True)
    person_id = serializers.UUIDField(source='student.id', read_only=True)
    student_code = serializers.CharField(source='student.student_id', read_only=True)
    student_name = serializers.CharField(source='student.full_name', read_only=True)
    student_external_id = serializers.CharField(source='student.external_id', read_only=True)
    course_id = serializers.UUIDField(source='course.id', read_only=True)
    course_code = serializers.CharField(source='course.course_code', read_only=True)
    course_title = serializers.CharField(source='course.course_title', read_only=True)
    section_slot_id = serializers.UUIDField(source='section_slot.id', read_only=True, allow_null=True)
    section_slot_code = serializers.CharField(source='section_slot.slot_code', read_only=True, default=None)
    status = serializers.CharField(read_only=True)
    source_system = serializers.SerializerMethodField()

    class Meta:
        model = CourseRegistration
        fields = [
            'id', 'canonical_type', 'external_id',
            'person_id', 'student_code', 'student_name', 'student_external_id',
            'course_id', 'course_code', 'course_title',
            'section_slot_id', 'section_slot_code',
            'semester', 'academic_year', 'status', 'source_system',
            'registered_at',
        ]
        read_only_fields = fields

    def get_canonical_type(self, obj):
        return 'Enrollment'

    def get_source_system(self, obj):
        return 'sms' if obj.external_id else 'local'


class CanonicalMappingConfigSerializer(serializers.Serializer):
    """Validates canonical JSON mapping config for SMS connectors."""
    field_mapping = serializers.JSONField(required=False, default=dict)
    max_enrollment_drop_pct = serializers.FloatField(required=False, min_value=0.0, max_value=100.0, default=25.0)

    def validate_field_mapping(self, value):
        try:
            return validate_mapping_config(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))


def _initials(name: str) -> str:
    return ''.join(w[0] for w in (name or '').split() if w)[:8].upper()
