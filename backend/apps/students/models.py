"""
Student and StudentPhoto models — institution-scoped (spec §6)

External identifiers are kept alongside local ones; the external SMS is the
authoritative source of academic data.
"""
import uuid
from django.db import models
from django.conf import settings
from apps.institutions.defaults import bootstrap_default_institution


def student_photo_path(instance, filename):
    ext = filename.split('.')[-1]
    return f'tmp/enrollment/{instance.student_id}/{uuid.uuid4()}.{ext}'


class Student(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='students', db_index=True,
        default=bootstrap_default_institution)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                null=True, blank=True, related_name='student_profile')
    student_id = models.CharField(max_length=50,
                                  help_text='Matric/registration number, unique per institution')
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    department = models.ForeignKey('institutions.Department', on_delete=models.PROTECT,
                                   null=True, blank=True, related_name='students')
    level = models.ForeignKey('institutions.AcademicLevel', on_delete=models.SET_NULL,
                              null=True, blank=True, related_name='students')
    external_id = models.CharField(max_length=100, blank=True,
                                   help_text='External SMS student identifier')
    embedding_trained = models.BooleanField(default=False)
    embedding_updated_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'students'
        ordering = ['student_id']
        constraints = [
            models.UniqueConstraint(fields=['institution', 'student_id'],
                                    name='uniq_student_id_per_institution'),
            models.UniqueConstraint(fields=['institution', 'external_id'],
                                    condition=~models.Q(external_id=''),
                                    name='uniq_student_external_id_per_institution'),
        ]
        indexes = [
            models.Index(fields=['institution', 'is_active']),
            models.Index(fields=['embedding_trained']),
            models.Index(fields=['department']),
        ]

    def __str__(self):
        return f'{self.student_id} — {self.full_name}'

    @property
    def full_name(self):
        return f'{self.first_name} {self.last_name}'


class StudentPhoto(models.Model):
    """
    Temporary enrollment input photo. Raw photos are NOT retained by default
    (spec §13); they are purged by the retention task after embeddings are
    generated.
    """
    class PhotoSource(models.TextChoices):
        SCHOOL_SYSTEM = 'school_system', 'School System'
        MANUAL_UPLOAD = 'manual_upload', 'Manual Upload'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='photos')
    photo = models.ImageField(upload_to=student_photo_path)
    photo_source = models.CharField(max_length=20, choices=PhotoSource.choices,
                                    default=PhotoSource.MANUAL_UPLOAD)
    is_primary = models.BooleanField(default=False)
    quality_score = models.FloatField(null=True, blank=True,
                                      help_text='Face quality score 0.0–1.0')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'student_photos'
        indexes = [models.Index(fields=['student', 'is_primary'])]

    def __str__(self):
        return f'Photo for {self.student.student_id}'
