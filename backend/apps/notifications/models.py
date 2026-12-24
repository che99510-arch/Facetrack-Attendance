"""
Notification model
"""
import uuid
from django.db import models
from apps.users.models import User


class Notification(models.Model):
    class NotificationType(models.TextChoices):
        # Lecturer notifications
        SESSION_OPENED = 'session_opened', 'Session Opened'
        UNKNOWN_FACE = 'unknown_face', 'Unknown Face Alert'
        PENDING_APPROVAL = 'pending_approval', 'Pending Approval'
        RECOGNITION_ISSUE = 'recognition_issue', 'Recognition Issue'
        # Student notifications
        ATTENDANCE_APPROVED = 'attendance_approved', 'Attendance Approved'
        ATTENDANCE_REJECTED = 'attendance_rejected', 'Attendance Rejected'
        # Admin notifications
        SYSTEM_FAILURE = 'system_failure', 'System Failure'
        QUEUE_FAILURE = 'queue_failure', 'Queue Failure'
        SYNC_FAILURE = 'sync_failure', 'Sync Failure'
        RECOGNITION_ANOMALY = 'recognition_anomaly', 'Recognition Anomaly'
        # Eligibility
        ELIGIBILITY_WARNING = 'eligibility_warning', 'Eligibility Warning'
        # Biometric enrollment / re-enrollment (Phase C5)
        BIOMETRIC_ENROLLMENT = 'biometric_enrollment', 'Biometric Enrollment'
        REENROLLMENT_REQUIRED = 'reenrollment_required', 'Re-enrollment Required'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=50, choices=NotificationType.choices)
    title = models.CharField(max_length=200)
    message = models.TextField()
    data = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'notifications'
        indexes = [
            models.Index(fields=['recipient', 'is_read']),
            models.Index(fields=['recipient', 'created_at']),
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.notification_type} → {self.recipient.email}'
