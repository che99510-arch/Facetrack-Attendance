"""
Course and CourseRegistration models — institution-scoped.
"""
import uuid
from django.db import models
from apps.institutions.defaults import bootstrap_default_institution


class Course(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey('institutions.Institution', on_delete=models.CASCADE,
                                    related_name='courses', db_index=True,
                                    default=bootstrap_default_institution)
    course_code = models.CharField(max_length=20)
    course_title = models.CharField(max_length=200)
    department = models.ForeignKey('institutions.Department', on_delete=models.PROTECT,
                                  null=True, blank=True, related_name='courses')
    level = models.ForeignKey('institutions.AcademicLevel', on_delete=models.SET_NULL,
                              null=True, blank=True, related_name='courses')
    credits = models.PositiveIntegerField(default=3)
    external_id = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'courses'
        ordering = ['course_code']
        constraints = [
            models.UniqueConstraint(fields=['institution', 'course_code'],
                                    name='uniq_course_code_per_institution'),
            models.UniqueConstraint(fields=['institution', 'external_id'],
                                    condition=~models.Q(external_id=''),
                                    name='uniq_course_external_id_per_institution'),
        ]
        indexes = [
            models.Index(fields=['institution', 'is_active']),
            models.Index(fields=['department']),
        ]

    def __str__(self):
        return f'{self.course_code} — {self.course_title}'


class CourseRegistration(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey('institutions.Institution', on_delete=models.CASCADE,
                                    related_name='course_registrations', db_index=True,
                                    default=bootstrap_default_institution)
    student = models.ForeignKey('students.Student', on_delete=models.CASCADE,
                                related_name='registrations')
    course = models.ForeignKey(Course, on_delete=models.CASCADE,
                               related_name='registrations')
    semester = models.CharField(max_length=50)
    academic_year = models.CharField(max_length=20)
    external_id = models.CharField(max_length=100, blank=True)
    section_slot = models.ForeignKey(
        'timetables.SectionSlot', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='course_registrations')
    status = models.CharField(max_length=20, default='enrolled')
    metadata = models.JSONField(default=dict, blank=True)
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'course_registrations'
        ordering = ['academic_year', 'semester', 'student__student_id']
        constraints = [
            models.UniqueConstraint(fields=['student', 'course', 'semester', 'academic_year'],
                                    name='uniq_registration_per_term'),
        ]
        indexes = [
            models.Index(fields=['course', 'semester', 'academic_year']),
            models.Index(fields=['institution', 'academic_year']),
        ]

    def __str__(self):
        return f'{self.student.student_id} → {self.course.course_code} ({self.semester})'
