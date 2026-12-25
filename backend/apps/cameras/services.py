"""
Camera abstraction, 5-state TTL health derivation, multi-camera classroom
mapping, and scoped diagnostics (Phase 5).
"""
import cv2
import logging
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

logger = logging.getLogger('facetrack')


class CameraTestService:
    @staticmethod
    def test_connection(camera):
        """Test if a camera source is accessible."""
        try:
            source = CameraTestService._get_source(camera)
            cap = cv2.VideoCapture(source)
            if cap.isOpened():
                ret, frame = cap.read()
                cap.release()
                if ret and frame is not None:
                    return {'status': 'ok', 'message': 'Camera accessible', 'camera_id': str(camera.id)}
                return {'status': 'error', 'message': 'Camera opened but no frame captured'}
            return {'status': 'error', 'message': 'Cannot open camera source'}
        except Exception as e:
            logger.error(f'Camera test failed for {camera.id}: {e}')
            return {'status': 'error', 'message': str(e)}

    @staticmethod
    def _get_source(camera):
        """Convert camera model to OpenCV source."""
        if camera.source_type == 'webcam':
            try:
                return int(camera.connection_string or '0')
            except ValueError:
                return 0
        # mobile_stream and ip_camera use URL directly
        return camera.connection_string


class CameraStreamManager:
    """
    Manages active camera streams for recognition sessions.
    Provides a unified interface regardless of camera type.
    """

    def __init__(self, camera):
        self.camera = camera
        self.cap = None

    def open(self):
        source = CameraTestService._get_source(self.camera)
        self.cap = cv2.VideoCapture(source)
        if not self.cap.isOpened():
            raise RuntimeError(f'Cannot open camera: {self.camera.name}')
        logger.info(f'Camera opened: {self.camera.name}')

    def read_frame(self):
        if self.cap is None:
            raise RuntimeError('Camera not opened')
        ret, frame = self.cap.read()
        if not ret:
            return None
        return frame

    def release(self):
        if self.cap:
            self.cap.release()
            self.cap = None
            logger.info(f'Camera released: {self.camera.name}')

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()


class CameraHealthService:
    """
    Phase 5 — 5-state camera health derivation, multi-camera classroom mapping
    with deduplication notes, and institution-scoped recognition diagnostics.
    """

    CANONICAL_STATES = ('online', 'connecting', 'processing', 'degraded', 'offline')

    @staticmethod
    def default_dedup_note(classroom_code: str, camera_count: int, priority: int,
                           dedup_window_seconds: int = 15,
                           absence_gap_seconds: int = 120) -> str:
        code = classroom_code or 'this room'
        if camera_count <= 1:
            return (
                f'Single camera assigned to {code}. Detections are deduplicated per student '
                f'within {dedup_window_seconds}s and merged into PresenceIntervals within {absence_gap_seconds}s.'
            )
        return (
            f'Multi-camera room ({camera_count} cameras in {code}, priority #{priority}). '
            f'Overlapping face matches across cameras are deduplicated at the session/student level '
            f'within {dedup_window_seconds}s and merged into a single PresenceInterval '
            f'(absence gap {absence_gap_seconds}s) to prevent double-counting.'
        )

    @staticmethod
    def active_session_for_camera(camera):
        """Resolve the active AttendanceSession bound to ``camera`` within the same institution."""
        from apps.sessions.models import AttendanceSession
        qs = AttendanceSession.objects.filter(
            status='active', institution_id=camera.institution_id
        ).select_related('course', 'lecturer', 'classroom')
        session = qs.filter(camera_source_id=camera.id).first()
        if session is not None:
            return session
        if camera.classroom_id:
            return qs.filter(classroom_id=camera.classroom_id).first()
        return None

    @staticmethod
    def fleet_health_summary(qs, now=None) -> dict:
        """Compute live TTL-derived 5-state counts across ``qs``."""
        from .models import CameraSource
        ref = now or timezone.now()
        cameras = list(qs.select_related('institution', 'institution__settings'))
        counts = {state: 0 for state in CameraHealthService.CANONICAL_STATES}
        unknown_legacy = 0
        active_count = 0
        inactive_count = 0
        keyed_count = 0
        grace_active_count = 0
        sample_ttl = dict(CameraSource.DEFAULT_TTL_CONFIG)

        for cam in cameras:
            if cam.is_active:
                active_count += 1
            else:
                inactive_count += 1
            if cam.api_key_hash:
                keyed_count += 1
            if cam.has_active_grace_key(now=ref):
                grace_active_count += 1
            derived = cam.derive_health_state(now=ref)
            state = derived['state']
            sample_ttl = derived['ttl_config']
            if state in counts:
                counts[state] += 1
            else:
                unknown_legacy += 1

        return {
            'total': len(cameras),
            'active': active_count,
            'inactive': inactive_count,
            'with_key': keyed_count,
            'grace_active': grace_active_count,
            'online': counts['online'],
            'connecting': counts['connecting'],
            'processing': counts['processing'],
            'degraded': counts['degraded'],
            'offline': counts['offline'],
            'unknown': unknown_legacy,
            'ttl_config': sample_ttl,
        }

    @staticmethod
    def build_classroom_mapping(institution, user=None) -> dict:
        """Return institution-scoped classrooms with mapped cameras, active sessions,
        and effective deduplication policy & operator notes."""
        from apps.sessions.models import Classroom, AttendanceSession
        from apps.attendance.models import AttendancePolicy
        from facetrack.tenancy import scope_to_department

        policy = AttendancePolicy.objects.filter(institution=institution, course__isnull=True).first()
        dedup_window = int(getattr(policy, 'dedup_window_seconds', 15) if policy else 15)
        absence_gap = int(getattr(policy, 'absence_gap_seconds', 120) if policy else 120)

        ref = timezone.now()
        qs = Classroom.objects.filter(institution=institution).prefetch_related(
            'cameras', 'cameras__institution', 'cameras__institution__settings'
        ).order_by('code')
        if user is not None:
            qs = scope_to_department(qs, user)

        # Unmapped cameras in this institution
        unmapped_qs = institution.cameras.filter(classroom__isnull=True).order_by('name')
        unmapped_cameras = []
        for cam in unmapped_qs:
            h = cam.derive_health_state(now=ref)
            unmapped_cameras.append({
                'id': str(cam.id),
                'name': cam.name,
                'source_type': cam.source_type,
                'is_active': cam.is_active,
                'derived_health_state': h['state'],
                'health_label': h['label'],
                'dedup_priority': cam.dedup_priority,
                'dedup_notes': cam.dedup_notes,
                'last_heartbeat_at': cam.last_heartbeat_at.isoformat() if cam.last_heartbeat_at else None,
            })

        rooms = []
        multi_camera_rooms = 0
        for room in qs:
            cams = list(room.cameras.all().order_by('dedup_priority', 'name'))
            cam_count = len(cams)
            if cam_count >= 2:
                multi_camera_rooms += 1
            active_sess = (
                AttendanceSession.objects.filter(
                    institution=institution,
                    classroom=room,
                    status__in=['active', 'paused'],
                ).select_related('course', 'lecturer').first()
            )
            cam_entries = []
            for cam in cams:
                h = cam.derive_health_state(now=ref)
                effective_note = cam.dedup_notes.strip() or CameraHealthService.default_dedup_note(
                    room.code, cam_count, cam.dedup_priority, dedup_window, absence_gap
                )
                cam_entries.append({
                    'id': str(cam.id),
                    'name': cam.name,
                    'source_type': cam.source_type,
                    'is_active': cam.is_active,
                    'derived_health_state': h['state'],
                    'health_label': h['label'],
                    'health_reason': h['reason'],
                    'dedup_priority': cam.dedup_priority,
                    'dedup_notes': cam.dedup_notes,
                    'effective_dedup_note': effective_note,
                    'last_heartbeat_at': cam.last_heartbeat_at.isoformat() if cam.last_heartbeat_at else None,
                    'last_frame_at': cam.last_frame_at.isoformat() if cam.last_frame_at else None,
                    'frames_submitted_count': cam.frames_submitted_count,
                })

            room_dedup_note = (
                f'{cam_count} cameras share {room.code}. Overlapping detections are deduplicated per student '
                f'within {dedup_window}s and merged into PresenceIntervals (absence gap {absence_gap}s).'
                if cam_count >= 2
                else (
                    f'1 camera mapped to {room.code}. Student detections deduplicate within {dedup_window}s.'
                    if cam_count == 1 else 'No cameras currently mapped to this classroom.'
                )
            )

            rooms.append({
                'classroom_id': str(room.id),
                'code': room.code,
                'name': room.name,
                'building': room.building,
                'floor': room.floor,
                'capacity': room.capacity,
                'notes': room.notes,
                'camera_count': cam_count,
                'has_multi_camera': cam_count >= 2,
                'dedup_window_seconds': dedup_window,
                'absence_gap_seconds': absence_gap,
                'dedup_summary': room_dedup_note,
                'active_session': (
                    {
                        'id': str(active_sess.id),
                        'course_code': active_sess.course.course_code if active_sess.course_id else '',
                        'course_title': active_sess.course.course_title if active_sess.course_id else '',
                        'status': active_sess.status,
                        'session_date': str(active_sess.session_date),
                    }
                    if active_sess else None
                ),
                'cameras': cam_entries,
            })

        return {
            'institution_id': str(institution.id),
            'total_classrooms': len(rooms),
            'multi_camera_classrooms': multi_camera_rooms,
            'unmapped_camera_count': len(unmapped_cameras),
            'policy': {
                'dedup_window_seconds': dedup_window,
                'absence_gap_seconds': absence_gap,
            },
            'classrooms': rooms,
            'unmapped_cameras': unmapped_cameras,
        }

    @staticmethod
    @transaction.atomic
    def apply_classroom_mapping(institution, classroom_id, assignments, user, request=None) -> dict:
        """Atomically assign one or more cameras to ``classroom_id`` within ``institution``."""
        from apps.sessions.models import Classroom
        from apps.attendance.models import AttendancePolicy
        from apps.audit.services import AuditService
        from .models import CameraSource

        try:
            classroom = Classroom.objects.get(pk=classroom_id, institution=institution)
        except Classroom.DoesNotExist:
            raise ValueError('Classroom not found in this institution.')

        if not isinstance(assignments, list):
            raise ValueError('assignments must be a list of camera mappings.')

        policy = AttendancePolicy.objects.filter(institution=institution, course__isnull=True).first()
        dedup_window = int(getattr(policy, 'dedup_window_seconds', 15) if policy else 15)
        absence_gap = int(getattr(policy, 'absence_gap_seconds', 120) if policy else 120)

        # Validate every camera belongs to this institution BEFORE mutating anything
        parsed = []
        seen_ids = set()
        for idx, item in enumerate(assignments):
            if not isinstance(item, dict) or not item.get('camera_id'):
                raise ValueError(f'Assignment #{idx + 1} is missing camera_id.')
            cid = str(item['camera_id'])
            if cid in seen_ids:
                continue
            seen_ids.add(cid)
            try:
                cam = CameraSource.objects.get(pk=cid, institution=institution)
            except (CameraSource.DoesNotExist, ValueError):
                raise ValueError(f'Camera {cid} not found in this institution.')
            priority = int(item.get('dedup_priority') or (idx + 1))
            note = str(item.get('dedup_notes', '') or '').strip()
            parsed.append((cam, max(1, priority), note))

        total_after = len(parsed) if parsed else CameraSource.objects.filter(
            institution=institution, classroom=classroom
        ).count()

        updated_ids = []
        for cam, priority, note in parsed:
            old_room = str(cam.classroom_id) if cam.classroom_id else None
            cam.classroom = classroom
            cam.dedup_priority = priority
            if note:
                cam.dedup_notes = note
            elif total_after >= 2 and not cam.dedup_notes.strip():
                cam.dedup_notes = CameraHealthService.default_dedup_note(
                    classroom.code, total_after, priority, dedup_window, absence_gap
                )
            cam.save(update_fields=['classroom', 'dedup_priority', 'dedup_notes', 'updated_at'])
            updated_ids.append(str(cam.id))
            AuditService.log(
                user=user,
                action='CAMERA_CLASSROOM_MAPPING_UPDATED',
                resource_type='camera_source',
                resource_id=str(cam.id),
                old_value={'classroom': old_room},
                new_value={
                    'classroom': str(classroom.id),
                    'classroom_code': classroom.code,
                    'dedup_priority': cam.dedup_priority,
                    'dedup_notes': cam.dedup_notes,
                },
                request=request,
            )

        return {
            'classroom_id': str(classroom.id),
            'classroom_code': classroom.code,
            'updated_camera_ids': updated_ids,
            'mapping': CameraHealthService.build_classroom_mapping(institution, user=user),
        }

    @staticmethod
    def _serialize_recognition_log(log) -> dict:
        return {
            'id': str(log.id),
            'session_id': str(log.session_id),
            'course_code': log.session.course.course_code if log.session_id and getattr(log.session, 'course_id', None) else '',
            'classroom_code': (
                log.session.classroom.code
                if log.session_id and getattr(log.session, 'classroom_id', None) else ''
            ),
            'camera_source': str(log.camera_source_id) if log.camera_source_id else None,
            'camera_name': log.camera_source.name if log.camera_source_id and log.camera_source else '',
            'student_id': str(log.student_id) if log.student_id else None,
            'student_code': log.student.student_id if log.student_id and log.student else '',
            'student_name': log.student.full_name if log.student_id and log.student else '',
            'frame_timestamp': log.frame_timestamp.isoformat() if log.frame_timestamp else None,
            'confidence_score': log.confidence_score,
            'recognition_status': log.recognition_status,
            'match_tier': log.match_tier,
            'margin_score': log.margin_score,
            'processing_time_ms': log.processing_time_ms,
            'created_at': log.created_at.isoformat() if log.created_at else None,
        }

    @staticmethod
    def build_camera_diagnostics(camera) -> dict:
        """Scoped diagnostics for a single camera (health TTLs, grace key status,
        peer classroom cameras + deduplication notes, and recent recognition logs)."""
        from apps.recognition.models import RecognitionLog
        from .models import CameraSource

        ref = timezone.now()
        health = camera.derive_health_state(now=ref)
        active_session = CameraHealthService.active_session_for_camera(camera)

        peers = []
        classroom_info = None
        if camera.classroom_id and camera.classroom:
            room = camera.classroom
            peer_qs = CameraSource.objects.filter(
                institution_id=camera.institution_id,
                classroom_id=room.id,
            ).order_by('dedup_priority', 'name')
            for peer in peer_qs:
                ph = peer.derive_health_state(now=ref)
                peers.append({
                    'id': str(peer.id),
                    'name': peer.name,
                    'is_active': peer.is_active,
                    'is_current': peer.id == camera.id,
                    'derived_health_state': ph['state'],
                    'health_label': ph['label'],
                    'dedup_priority': peer.dedup_priority,
                    'dedup_notes': peer.dedup_notes,
                    'effective_dedup_note': peer.dedup_notes.strip() or CameraHealthService.default_dedup_note(
                        room.code, peer_qs.count(), peer.dedup_priority
                    ),
                })
            classroom_info = {
                'id': str(room.id),
                'code': room.code,
                'name': room.name,
                'camera_count': len(peers),
                'has_multi_camera': len(peers) >= 2,
            }

        logs_qs = RecognitionLog.objects.filter(
            session__institution_id=camera.institution_id,
            camera_source_id=camera.id,
        ).select_related('student', 'session', 'session__course', 'session__classroom', 'camera_source')

        total_logs = logs_qs.count()
        status_breakdown = {
            row['recognition_status']: row['n']
            for row in logs_qs.values('recognition_status').annotate(n=Count('id'))
        }
        recent_logs = [CameraHealthService._serialize_recognition_log(x) for x in logs_qs[:25]]

        return {
            'camera': {
                'id': str(camera.id),
                'name': camera.name,
                'source_type': camera.source_type,
                'connection_string': camera.connection_string,
                'is_active': camera.is_active,
                'classroom_id': str(camera.classroom_id) if camera.classroom_id else None,
                'classroom_code': camera.classroom.code if camera.classroom_id and camera.classroom else '',
                'dedup_priority': camera.dedup_priority,
                'dedup_notes': camera.dedup_notes,
            },
            'health': health,
            'dual_key_status': {
                'has_primary_key': bool(camera.api_key_hash),
                'primary_key_hint': camera.api_key_hint,
                'key_generation': camera.key_generation,
                'api_key_issued_at': camera.api_key_issued_at.isoformat() if camera.api_key_issued_at else None,
                'key_rotated_at': camera.key_rotated_at.isoformat() if camera.key_rotated_at else None,
                'grace_key_active': camera.has_active_grace_key(now=ref),
                'previous_key_hint': camera.previous_api_key_hint,
                'grace_expires_at': (
                    camera.previous_api_key_expires_at.isoformat()
                    if camera.previous_api_key_expires_at else None
                ),
                'grace_period_seconds': camera.grace_period_seconds,
            },
            'telemetry': {
                'last_heartbeat_at': camera.last_heartbeat_at.isoformat() if camera.last_heartbeat_at else None,
                'last_frame_at': camera.last_frame_at.isoformat() if camera.last_frame_at else None,
                'frames_submitted_count': camera.frames_submitted_count,
                'frames_error_count': camera.frames_error_count,
                'consecutive_errors': camera.consecutive_errors,
                'last_error_message': camera.last_error_message,
                'last_error_at': camera.last_error_at.isoformat() if camera.last_error_at else None,
            },
            'active_session': (
                {
                    'id': str(active_session.id),
                    'course_code': active_session.course.course_code if active_session.course_id else '',
                    'course_title': active_session.course.course_title if active_session.course_id else '',
                    'status': active_session.status,
                    'session_date': str(active_session.session_date),
                }
                if active_session else None
            ),
            'classroom_mapping': classroom_info,
            'classroom_peers': peers,
            'recognition_diagnostics': {
                'total_logs': total_logs,
                'by_status': status_breakdown,
                'recent_logs': recent_logs,
            },
        }

    @staticmethod
    def build_fleet_diagnostics(institution, *, camera_id=None, classroom_id=None,
                                recognition_status=None, user=None) -> dict:
        """Institution-scoped fleet diagnostics combining 5-state health, classroom
        multi-camera overlap/deduplication notes, and scoped recognition/logs/."""
        from apps.recognition.models import RecognitionLog
        from apps.sessions.models import AttendanceSession

        ref = timezone.now()
        cameras_qs = institution.cameras.select_related(
            'classroom', 'institution', 'institution__settings'
        )
        if classroom_id:
            cameras_qs = cameras_qs.filter(classroom_id=classroom_id)
        if camera_id:
            cameras_qs = cameras_qs.filter(pk=camera_id)

        fleet_health = CameraHealthService.fleet_health_summary(
            institution.cameras.all(), now=ref
        )
        mapping = CameraHealthService.build_classroom_mapping(institution, user=user)

        logs_qs = RecognitionLog.objects.filter(
            session__institution_id=institution.id
        ).select_related('student', 'session', 'session__course', 'session__classroom', 'camera_source')
        if camera_id:
            logs_qs = logs_qs.filter(camera_source_id=camera_id)
        if classroom_id:
            logs_qs = logs_qs.filter(session__classroom_id=classroom_id)
        if recognition_status:
            logs_qs = logs_qs.filter(recognition_status=recognition_status)

        by_status = {
            row['recognition_status']: row['n']
            for row in logs_qs.values('recognition_status').annotate(n=Count('id'))
        }
        by_camera = list(
            logs_qs.values('camera_source_id', 'camera_source__name')
            .annotate(count=Count('id'))
            .order_by('-count')[:15]
        )
        avg_ms_row = logs_qs.exclude(processing_time_ms=0).order_by().values_list('processing_time_ms', flat=True)
        avg_ms_list = list(avg_ms_row[:200])
        avg_processing_ms = round(sum(avg_ms_list) / len(avg_ms_list), 1) if avg_ms_list else 0.0

        # Active sessions in this institution (diagnostics-only overview)
        active_sessions = list(
            AttendanceSession.objects.filter(
                institution=institution, status__in=['active', 'paused']
            ).select_related('course', 'classroom', 'camera_source')[:20]
        )

        recent_errors = []
        for cam in cameras_qs:
            if cam.frames_error_count > 0 or cam.last_error_message or cam.consecutive_errors > 0:
                recent_errors.append({
                    'camera_id': str(cam.id),
                    'camera_name': cam.name,
                    'classroom_code': cam.classroom.code if cam.classroom_id and cam.classroom else '',
                    'frames_error_count': cam.frames_error_count,
                    'consecutive_errors': cam.consecutive_errors,
                    'last_error_message': cam.last_error_message,
                    'last_error_at': cam.last_error_at.isoformat() if cam.last_error_at else None,
                })

        return {
            'institution_id': str(institution.id),
            'generated_at': ref.isoformat(),
            'fleet_health': fleet_health,
            'classroom_mapping_summary': {
                'total_classrooms': mapping['total_classrooms'],
                'multi_camera_classrooms': mapping['multi_camera_classrooms'],
                'unmapped_camera_count': mapping['unmapped_camera_count'],
                'policy': mapping['policy'],
            },
            'active_sessions_count': len(active_sessions),
            'active_sessions': [
                {
                    'id': str(s.id),
                    'course_code': s.course.course_code if s.course_id else '',
                    'classroom_code': s.classroom.code if s.classroom_id and s.classroom else '',
                    'camera_name': s.camera_source.name if s.camera_source_id and s.camera_source else '',
                    'status': s.status,
                }
                for s in active_sessions
            ],
            'error_cameras': recent_errors,
            'recognition_logs_summary': {
                'total': logs_qs.count(),
                'by_status': by_status,
                'by_camera': [
                    {
                        'camera_id': str(r['camera_source_id']) if r['camera_source_id'] else None,
                        'camera_name': r['camera_source__name'] or 'Browser / Unattributed',
                        'count': r['count'],
                    }
                    for r in by_camera
                ],
                'avg_processing_ms': avg_processing_ms,
                'recent_logs': [CameraHealthService._serialize_recognition_log(x) for x in logs_qs[:50]],
            },
        }
