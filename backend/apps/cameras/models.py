"""
Camera Source model — institution-scoped, authenticated edge devices (spec §10).

Cameras (or the computer/edge device driving them) authenticate to FaceTrack
with a camera API token when submitting recognition observations. Cameras do
not run recognition themselves; the edge client processes frames and submits
observations, or (demo mode) the lecturer browser submits frames directly.
"""
import uuid
import secrets
import hashlib
from django.db import models
from django.utils import timezone
from apps.institutions.defaults import bootstrap_default_institution


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


class CameraSource(models.Model):
    class SourceType(models.TextChoices):
        WEBCAM = 'webcam', 'USB/Laptop Webcam'
        MOBILE_STREAM = 'mobile_stream', 'Mobile Stream'
        IP_CAMERA = 'ip_camera', 'IP Camera (RTSP)'
        EDGE_DEVICE = 'edge_device', 'Edge Processing Device'

    class HealthStatus(models.TextChoices):
        UNKNOWN = 'unknown', 'Unknown'
        CONNECTING = 'connecting', 'Connecting'
        ONLINE = 'online', 'Online'
        PROCESSING = 'processing', 'Processing'
        DEGRADED = 'degraded', 'Degraded / Error'
        ERROR = 'error', 'Error'
        OFFLINE = 'offline', 'Offline'

    DEFAULT_TTL_CONFIG = {
        'degraded_ttl_seconds': 45,
        'offline_ttl_seconds': 95,
        'connecting_ttl_seconds': 60,
        'processing_ttl_seconds': 15,
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey('institutions.Institution', on_delete=models.CASCADE,
                                    related_name='cameras', db_index=True,
                                    default=bootstrap_default_institution)
    name = models.CharField(max_length=100)
    source_type = models.CharField(max_length=20, choices=SourceType.choices,
                                   default=SourceType.WEBCAM)
    # For webcam: device index (e.g. "0"); streams: RTSP/HTTP URL
    connection_string = models.CharField(max_length=500, blank=True)
    classroom = models.ForeignKey('attendance_sessions.Classroom', on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name='cameras')
    # Multi-camera classroom mapping & deduplication notes (Phase 5)
    dedup_priority = models.PositiveSmallIntegerField(
        default=1,
        help_text='Relative priority among cameras mapped to the same classroom (1 = primary)')
    dedup_notes = models.TextField(
        blank=True, default='',
        help_text='Operator notes on field-of-view overlap and cross-camera deduplication for this room')
    # Token authentication for edge submission (only hashes are stored)
    api_key_hash = models.CharField(max_length=64, blank=True, editable=False)
    api_key_hint = models.CharField(max_length=12, blank=True,
                                    help_text='Last characters of the primary issued token')
    api_key_issued_at = models.DateTimeField(null=True, blank=True)
    # Dual-key grace rotation (keeps active live sessions running during rotation)
    previous_api_key_hash = models.CharField(max_length=64, blank=True, editable=False)
    previous_api_key_hint = models.CharField(max_length=12, blank=True)
    previous_api_key_expires_at = models.DateTimeField(null=True, blank=True)
    key_rotated_at = models.DateTimeField(null=True, blank=True)
    key_generation = models.PositiveIntegerField(default=1)
    grace_period_seconds = models.PositiveIntegerField(default=300)

    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    health_status = models.CharField(max_length=16, choices=HealthStatus.choices,
                                     default=HealthStatus.UNKNOWN)
    reported_status = models.CharField(max_length=20, blank=True, default='')
    last_heartbeat_at = models.DateTimeField(null=True, blank=True)
    last_frame_at = models.DateTimeField(null=True, blank=True)
    frames_submitted_count = models.PositiveIntegerField(default=0)
    frames_error_count = models.PositiveIntegerField(default=0)
    consecutive_errors = models.PositiveIntegerField(default=0)
    # Edge-agent telemetry reported with each heartbeat
    frames_per_minute = models.PositiveIntegerField(default=0)
    agent_version = models.CharField(max_length=32, blank=True, default='')
    last_error_message = models.CharField(max_length=300, blank=True, default='')
    last_error_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'camera_sources'
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['institution', 'name'],
                                    name='uniq_camera_name_per_institution'),
        ]

    def __str__(self):
        return f'{self.name} ({self.source_type})'

    def get_ttl_config(self) -> dict:
        """Resolve institution-configured heartbeat & state TTL thresholds."""
        defaults = dict(self.DEFAULT_TTL_CONFIG)
        try:
            inst_settings = getattr(self.institution, 'settings', None)
            if inst_settings is not None:
                defaults['degraded_ttl_seconds'] = int(
                    getattr(inst_settings, 'camera_degraded_ttl_seconds', 45) or 45
                )
                defaults['offline_ttl_seconds'] = int(
                    getattr(inst_settings, 'camera_heartbeat_ttl_seconds', 95) or 95
                )
                defaults['connecting_ttl_seconds'] = int(
                    getattr(inst_settings, 'camera_connecting_ttl_seconds', 60) or 60
                )
                defaults['processing_ttl_seconds'] = int(
                    getattr(inst_settings, 'camera_processing_ttl_seconds', 15) or 15
                )
        except Exception:
            pass
        # Ensure coherent ordering even if custom values are set
        defaults['offline_ttl_seconds'] = max(
            defaults['offline_ttl_seconds'], defaults['degraded_ttl_seconds'] + 1
        )
        return defaults

    def has_active_grace_key(self, now=None) -> bool:
        """True when a previous API key is still accepted within its grace window."""
        if not self.previous_api_key_hash or not self.previous_api_key_expires_at:
            return False
        ref = now or timezone.now()
        return self.previous_api_key_expires_at > ref

    def issue_api_key(self) -> str:
        """Generate a new primary camera token (immediate replacement).
        Returns the plaintext once; only the SHA-256 hash is persisted."""
        now = timezone.now()
        token = f'ftcam_{secrets.token_urlsafe(32)}'
        had_key = bool(self.api_key_hash)
        self.api_key_hash = _hash_token(token)
        self.api_key_hint = token[-6:]
        self.api_key_issued_at = now
        self.previous_api_key_hash = ''
        self.previous_api_key_hint = ''
        self.previous_api_key_expires_at = None
        if had_key:
            self.key_generation = (self.key_generation or 1) + 1
            self.key_rotated_at = now
        else:
            self.key_generation = max(1, self.key_generation or 1)
        self.save(update_fields=[
            'api_key_hash', 'api_key_hint', 'api_key_issued_at',
            'previous_api_key_hash', 'previous_api_key_hint',
            'previous_api_key_expires_at', 'key_generation',
            'key_rotated_at', 'updated_at',
        ])
        return token

    def rotate_api_key(self, grace_period_seconds: int = 300) -> dict:
        """Dual-key grace rotation (Phase 5).

        When an existing key is present and ``grace_period_seconds > 0``, the
        current key remains valid in ``previous_api_key_hash`` until
        ``now + grace_period_seconds`` so active live sessions and edge streams
        are never dropped during rolling updates.
        """
        now = timezone.now()
        grace_sec = max(0, min(int(grace_period_seconds), 86400))
        token = f'ftcam_{secrets.token_urlsafe(32)}'
        previous_hint = ''
        grace_expires_at = None

        if self.api_key_hash and grace_sec > 0:
            self.previous_api_key_hash = self.api_key_hash
            self.previous_api_key_hint = self.api_key_hint
            self.previous_api_key_expires_at = now + timezone.timedelta(seconds=grace_sec)
            previous_hint = self.previous_api_key_hint
            grace_expires_at = self.previous_api_key_expires_at
        else:
            self.previous_api_key_hash = ''
            self.previous_api_key_hint = ''
            self.previous_api_key_expires_at = None

        rotated = bool(self.api_key_hash)
        self.api_key_hash = _hash_token(token)
        self.api_key_hint = token[-6:]
        self.api_key_issued_at = now
        self.grace_period_seconds = grace_sec
        if rotated:
            self.key_generation = (self.key_generation or 1) + 1
            self.key_rotated_at = now
        else:
            self.key_generation = max(1, self.key_generation or 1)

        self.save(update_fields=[
            'api_key_hash', 'api_key_hint', 'api_key_issued_at',
            'previous_api_key_hash', 'previous_api_key_hint',
            'previous_api_key_expires_at', 'key_generation',
            'key_rotated_at', 'grace_period_seconds', 'updated_at',
        ])
        return {
            'token': token,
            'rotated': rotated,
            'key_generation': self.key_generation,
            'api_key_hint': self.api_key_hint,
            'previous_api_key_hint': previous_hint,
            'grace_key_active': self.has_active_grace_key(now),
            'grace_expires_at': grace_expires_at,
            'grace_period_seconds': grace_sec,
        }

    def revoke_grace_key(self):
        """Immediately invalidate any still-active previous grace key."""
        self.previous_api_key_hash = ''
        self.previous_api_key_hint = ''
        self.previous_api_key_expires_at = None
        self.save(update_fields=[
            'previous_api_key_hash', 'previous_api_key_hint',
            'previous_api_key_expires_at', 'updated_at',
        ])

    def verify_api_key_with_status(self, token: str, now=None):
        """Validate ``token`` against the primary or active grace key.

        Returns ``'primary'``, ``'grace'``, or ``None``.
        """
        if not token:
            return None
        token_hash = _hash_token(token)
        if self.api_key_hash and secrets.compare_digest(self.api_key_hash, token_hash):
            return 'primary'
        if (
            self.previous_api_key_hash
            and secrets.compare_digest(self.previous_api_key_hash, token_hash)
            and self.has_active_grace_key(now=now)
        ):
            return 'grace'
        return None

    def verify_api_key(self, token: str) -> bool:
        return self.verify_api_key_with_status(token) is not None

    def derive_health_state(self, now=None, ttl_config=None) -> dict:
        """Derive one of the 5 canonical camera health states from heartbeat TTLs,
        frame activity, and error telemetry (Phase 5).

        States:
          - ``offline``    — deactivated, or heartbeat/connect TTL expired
          - ``connecting`` — active & newly registered/awaiting first fresh heartbeat
          - ``processing`` — fresh heartbeat & actively processing/submitting frames
          - ``degraded``   — error reported, consecutive errors, or stale heartbeat within TTL
          - ``online``     — fresh heartbeat, active, no errors, idle/ready
        """
        ref = now or timezone.now()
        ttl = ttl_config or self.get_ttl_config()
        degraded_ttl = ttl['degraded_ttl_seconds']
        offline_ttl = ttl['offline_ttl_seconds']
        connecting_ttl = ttl['connecting_ttl_seconds']
        processing_ttl = ttl['processing_ttl_seconds']

        hb_age = None
        if self.last_heartbeat_at is not None:
            hb_age = max(0, int((ref - self.last_heartbeat_at).total_seconds()))

        frame_age = None
        if self.last_frame_at is not None:
            frame_age = max(0, int((ref - self.last_frame_at).total_seconds()))

        # 1. Inactive cameras are always OFFLINE
        if not self.is_active:
            return {
                'state': 'offline',
                'label': 'Offline',
                'reason': 'Camera is deactivated',
                'heartbeat_age_seconds': hb_age,
                'frame_age_seconds': frame_age,
                'ttl_config': ttl,
            }

        reported = (self.reported_status or '').strip().lower()
        has_recent_error = bool(
            (self.consecutive_errors and self.consecutive_errors > 0)
            or reported in ('degraded', 'error')
            or (
                self.last_error_message
                and self.last_error_at is not None
                and (ref - self.last_error_at).total_seconds() <= offline_ttl
            )
        )

        # 2. No heartbeat received yet
        if hb_age is None:
            created_age = (
                max(0, int((ref - self.created_at).total_seconds()))
                if self.created_at is not None else connecting_ttl + 1
            )
            if has_recent_error and reported != 'offline':
                return {
                    'state': 'degraded',
                    'label': 'Degraded / Error',
                    'reason': self.last_error_message or 'Camera reported an error',
                    'heartbeat_age_seconds': None,
                    'frame_age_seconds': frame_age,
                    'ttl_config': ttl,
                }
            if self.health_status == self.HealthStatus.OFFLINE or reported == 'offline':
                return {
                    'state': 'offline',
                    'label': 'Offline',
                    'reason': self.last_error_message or 'Camera is offline',
                    'heartbeat_age_seconds': None,
                    'frame_age_seconds': frame_age,
                    'ttl_config': ttl,
                }
            if self.health_status == self.HealthStatus.ONLINE or reported == 'online':
                return {
                    'state': 'online',
                    'label': 'Online',
                    'reason': 'Camera marked online (awaiting first heartbeat)',
                    'heartbeat_age_seconds': None,
                    'frame_age_seconds': frame_age,
                    'ttl_config': ttl,
                }
            if created_age <= connecting_ttl or reported == 'connecting':
                return {
                    'state': 'connecting',
                    'label': 'Connecting',
                    'reason': 'Awaiting initial edge camera heartbeat',
                    'heartbeat_age_seconds': None,
                    'frame_age_seconds': frame_age,
                    'ttl_config': ttl,
                }
            return {
                'state': 'offline',
                'label': 'Offline',
                'reason': f'No heartbeat received within {connecting_ttl}s connecting window',
                'heartbeat_age_seconds': None,
                'frame_age_seconds': frame_age,
                'ttl_config': ttl,
            }

        # 3. Heartbeat exceeded offline TTL -> OFFLINE
        if hb_age > offline_ttl:
            return {
                'state': 'offline',
                'label': 'Offline',
                'reason': f'Heartbeat stale ({hb_age}s > {offline_ttl}s offline TTL)',
                'heartbeat_age_seconds': hb_age,
                'frame_age_seconds': frame_age,
                'ttl_config': ttl,
            }

        # 4. Error reported OR heartbeat degraded/stale window (degraded_ttl < age <= offline_ttl)
        if has_recent_error:
            return {
                'state': 'degraded',
                'label': 'Degraded / Error',
                'reason': self.last_error_message or (
                    f'Reported {reported}' if reported in ('degraded', 'error')
                    else f'{self.consecutive_errors} consecutive frame/connection error(s)'
                ),
                'heartbeat_age_seconds': hb_age,
                'frame_age_seconds': frame_age,
                'ttl_config': ttl,
            }

        if hb_age > degraded_ttl:
            return {
                'state': 'degraded',
                'label': 'Degraded / Error',
                'reason': f'Delayed heartbeat ({hb_age}s > {degraded_ttl}s degraded TTL)',
                'heartbeat_age_seconds': hb_age,
                'frame_age_seconds': frame_age,
                'ttl_config': ttl,
            }

        # 5. Fresh heartbeat -> CONNECTING, PROCESSING, or ONLINE
        if reported == 'connecting':
            return {
                'state': 'connecting',
                'label': 'Connecting',
                'reason': 'Edge agent connecting to stream',
                'heartbeat_age_seconds': hb_age,
                'frame_age_seconds': frame_age,
                'ttl_config': ttl,
            }

        if reported == 'processing' or (
            reported != 'online' and frame_age is not None and frame_age <= processing_ttl
        ):
            return {
                'state': 'processing',
                'label': 'Processing',
                'reason': (
                    f'Actively processing frames (last frame {frame_age}s ago)'
                    if frame_age is not None and frame_age <= processing_ttl
                    else 'Edge agent reported active frame processing'
                ),
                'heartbeat_age_seconds': hb_age,
                'frame_age_seconds': frame_age,
                'ttl_config': ttl,
            }

        if frame_age is not None and frame_age <= processing_ttl and reported != 'online':
            return {
                'state': 'processing',
                'label': 'Processing',
                'reason': f'Actively processing frames (last frame {frame_age}s ago)',
                'heartbeat_age_seconds': hb_age,
                'frame_age_seconds': frame_age,
                'ttl_config': ttl,
            }

        return {
            'state': 'online',
            'label': 'Online',
            'reason': f'Healthy heartbeat received {hb_age}s ago',
            'heartbeat_age_seconds': hb_age,
            'frame_age_seconds': frame_age,
            'ttl_config': ttl,
        }

    def record_heartbeat(self, health=HealthStatus.ONLINE, *, reported_status: str = '',
                         error_message: str = ''):
        now = timezone.now()
        norm_status = (reported_status or health or self.HealthStatus.ONLINE).strip().lower()
        if norm_status not in ('online', 'connecting', 'processing', 'degraded', 'error', 'offline'):
            norm_status = 'online'
        # If heartbeat arrives with no explicit status while camera was actively processing fresh frames, preserve processing
        if not reported_status and self.reported_status == 'processing' and self.last_frame_at is not None:
            ttl = self.get_ttl_config()
            if (now - self.last_frame_at).total_seconds() <= ttl['processing_ttl_seconds']:
                norm_status = 'processing'
        self.reported_status = norm_status
        self.last_heartbeat_at = now
        if norm_status in ('degraded', 'error') or error_message:
            self.last_error_message = (error_message or f'Edge agent reported {norm_status}')[:300]
            self.last_error_at = now
            if error_message and self.consecutive_errors == 0:
                self.consecutive_errors = 1
        else:
            # Healthy heartbeat clears transient consecutive error count
            self.consecutive_errors = 0
            if not error_message:
                self.last_error_message = ''
                self.last_error_at = None

        derived = self.derive_health_state(now=now)['state']
        # Persist derived state (keep legacy 'error' if explicitly reported error)
        stored = norm_status if norm_status == 'error' else derived
        self.health_status = stored
        self.save(update_fields=[
            'health_status', 'reported_status', 'last_heartbeat_at',
            'consecutive_errors', 'last_error_message', 'last_error_at',
            'updated_at',
        ])
        return derived

    def record_frame_submitted(self, *, error_message: str = ''):
        now = timezone.now()
        self.last_frame_at = now
        if error_message:
            self.frames_error_count = (self.frames_error_count or 0) + 1
            self.consecutive_errors = (self.consecutive_errors or 0) + 1
            self.last_error_message = str(error_message)[:300]
            self.last_error_at = now
            self.reported_status = 'error'
            self.health_status = self.HealthStatus.ERROR
        else:
            self.frames_submitted_count = (self.frames_submitted_count or 0) + 1
            self.consecutive_errors = 0
            self.last_error_message = ''
            self.last_error_at = None
            self.reported_status = 'processing'
            self.health_status = self.HealthStatus.PROCESSING
        self.save(update_fields=[
            'last_frame_at', 'frames_submitted_count', 'frames_error_count',
            'consecutive_errors', 'last_error_message', 'last_error_at',
            'reported_status', 'health_status', 'updated_at',
        ])
        return self.derive_health_state(now=now)['state']

    @classmethod
    def authenticate(cls, camera_id, token, *, reported_status: str = '',
                     error_message: str = ''):
        """Resolve an active camera by id + primary/grace token.
        Returns None on failure (including inactive camera or expired grace key)."""
        try:
            camera = cls.objects.select_related('institution', 'classroom').get(
                id=camera_id, is_active=True)
        except (cls.DoesNotExist, ValueError, TypeError):
            return None
        key_mode = camera.verify_api_key_with_status(token)
        if key_mode is None:
            return None
        camera._authenticated_key_mode = key_mode
        camera.record_heartbeat(reported_status=reported_status, error_message=error_message)
        return camera
