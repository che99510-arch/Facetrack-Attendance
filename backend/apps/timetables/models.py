"""
Timetable model — institution-scoped, drives automatic session creation.
"""
import uuid
from django.db import models
from apps.users.models import User
from apps.institutions.defaults import bootstrap_default_institution


class Timetable(models.Model):
    class DayOfWeek(models.TextChoices):
        MONDAY = 'monday', 'Monday'
        TUESDAY = 'tuesday', 'Tuesday'
        WEDNESDAY = 'wednesday', 'Wednesday'
        THURSDAY = 'thursday', 'Thursday'
        FRIDAY = 'friday', 'Friday'
        SATURDAY = 'saturday', 'Saturday'
        SUNDAY = 'sunday', 'Sunday'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey('institutions.Institution', on_delete=models.CASCADE,
                                    related_name='timetables', db_index=True,
                                    default=bootstrap_default_institution)
    course = models.ForeignKey('courses.Course', on_delete=models.CASCADE,
                               related_name='timetables')
    lecturer = models.ForeignKey(User, on_delete=models.CASCADE,
                                 related_name='timetables',
                                 limit_choices_to={'role': 'lecturer'})
    classroom = models.ForeignKey('attendance_sessions.Classroom', on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name='timetables')
    day_of_week = models.CharField(max_length=10, choices=DayOfWeek.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    semester = models.CharField(max_length=50)
    academic_year = models.CharField(max_length=20)
    external_id = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'timetables'
        ordering = ['day_of_week', 'start_time']
        indexes = [
            models.Index(fields=['institution', 'day_of_week', 'start_time', 'end_time']),
            models.Index(fields=['lecturer', 'is_active']),
            models.Index(fields=['course', 'is_active']),
        ]

    def __str__(self):
        return (f'{self.course.course_code} — {self.day_of_week} '
                f'{self.start_time}–{self.end_time}')

    def is_currently_active(self):
        from django.utils import timezone
        now = timezone.localtime()
        current_day = now.strftime('%A').lower()
        current_time = now.time()
        return (
            self.is_active and
            self.day_of_week == current_day and
            self.start_time <= current_time <= self.end_time
        )


class SectionSlot(models.Model):
    """
    Flat schedule slot for a course section, supporting cross-listed / shared
    classes across multiple courses or departments without requiring a rigid
    single-course/single-lecturer hierarchy.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='section_slots', db_index=True)
    external_id = models.CharField(max_length=150, blank=True, null=True, db_index=True)
    slot_code = models.CharField(max_length=100, db_index=True)
    title = models.CharField(max_length=255, blank=True, default='')

    # Optional primary course link (cross-listed/shared classes rely on course_codes)
    course = models.ForeignKey(
        'courses.Course', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='section_slots')
    course_codes = models.JSONField(default=list, blank=True)
    shared_course_ids = models.JSONField(default=list, blank=True)
    section_name = models.CharField(max_length=100, blank=True, default='A')

    department = models.ForeignKey(
        'institutions.Department', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='section_slots')
    level = models.ForeignKey(
        'institutions.AcademicLevel', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='section_slots')
    instructor = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='section_slots')
    instructor_name = models.CharField(max_length=200, blank=True, default='')

    classroom = models.ForeignKey(
        'attendance_sessions.Classroom', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='section_slots')
    room_code = models.CharField(max_length=50, blank=True, default='')

    day_of_week = models.CharField(max_length=10, choices=Timetable.DayOfWeek.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    semester = models.CharField(max_length=20)
    academic_year = models.CharField(max_length=20)
    capacity = models.PositiveIntegerField(null=True, blank=True)
    is_cross_listed = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'section_slots'
        ordering = ['day_of_week', 'start_time', 'slot_code']
        indexes = [
            models.Index(fields=['institution', 'day_of_week', 'semester', 'academic_year']),
            models.Index(fields=['institution', 'slot_code']),
        ]

    def save(self, *args, **kwargs):
        codes = []
        if isinstance(self.course_codes, str):
            raw = [c.strip() for c in self.course_codes.split(',')]
        elif isinstance(self.course_codes, (list, tuple)):
            raw = [str(c).strip() for c in self.course_codes]
        else:
            raw = []
        if self.course_id and self.course and self.course.course_code:
            if self.course.course_code not in raw:
                raw.insert(0, self.course.course_code)
        for c in raw:
            if c and c not in codes:
                codes.append(c)
        self.course_codes = codes
        self.is_cross_listed = len(codes) > 1 or bool(self.is_cross_listed and len(codes) > 0)
        super().save(*args, **kwargs)

    def is_currently_active(self):
        from django.utils import timezone
        now = timezone.localtime()
        current_day = now.strftime('%A').lower()
        current_time = now.time()
        return (
            self.is_active and
            self.day_of_week == current_day and
            self.start_time <= current_time <= self.end_time
        )

    def __str__(self):
        codes = '/'.join(self.course_codes) if self.course_codes else self.slot_code
        return f'{self.slot_code} ({codes}) {self.day_of_week} {self.start_time:%H:%M}-{self.end_time:%H:%M}'
