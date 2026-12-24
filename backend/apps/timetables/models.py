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
