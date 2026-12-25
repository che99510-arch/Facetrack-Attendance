"""
Attendance domain models — interval-based presence tracking (spec §11).

Architecture:
  AttendancePolicy       — configurable rules per institution / course override
  AttendanceObservation  — every accepted recognition event (immutable log)
  PresenceInterval       — derived open/closed attendance windows
  AttendanceRecord       — per-student per-session summary (recomputed on finalize)
  AttendanceOverride     — auditable manual corrections (never overwrites history)

Status vocabulary (spec §11):
  PRESENT, LATE, ABSENT, LEFT_EARLY, PENDING_VERIFICATION
"""
import uuid
from django.db import models
from django.conf import settings


# ---------------------------------------------------------------------------
# Attendance Policy
# ---------------------------------------------------------------------------

class AttendancePolicy(models.Model):
    """
    Configurable attendance rules.  One default per institution, optional
    per-course overrides (spec §11 — do not hardcode values).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(
        'institutions.Institution', on_delete=models.CASCADE,
        related_name='attendance_policies')
    # Optional: if set, this policy overrides the institution default for one course
    course = models.ForeignKey(
        'courses.Course', on_delete=models.CASCADE,
        null=True, blank=True, related_name='attendance_policy')
    name = models.CharField(max_length=100, default='Default Policy')

    # ── Arrival windows ────────────────────────────────────────────────────
    # Minutes after session start within which a student is still PRESENT
    grace_period_minutes = models.PositiveIntegerField(default=10)
    # Minutes after session start beyond which a student is LATE
    late_threshold_minutes = models.PositiveIntegerField(default=15)
    # Minutes before session end before which a student who leaves is LEFT_EARLY
    early_departure_minutes = models.PositiveIntegerField(default=10)

    # ── Interval gap ───────────────────────────────────────────────────────
    # Seconds of undetected absence that closes the current interval
    absence_gap_seconds = models.PositiveIntegerField(default=120)

    # ── Presence ratio ─────────────────────────────────────────────────────
    # Minimum fraction of session duration to be counted PRESENT (0–1)
    min_presence_ratio = models.FloatField(default=0.75)

    # ── Exam eligibility ───────────────────────────────────────────────────
    # Minimum cumulative attendance % across all sessions for exam eligibility
    min_eligibility_percent = models.FloatField(default=75.0)

    # ── Recognition confidence thresholds ──────────────────────────────────
    # InsightFace ArcFace cosine similarity (0–1):
    #   ≥ 0.50 auto-accept  |  ≥ 0.35 verification queue  |  < 0.35 unknown
    high_confidence_threshold = models.FloatField(default=0.50)
    low_confidence_threshold = models.FloatField(default=0.35)
    # Minimum top-1 vs top-2 cosine margin required for confident auto-accept
    match_margin_threshold = models.FloatField(
        default=0.05,
        help_text='Minimum cosine margin between top-1 and top-2 candidates to prevent ambiguous matches',
    )
    # Suppress duplicate recognition observations within this window (seconds)
    dedup_window_seconds = models.PositiveIntegerField(
        default=15,
        help_text='Suppress duplicate observations/alerts for the same student within this window',
    )
    # Tier 2 institution-wide check: flag matched students outside the frozen session roster
    flag_unenrolled_matches = models.BooleanField(
        default=True,
        help_text='Check institution embeddings when Tier-1 frozen roster misses and flag out-of-roster matches',
    )

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_policies'
        constraints = [
            models.UniqueConstraint(
                fields=['institution'],
                condition=models.Q(course__isnull=True),
                name='uniq_default_policy_per_institution'),
            models.UniqueConstraint(
                fields=['institution', 'course'],
                condition=models.Q(course__isnull=False),
                name='uniq_course_policy_per_institution'),
        ]

    def __str__(self):
        if self.course_id:
            return f'Policy: {self.institution_id}/{self.course_id}'
        return f'Default policy: {self.institution_id}'

    @classmethod
    def for_session(cls, session):
        """Return the most specific policy for a session's course/institution."""
        # Course-level override wins
        try:
            return cls.objects.get(
                institution=session.institution,
                course=session.course,
                is_active=True)
        except cls.DoesNotExist:
            pass
        # Institution default
        try:
            return cls.objects.get(
                institution=session.institution,
                course__isnull=True,
                is_active=True)
        except cls.DoesNotExist:
            pass
        # Fallback: in-memory object with factory defaults
        return cls(institution=session.institution)


# ---------------------------------------------------------------------------
# Attendance Observation (immutable recognition event log)
# ---------------------------------------------------------------------------

class AttendanceObservation(models.Model):
    """
    Every accepted recognition event during a session (spec §11).
    Records are never deleted or mutated; they are the raw evidence base.
    """
    class Source(models.TextChoices):
        AUTO_HIGH = 'auto_high', 'Auto (High Confidence)'
        AUTO_LOW = 'auto_low', 'Auto (Low Confidence — pending verification)'
        MANUAL = 'manual', 'Manual Entry'
        CAMERA_EDGE = 'camera_edge', 'Camera Edge Device'
        BROWSER_DEMO = 'browser_demo', 'Browser Demo Client'

    class VerificationState(models.TextChoices):
        UNVERIFIED = 'unverified', 'Unverified'
        ACCEPTED = 'accepted', 'Accepted'
        REJECTED = 'rejected', 'Rejected'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        'attendance_sessions.AttendanceSession', on_delete=models.CASCADE,
        related_name='observations')
    student = models.ForeignKey(
        'students.Student', on_delete=models.CASCADE,
        related_name='observations')
    observed_at = models.DateTimeField(db_index=True)
    confidence_score = models.FloatField(default=0.0)
    source = models.CharField(max_length=20, choices=Source.choices,
                              default=Source.AUTO_HIGH)
    verification_state = models.CharField(
        max_length=20, choices=VerificationState.choices,
        default=VerificationState.UNVERIFIED)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='verified_observations')
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'attendance_observations'
        ordering = ['observed_at']
        indexes = [
            models.Index(fields=['session', 'student', 'observed_at']),
            models.Index(fields=['session', 'verification_state']),
        ]

    def __str__(self):
        return (f'Obs {self.student_id} @ '
                f'{self.observed_at:%H:%M:%S} ({self.source})')


# ---------------------------------------------------------------------------
# Presence Interval
# ---------------------------------------------------------------------------

class PresenceInterval(models.Model):
    """
    A continuous window of verified presence for one student in one session
    (spec §11 interval-based calculation).

    Opened on first observation, extended on each subsequent observation
    within absence_gap_seconds, closed when the gap expires or the session ends.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        'attendance_sessions.AttendanceSession', on_delete=models.CASCADE,
        related_name='presence_intervals')
    student = models.ForeignKey(
        'students.Student', on_delete=models.CASCADE,
        related_name='presence_intervals')
    arrived_at = models.DateTimeField()
    last_seen_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    is_open = models.BooleanField(default=True)
    # Verification state of the interval as a whole (may differ from individual
    # observations if the lecturer manually intervenes)
    verification_state = models.CharField(
        max_length=20,
        choices=AttendanceObservation.VerificationState.choices,
        default=AttendanceObservation.VerificationState.UNVERIFIED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'presence_intervals'
        ordering = ['arrived_at']
        indexes = [
            models.Index(fields=['session', 'student']),
            models.Index(fields=['is_open']),
        ]

    def duration_seconds(self) -> float:
        """Duration of this interval in seconds."""
        end = self.closed_at or self.last_seen_at
        return max(0.0, (end - self.arrived_at).total_seconds())

    def __str__(self):
        return (f'Interval {self.student_id}: '
                f'{self.arrived_at:%H:%M}–'
                f'{(self.closed_at or self.last_seen_at):%H:%M}')


# ---------------------------------------------------------------------------
# Attendance Record (computed summary)
# ---------------------------------------------------------------------------

class AttendanceRecord(models.Model):
    """
    Per-student, per-session attendance summary computed by the
    FinalizationService from PresenceIntervals + AttendancePolicy.
    Recomputed on every finalization; not updated incrementally.
    """
    class Status(models.TextChoices):
        PRESENT = 'present', 'Present'
        LATE = 'late', 'Late'
        ABSENT = 'absent', 'Absent'
        LEFT_EARLY = 'left_early', 'Left Early'
        PENDING_VERIFICATION = 'pending_verification', 'Pending Verification'

    class RecognitionMethod(models.TextChoices):
        AUTO_HIGH_CONFIDENCE = 'auto_high_confidence', 'Auto (High Confidence)'
        LECTURER_VERIFIED = 'lecturer_verified', 'Lecturer Verified'
        MANUAL = 'manual', 'Manual Entry'
        MIXED = 'mixed', 'Mixed Sources'

    class SyncStatus(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SYNCHRONIZED = 'synchronized', 'Synchronized'
        SYNC_FAILED = 'sync_failed', 'Sync Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        'attendance_sessions.AttendanceSession', on_delete=models.CASCADE,
        related_name='attendance_records')
    student = models.ForeignKey(
        'students.Student', on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='attendance_records')
    course = models.ForeignKey(
        'courses.Course', on_delete=models.CASCADE,
        related_name='attendance_records')

    # ── Anonymized historical totals preservation (Phase 6 compliance) ────
    is_anonymized = models.BooleanField(
        default=False,
        help_text='True when student biometrics/PII were erased while keeping anonymized historical totals')
    anonymized_label = models.CharField(
        max_length=64, blank=True, default='',
        help_text='Non-identifying label retained after biometric erasure (e.g. ANON-1a2b3c4d)')

    # ── Computed attendance facts ──────────────────────────────────────────
    status = models.CharField(max_length=30, choices=Status.choices,
                              default=Status.ABSENT)
    attended_seconds = models.FloatField(default=0.0,
        help_text='Total verified presence duration within session bounds')
    eligible_seconds = models.FloatField(default=0.0,
        help_text='Session duration used as the denominator')
    attendance_percentage = models.FloatField(default=0.0)
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    recognition_method = models.CharField(
        max_length=30, choices=RecognitionMethod.choices,
        default=RecognitionMethod.AUTO_HIGH_CONFIDENCE)

    # ── Synchronization ────────────────────────────────────────────────────
    sync_status = models.CharField(max_length=20, choices=SyncStatus.choices,
                                   default=SyncStatus.PENDING)
    synchronized_at = models.DateTimeField(null=True, blank=True)
    sync_reference_id = models.CharField(max_length=200, blank=True)

    # ── Override tracking ──────────────────────────────────────────────────
    # Whether the status was manually overridden (original preserved in
    # AttendanceOverride audit log — see apps.audit)
    is_overridden = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_records'
        constraints = [
            models.UniqueConstraint(fields=['session', 'student'],
                                    name='uniq_record_per_student_session'),
        ]
        indexes = [
            models.Index(fields=['session', 'status']),
            models.Index(fields=['student', 'course']),
            models.Index(fields=['sync_status']),
        ]

    def __str__(self):
        label = (self.student.student_id if self.student_id
                 else (self.anonymized_label or 'ANONYMIZED'))
        return f'{label} — {self.course.course_code} ({self.status})'
