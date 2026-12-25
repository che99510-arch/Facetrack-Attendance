"""
Classroom and AttendanceSession models — institution-scoped (spec §6/§5-D).

Session lifecycle: SCHEDULED → ACTIVE → CLOSED → FINALIZED
(with PAUSED and CANCELLED side states). FINALIZED locks attendance results
and triggers synchronization back to the external SMS.
"""
import uuid
from django.db import models
from apps.users.models import User
from apps.institutions.defaults import bootstrap_default_institution


class Classroom(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey('institutions.Institution', on_delete=models.CASCADE,
                                    related_name='classrooms', db_index=True,
                                    default=bootstrap_default_institution)
    code = models.CharField(max_length=50)
    name = models.CharField(max_length=200, blank=True)
    capacity = models.PositiveIntegerField(default=0)
    building = models.CharField(max_length=120, blank=True, default='')
    floor = models.CharField(max_length=60, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    external_id = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'classrooms'
        ordering = ['code']
        constraints = [
            models.UniqueConstraint(fields=['institution', 'code'],
                                    name='uniq_classroom_code_per_institution'),
        ]

    def __str__(self):
        return f'{self.institution_id} — {self.code}'


class AttendanceSession(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = 'scheduled', 'Scheduled'
        ACTIVE = 'active', 'Active'
        PAUSED = 'paused', 'Paused'
        CLOSED = 'closed', 'Closed'
        FINALIZED = 'finalized', 'Finalized'
        CANCELLED = 'cancelled', 'Cancelled'

    class TriggerType(models.TextChoices):
        AUTOMATIC = 'automatic', 'Automatic'
        MANUAL = 'manual', 'Manual'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey('institutions.Institution', on_delete=models.CASCADE,
                                    related_name='attendance_sessions', db_index=True,
                                    default=bootstrap_default_institution)
    timetable = models.ForeignKey('timetables.Timetable', on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name='sessions')
    course = models.ForeignKey('courses.Course', on_delete=models.CASCADE,
                               related_name='sessions')
    lecturer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sessions',
                                  limit_choices_to={'role': 'lecturer'})
    classroom = models.ForeignKey(Classroom, on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name='sessions')
    camera_source = models.ForeignKey('cameras.CameraSource', on_delete=models.SET_NULL,
                                      null=True, blank=True)
    session_date = models.DateField()
    start_time = models.DateTimeField()
    end_time = models.DateTimeField(null=True, blank=True)
    scheduled_end_time = models.DateTimeField(null=True, blank=True,
                                             help_text='Planned end from the timetable')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SCHEDULED)
    trigger_type = models.CharField(max_length=20, choices=TriggerType.choices,
                                    default=TriggerType.AUTOMATIC)
    total_registered = models.PositiveIntegerField(default=0)
    # Legacy counters — superseded by interval-based computation in M3
    total_recognized = models.PositiveIntegerField(default=0)
    total_approved = models.PositiveIntegerField(default=0)
    extension_count = models.PositiveIntegerField(default=0,
                                                  help_text='Number of approved end-time extensions')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_sessions'
        ordering = ['-start_time']
        indexes = [
            models.Index(fields=['institution', 'course', 'session_date']),
            models.Index(fields=['lecturer', 'status']),
            models.Index(fields=['status', 'session_date']),
            models.Index(fields=['classroom']),
        ]

    def __str__(self):
        return f'{self.course.course_code} — {self.session_date} ({self.status})'

    @property
    def attendance_rate(self):
        from apps.attendance.models import AttendanceRecord
        finalized = AttendanceRecord.objects.filter(
            session=self,
            status__in=['present', 'late']).count()
        if self.total_registered == 0:
            return 0
        return round((finalized / self.total_registered) * 100, 1)


class SessionRosterSnapshot(models.Model):
    """
    Immutable roster snapshot frozen when a session is created or started.

    Protects historical attendance and finalization from retroactive drift
    when subsequent SMS syncs add, rename, or drop enrollments.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        AttendanceSession, on_delete=models.CASCADE,
        related_name='roster_snapshots', db_index=True)
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='session_roster_snapshots', db_index=True)
    student = models.ForeignKey(
        'students.Student', on_delete=models.CASCADE,
        related_name='session_roster_snapshots', db_index=True)
    student_code = models.CharField(max_length=100)
    student_name = models.CharField(max_length=255)
    course_code = models.CharField(max_length=50, blank=True, default='')
    external_student_id = models.CharField(max_length=150, blank=True, default='')
    section_slot_code = models.CharField(max_length=100, blank=True, default='')
    snapshot_version = models.PositiveIntegerField(default=1)
    frozen_at = models.DateTimeField(db_index=True)
    is_enrolled_at_freeze = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'session_roster_snapshots'
        ordering = ['student_code']
        constraints = [
            models.UniqueConstraint(
                fields=['session', 'student'],
                name='uniq_session_roster_snapshot_student'),
        ]
        indexes = [
            models.Index(fields=['session', 'student_code']),
            models.Index(fields=['institution', 'frozen_at']),
        ]

    def __str__(self):
        return f'Snapshot {self.student_code} @ {self.session_id}'
