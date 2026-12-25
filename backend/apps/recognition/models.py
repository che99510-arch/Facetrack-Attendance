"""
Recognition log model
"""
import uuid
from django.db import models
from apps.students.models import Student


class RecognitionLog(models.Model):
    class RecognitionStatus(models.TextChoices):
        HIGH_CONFIDENCE = 'high_confidence', 'High Confidence'
        LOW_CONFIDENCE = 'low_confidence', 'Low Confidence'
        UNENROLLED = 'unenrolled', 'Unenrolled / Out-of-Roster'
        UNKNOWN = 'unknown', 'Unknown'
        ERROR = 'error', 'Error'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        'attendance_sessions.AttendanceSession', on_delete=models.CASCADE, related_name='recognition_logs'
    )
    student = models.ForeignKey(
        Student, on_delete=models.SET_NULL, null=True, blank=True, related_name='recognition_logs'
    )
    camera_source = models.ForeignKey(
        'cameras.CameraSource', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='recognition_logs'
    )
    frame_timestamp = models.DateTimeField()
    confidence_score = models.FloatField(default=0.0)
    recognition_status = models.CharField(max_length=20, choices=RecognitionStatus.choices)
    match_tier = models.CharField(max_length=30, blank=True, default='')
    margin_score = models.FloatField(null=True, blank=True)
    second_best_confidence = models.FloatField(null=True, blank=True)
    processing_time_ms = models.PositiveIntegerField(default=0)
    face_location = models.JSONField(null=True, blank=True,
                                      help_text='(top, right, bottom, left) tuple')
    frame_snapshot_path = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'recognition_logs'
        indexes = [
            models.Index(fields=['session', 'created_at']),
            models.Index(fields=['student', 'recognition_status']),
            models.Index(fields=['camera_source', 'created_at']),
        ]

    def __str__(self):
        return f'RecognitionLog {self.id} — {self.recognition_status}'


class UnknownFace(models.Model):
    class ReviewAction(models.TextChoices):
        CONFIRMED = 'confirmed', 'Confirmed unknown (not a registered student)'
        REJECTED = 'rejected', 'False positive / ignored'
        MATCHED = 'matched', 'Matched to a registered student (manual verification)'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        'attendance_sessions.AttendanceSession', on_delete=models.CASCADE, related_name='unknown_faces'
    )
    camera_source = models.ForeignKey(
        'cameras.CameraSource', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='unknown_faces'
    )
    snapshot_path = models.CharField(max_length=500)
    detected_at = models.DateTimeField()
    confidence_score = models.FloatField(default=0.0)
    alert_sent = models.BooleanField(default=False)
    reviewed = models.BooleanField(default=False)
    reviewed_by = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True
    )
    notes = models.TextField(blank=True)
    # ── Stage 2-G: structured review outcome ──────────────────────────────
    review_action = models.CharField(max_length=20, choices=ReviewAction.choices,
                                     blank=True, default='')
    matched_student = models.ForeignKey(
        Student, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='matched_unknown_faces')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'unknown_faces'
        indexes = [models.Index(fields=['session', 'reviewed'])]

    def __str__(self):
        return f'UnknownFace in session {self.session_id} at {self.detected_at}'
