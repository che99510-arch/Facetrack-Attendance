"""
System audit log model
"""
import uuid
from django.db import models
from apps.users.models import User


class SystemAuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='audit_logs')
    action = models.CharField(max_length=200)
    resource_type = models.CharField(max_length=100, blank=True)
    resource_id = models.CharField(max_length=200, blank=True)
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    extra_data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'system_audit_logs'
        indexes = [
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['action']),
            models.Index(fields=['resource_type', 'resource_id']),
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} by {self.user_id} at {self.created_at}'


class AttendanceOverride(models.Model):
    """
    Auditable record of every manual attendance correction (spec §12).
    The original recognition history and PresenceIntervals are NEVER deleted;
    this model records what changed, who changed it, and why.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                              related_name='attendance_overrides')
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='attendance_overrides')
    student = models.ForeignKey(
        'students.Student', on_delete=models.CASCADE,
        related_name='attendance_overrides')
    session = models.ForeignKey(
        'attendance_sessions.AttendanceSession', on_delete=models.CASCADE,
        related_name='attendance_overrides')
    previous_status = models.CharField(max_length=30)
    updated_status = models.CharField(max_length=30)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'attendance_overrides'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['session', 'student']),
            models.Index(fields=['institution', 'created_at']),
        ]

    def __str__(self):
        return (f'Override {self.student_id} in {self.session_id}: '
                f'{self.previous_status}→{self.updated_status}')
