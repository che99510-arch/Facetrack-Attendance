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
        ONLINE = 'online', 'Online'
        DEGRADED = 'degraded', 'Degraded'
        OFFLINE = 'offline', 'Offline'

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
    # Token authentication for edge submission (only the hash is stored)
    api_key_hash = models.CharField(max_length=64, blank=True, editable=False)
    api_key_hint = models.CharField(max_length=12, blank=True,
                                    help_text='Last characters of the issued token')
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    health_status = models.CharField(max_length=10, choices=HealthStatus.choices,
                                     default=HealthStatus.UNKNOWN)
    last_heartbeat_at = models.DateTimeField(null=True, blank=True)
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

    def issue_api_key(self) -> str:
        """Generate a new camera token. Returns the plaintext once; only the
        SHA-256 hash is persisted."""
        token = f'ftcam_{secrets.token_urlsafe(32)}'
        self.api_key_hash = _hash_token(token)
        self.api_key_hint = token[-6:]
        self.save(update_fields=['api_key_hash', 'api_key_hint', 'updated_at'])
        return token

    def verify_api_key(self, token: str) -> bool:
        return bool(self.api_key_hash) and secrets.compare_digest(
            self.api_key_hash, _hash_token(token or ''))

    def record_heartbeat(self, health=HealthStatus.ONLINE):
        self.health_status = health
        self.last_heartbeat_at = timezone.now()
        self.save(update_fields=['health_status', 'last_heartbeat_at'])

    @classmethod
    def authenticate(cls, camera_id, token):
        """Resolve a camera by id + token. Returns None on failure."""
        try:
            camera = cls.objects.select_related('institution').get(
                id=camera_id, is_active=True)
        except (cls.DoesNotExist, ValueError, TypeError):
            return None
        if not camera.verify_api_key(token):
            return None
        camera.record_heartbeat()
        return camera
