"""
Institution, academic reference data, and institution settings.
"""
import uuid
import secrets
from django.conf import settings
from django.db import models
from django.utils import timezone


class Institution(models.Model):
    class Status(models.TextChoices):
        # ── Stage 3 lifecycle ────────────────────────────────────────────
        INTAKE = 'intake', 'Intake'
        PENDING_APPROVAL = 'pending_approval', 'Pending Approval'
        PROOF_VERIFIED = 'proof_verified', 'Proof Verified'
        APPROVED = 'approved', 'Approved'
        TRIAL_ACTIVE = 'trial_active', 'Trial Active'
        REJECTED = 'rejected', 'Rejected'
        SUSPENDED = 'suspended', 'Suspended'
        EXPIRED = 'expired', 'Expired'
        # ── Legacy values (kept for existing rows / tests) ───────────────
        PENDING_VERIFICATION = 'pending_verification', 'Pending Email Verification'
        TRIAL = 'trial', 'Trial'
        ACTIVE = 'active', 'Active'
        ARCHIVED = 'archived', 'Archived'

    #: Statuses in which an institution may use the platform. TRIAL_ACTIVE is
    #: the Stage 3 name; TRIAL is the pre-Stage-3 name for the same state.
    OPERATIONAL_STATUSES = ('trial_active', 'trial', 'active')
    #: Statuses that mean the institution has never been approved.
    INTAKE_STATUSES = ('intake', 'pending_verification', 'pending_approval',
                       'proof_verified', 'approved')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=32, unique=True,
                            help_text='Short institutional code, e.g. UNIZIK')
    external_id = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=30, choices=Status.choices,
                              default=Status.PENDING_VERIFICATION)
    contact_email = models.EmailField(blank=True)

    # Onboarding / trial
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    onboarding_step = models.CharField(
        max_length=30, default='connection',
        help_text='Last completed onboarding step: connection|sync|enrollment|policy|ready',
    )
    # Email verification
    verification_token = models.CharField(max_length=64, blank=True, editable=False)
    verified_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'institutions'
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.code})'

    def generate_verification_token(self) -> str:
        token = secrets.token_urlsafe(32)
        self.verification_token = token
        self.save(update_fields=['verification_token'])
        return token

    def verify(self):
        """Mark email as verified, start 30-day trial (legacy C3 behaviour)."""
        from datetime import timedelta
        self.status = self.Status.TRIAL
        self.verified_at = timezone.now()
        self.trial_ends_at = timezone.now() + timedelta(days=30)
        self.verification_token = ''
        self.save(update_fields=['status', 'verified_at', 'trial_ends_at',
                                 'verification_token'])

    def verify_email(self):
        """Stage 3: mark the contact email verified. Does NOT start a trial —
        approval and trial activation are separate steps."""
        self.verified_at = timezone.now()
        self.verification_token = ''
        if self.status == self.Status.INTAKE:
            self.status = self.Status.PENDING_APPROVAL
        self.save(update_fields=['verified_at', 'verification_token', 'status'])

    def approve(self):
        """Stage 3: human approval by a platform admin."""
        self.status = self.Status.APPROVED
        self.save(update_fields=['status', 'updated_at'])

    def reject(self, reason=''):
        self.status = self.Status.REJECTED
        self.save(update_fields=['status', 'updated_at'])

    def activate_trial(self, days=30):
        from datetime import timedelta
        self.status = self.Status.TRIAL_ACTIVE
        self.trial_ends_at = timezone.now() + timedelta(days=days)
        self.save(update_fields=['status', 'trial_ends_at', 'updated_at'])

    def suspend(self, reason=''):
        self.status = self.Status.SUSPENDED
        self.save(update_fields=['status', 'updated_at'])

    def expire(self):
        self.status = self.Status.EXPIRED
        self.save(update_fields=['status', 'updated_at'])

    @property
    def is_trial_active(self):
        return (self.status in (self.Status.TRIAL, self.Status.TRIAL_ACTIVE)
                and self.trial_ends_at is not None
                and self.trial_ends_at > timezone.now())

    @property
    def is_operational(self):
        return self.status in self.OPERATIONAL_STATUSES

    @property
    def is_approved(self):
        return self.status in (self.Status.APPROVED, self.Status.TRIAL_ACTIVE,
                               self.Status.ACTIVE, self.Status.TRIAL)

    @property
    def is_locked(self):
        return self.status in (self.Status.REJECTED, self.Status.SUSPENDED,
                               self.Status.EXPIRED, self.Status.ARCHIVED)


class InstitutionSettings(models.Model):
    """Institution-specific operational configuration (spec §6)."""
    institution = models.OneToOneField(Institution, on_delete=models.CASCADE,
                                       related_name='settings')
    # Camera / recognition sampling (spec §9: ~1–2 FPS target)
    frame_sampling_interval_seconds = models.PositiveIntegerField(default=2)
    # Phase 5 — Camera fleet heartbeat TTL thresholds (seconds)
    camera_degraded_ttl_seconds = models.PositiveIntegerField(
        default=45,
        help_text='Seconds since last heartbeat before camera transitions to degraded')
    camera_heartbeat_ttl_seconds = models.PositiveIntegerField(
        default=95,
        help_text='Seconds since last heartbeat before camera transitions to offline')
    camera_connecting_ttl_seconds = models.PositiveIntegerField(
        default=60,
        help_text='Grace window (seconds) after registration/reactivation before transitioning from connecting to offline')
    camera_processing_ttl_seconds = models.PositiveIntegerField(
        default=15,
        help_text='Seconds since last frame submission before camera transitions from processing back to online')
    # Allow the lecturer-browser webcam to submit frames as a demo edge client
    browser_demo_camera_enabled = models.BooleanField(default=True)
    # Days after which temporary enrollment photos and unknown-face snapshots
    # are purged (retention policy, spec §13)
    media_retention_days = models.PositiveIntegerField(default=7)
    # Days after which a face template is considered stale and the student
    # is asked to re-enroll (0 disables automatic re-enrollment reminders)
    reenrollment_period_days = models.PositiveIntegerField(
        default=365,
        help_text='Template age (days) before re-enrollment is requested; 0 disables')
    # ── Phase C7 — data protection configuration ──────────────────────────
    attendance_retention_days = models.PositiveIntegerField(
        default=0,
        help_text='Days to keep attendance records after session date; 0 keeps them')
    student_data_retention_days = models.PositiveIntegerField(
        default=0,
        help_text='Days to keep personal data of inactive students; 0 keeps them')
    dpa_acknowledged = models.BooleanField(default=False)
    dpa_acknowledged_at = models.DateTimeField(null=True, blank=True)
    dpa_acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='dpa_acknowledgements')
    dpa_version = models.CharField(max_length=20, blank=True, default='')
    consent_policy_version = models.CharField(
        max_length=20, blank=True, default='',
        help_text='Consent policy version the institution is currently using')
    # Default values used when a course has no override (policy lives in
    # apps.attendance but inherits these feature flags)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'institution_settings'


class Faculty(models.Model):
    """Academic reference data — synced from the external SMS."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE,
                                    related_name='faculties')
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=32, blank=True)
    external_id = models.CharField(max_length=100, blank=True)

    class Meta:
        db_table = 'faculties'
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['institution', 'name'],
                                    name='uniq_faculty_name_per_institution'),
        ]

    def __str__(self):
        return f'{self.name} ({self.institution.code})'


class Department(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE,
                                    related_name='departments')
    faculty = models.ForeignKey(Faculty, on_delete=models.CASCADE,
                                related_name='departments')
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=32, blank=True)
    external_id = models.CharField(max_length=100, blank=True)

    class Meta:
        db_table = 'departments'
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['institution', 'name'],
                                    name='uniq_department_name_per_institution'),
        ]

    def __str__(self):
        return f'{self.name} — {self.faculty.name}'


class AcademicLevel(models.Model):
    """e.g. 100 Level, 200 Level, Postgraduate Year 1."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE,
                                    related_name='academic_levels')
    name = models.CharField(max_length=50)
    order = models.PositiveSmallIntegerField(default=1)
    external_id = models.CharField(max_length=100, blank=True)

    class Meta:
        db_table = 'academic_levels'
        ordering = ['order', 'name']
        constraints = [
            models.UniqueConstraint(fields=['institution', 'name'],
                                    name='uniq_level_name_per_institution'),
        ]

    def __str__(self):
        return f'{self.institution.code} — {self.name}'


class InstitutionMembership(models.Model):
    """
    Associates a user with an institution under a specific role.
    A user may belong to multiple institutions (e.g. visiting lecturers).
    The authenticated membership is resolved server-side (spec §6 security
    requirement): the frontend never supplies an institution ID for access.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey('users.User', on_delete=models.CASCADE,
                             related_name='institution_memberships')
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE,
                                    related_name='memberships')
    role = models.CharField(max_length=30)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL,
                                   null=True, blank=True,
                                   related_name='members')
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'institution_memberships'
        constraints = [
            models.UniqueConstraint(fields=['user', 'institution'],
                                    name='uniq_membership_user_institution'),
        ]

    def __str__(self):
        return f'{self.user_id} @ {self.institution_id} as {self.role}'


# ---------------------------------------------------------------------------
# Stage 3 — institution application lifecycle, proof of legitimacy,
# invitation-only staff membership, and DPA records
# ---------------------------------------------------------------------------

class InstitutionApplication(models.Model):
    """
    A request to bring an institution onto FaceTrack (Track A).

    Lifecycle: INTAKE → PENDING_APPROVAL → PROOF_VERIFIED → APPROVED →
    TRIAL_ACTIVE, with REJECTED / SUSPENDED / EXPIRED terminal or paused states
    mirrored on ``Institution.status``.

    An application is created together with a placeholder Institution row so
    the applicant's school-admin account has a tenant from the start, but the
    institution stays non-operational until a platform admin approves it.
    """
    class ProofMethod(models.TextChoices):
        EMAIL_DOMAIN = 'email_domain', 'Institutional Email Domain'
        REFERRAL_CODE = 'referral_code', 'Referral / Invitation Code'
        MANUAL = 'manual', 'Manual Review'

    class Status(models.TextChoices):
        SUBMITTED = 'submitted', 'Submitted'
        PENDING_APPROVAL = 'pending_approval', 'Pending Approval'
        PROOF_VERIFIED = 'proof_verified', 'Proof Verified'
        APPROVED = 'approved', 'Approved'
        TRIAL_ACTIVE = 'trial_active', 'Trial Active'
        REJECTED = 'rejected', 'Rejected'
        SUSPENDED = 'suspended', 'Suspended'
        EXPIRED = 'expired', 'Expired'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.OneToOneField(
        Institution, on_delete=models.CASCADE, related_name='application')
    applicant = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='institution_applications')
    applicant_email = models.EmailField()
    applicant_name = models.CharField(max_length=200, blank=True)
    institution_type = models.CharField(max_length=50, blank=True, default='')
    country = models.CharField(max_length=100, blank=True, default='')
    notes = models.TextField(blank=True, default='')

    status = models.CharField(max_length=30, choices=Status.choices,
                              default=Status.SUBMITTED)

    # Proof of legitimacy
    proof_method = models.CharField(max_length=20, choices=ProofMethod.choices,
                                    blank=True, default='')
    email_domain = models.CharField(max_length=100, blank=True, default='')
    email_domain_verified = models.BooleanField(default=False)
    referral_code_used = models.CharField(max_length=64, blank=True, default='')
    proof_verified_at = models.DateTimeField(null=True, blank=True)

    # Human review
    reviewed_by = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reviewed_institution_applications')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True, default='')
    trial_ends_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'institution_applications'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f'Application {self.institution.code} ({self.status})'


class ProofCode(models.Model):
    """
    A single-use, expiring referral / invite code that can verify an applicant's
    legitimacy OR directly activate an institution into TRIAL_ACTIVE / ACTIVE.

    Only the SHA-256 hash of the code is stored; the raw code is shown once to
    the platform admin who created it and sent to the intended recipient.
    """
    class ActivationTarget(models.TextChoices):
        TRIAL = 'trial_active', 'Trial (30 days)'
        ACTIVE = 'active', 'Active'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code_hash = models.CharField(max_length=64, unique=True, db_index=True)
    label = models.CharField(max_length=200, blank=True, default='')
    institution_hint = models.CharField(
        max_length=200, blank=True, default='',
        help_text='Optional expected institution name the code was issued for')
    activation_target = models.CharField(
        max_length=20,
        choices=ActivationTarget.choices,
        default=ActivationTarget.TRIAL,
        help_text='Institution status granted when this single-use invite code activates onboarding.',
    )
    expires_at = models.DateTimeField()
    max_uses = models.PositiveSmallIntegerField(default=1)
    uses = models.PositiveSmallIntegerField(default=0)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='created_proof_codes')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'proof_codes'
        ordering = ['-created_at']

    def __str__(self):
        return f'ProofCode({self.label or self.code_hash[:8]}, uses {self.uses}/{self.max_uses})'

    @property
    def is_valid(self):
        return (self.revoked_at is None
                and self.uses < self.max_uses
                and self.expires_at > timezone.now())

    @property
    def is_single_use_available(self):
        """True when this hashed invite code is unused, single-use, unrevoked, and unexpired."""
        return (self.revoked_at is None
                and self.max_uses == 1
                and self.uses == 0
                and self.expires_at > timezone.now())

    def consume(self):
        """Consume one use of this invite code."""
        self.uses += 1
        self.save(update_fields=['uses'])


class Invitation(models.Model):
    """
    Invitation-only staff membership (Track B).

    A school admin invites a staff member to a specific institution with a
    specific role. The invitation is single-use, expiring and revocable. The
    role is validated server-side against the inviter's authority; the
    invitation is scoped to the inviter's institution (never trusted from the
    request body).
    """
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        REVOKED = 'revoked', 'Revoked'
        EXPIRED = 'expired', 'Expired'

    #: Roles that may be granted through an invitation. Platform super_admin
    #: can never be granted by invitation.
    INVITABLE_ROLES = (
        'school_admin', 'department_admin', 'lecturer',
        'attendance_officer', 'technical_operator',
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(
        Institution, on_delete=models.CASCADE, related_name='invitations')
    email = models.EmailField()
    role = models.CharField(max_length=30)
    department = models.ForeignKey(
        Department, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='invitations')
    invited_by = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='sent_invitations')
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices,
                              default=Status.PENDING)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='accepted_invitations')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'institution_invitations'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['institution', 'status']),
            models.Index(fields=['email', 'status']),
        ]

    def __str__(self):
        return f'Invitation({self.email} → {self.role} @ {self.institution_id})'

    @property
    def is_valid(self):
        return (self.status == self.Status.PENDING
                and self.expires_at > timezone.now())


class DPARecord(models.Model):
    """
    Data Processing Agreement acceptance record for an institution (Stage 3).

    A new row is written each time an institution accepts a DPA version, so the
    full acceptance history is preserved (who, when, from where, which version).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(
        Institution, on_delete=models.CASCADE, related_name='dpa_records')
    version = models.CharField(max_length=20)
    accepted_by = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='dpa_records')
    accepted_by_email = models.EmailField(blank=True, default='')
    accepted_at = models.DateTimeField(default=timezone.now)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = 'dpa_records'
        ordering = ['-accepted_at']

    def __str__(self):
        return f'DPA {self.version} @ {self.institution_id}'
