"""
Recognition logging & live 3-tier session recognition pipeline (Phase 4).
"""
import uuid
import os
import cv2
import logging
from datetime import timedelta
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger('recognition')


class RecognitionLogService:
    """Handles logging of all recognition events."""

    @staticmethod
    def log(session, result, processing_time_ms: int, frame=None, frame_timestamp=None,
            camera_source=None):
        """Log a recognition result to the database."""
        from apps.recognition.models import RecognitionLog

        snapshot_path = ''
        if result.status == 'unknown' and frame is not None:
            snapshot_path = RecognitionLogService._save_snapshot(frame, session.id, 'unknown') or ''

        RecognitionLog.objects.create(
            session=session,
            camera_source=camera_source,
            student_id=result.student_id,
            frame_timestamp=frame_timestamp or timezone.now(),
            confidence_score=result.confidence,
            recognition_status=result.status,
            match_tier=getattr(result, 'match_tier', '') or '',
            margin_score=getattr(result, 'margin', None),
            second_best_confidence=getattr(result, 'second_best_confidence', None),
            processing_time_ms=processing_time_ms,
            face_location=result.face_location,
            frame_snapshot_path=snapshot_path,
        )

    @staticmethod
    def _save_snapshot(frame, session_id, label: str) -> str:
        """Save a frame snapshot to disk."""
        try:
            dir_path = os.path.join(settings.MEDIA_ROOT, 'snapshots', str(session_id))
            os.makedirs(dir_path, exist_ok=True)
            filename = f'{label}_{uuid.uuid4()}.jpg'
            filepath = os.path.join(dir_path, filename)
            cv2.imwrite(filepath, frame)
            return filepath
        except Exception as e:
            logger.error(f'Failed to save snapshot: {e}')
            return None


class SessionRecognitionPipeline:
    """
    Executes a recognition pass for an active attendance session with:
      - 3-tier roster-scoped matching against frozen SessionRosterSnapshot:
          Tier 1: enrolled frozen roster -> AttendanceObservation + interval merge
          Tier 2: unenrolled institution student -> RecognitionLog(unenrolled) + WS alert flag
          Tier 3: unknown -> UnknownFace + alert
      - Deduplication window (policy.dedup_window_seconds)
      - Live interval merging (policy.absence_gap_seconds)
    """

    @staticmethod
    def process_frame(
        session,
        frame,
        *,
        source: str = 'camera_edge',
        observed_at=None,
        high_threshold: float = None,
        low_threshold: float = None,
        margin_threshold: float = None,
        camera_source=None,
    ) -> dict:
        from apps.recognition.engine import RecognitionEngine
        from apps.attendance.models import AttendancePolicy

        policy = AttendancePolicy.for_session(session)
        started = timezone.now()
        eff_high = high_threshold if high_threshold is not None else policy.high_confidence_threshold
        eff_low = low_threshold if low_threshold is not None else policy.low_confidence_threshold
        eff_margin = (
            margin_threshold if margin_threshold is not None
            else getattr(policy, 'match_margin_threshold', 0.05)
        )
        results = RecognitionEngine.recognize_faces_in_frame(
            frame=frame,
            course_id=str(session.course_id) if session.course_id else '',
            high_threshold=eff_high,
            low_threshold=eff_low,
            session=session,
            margin_threshold=eff_margin,
        )
        processing_ms = int((timezone.now() - started).total_seconds() * 1000)
        return SessionRecognitionPipeline.process_results(
            session=session,
            results=results,
            frame=frame,
            processing_ms=processing_ms,
            source=source,
            observed_at=observed_at,
            policy=policy,
            camera_source=camera_source,
        )

    @staticmethod
    def process_results(
        session,
        results: list,
        *,
        frame=None,
        processing_ms: int = 0,
        source: str = 'camera_edge',
        observed_at=None,
        policy=None,
        camera_source=None,
    ) -> dict:
        from apps.attendance.models import AttendancePolicy, AttendanceObservation
        from apps.attendance.services import AttendanceService
        from apps.notifications.services import NotificationService
        from apps.recognition.models import RecognitionLog, UnknownFace
        from apps.students.models import Student

        ts = observed_at or timezone.now()
        policy = policy or AttendancePolicy.for_session(session)
        dedup_sec = max(0, int(getattr(policy, 'dedup_window_seconds', 15)))

        tier1_enrolled = 0
        tier1_deduplicated = 0
        cross_camera_deduplicated = 0
        tier2_unenrolled = 0
        tier3_unknown = 0
        unknown_deduplicated = 0
        details = []

        for result in results:
            # ── Tier 1: enrolled in frozen SessionRosterSnapshot ──────────
            if (
                result.status in ('high_confidence', 'low_confidence')
                and result.student_id
                and getattr(result, 'match_tier', '') != 'tier2_unenrolled'
            ):
                within_dedup = False
                existing_obs = None
                if dedup_sec > 0:
                    cutoff = ts - timedelta(seconds=dedup_sec)
                    existing_obs = AttendanceObservation.objects.filter(
                        session=session,
                        student_id=result.student_id,
                        observed_at__gte=cutoff,
                        observed_at__lte=ts,
                    ).first()
                    within_dedup = existing_obs is not None

                if within_dedup:
                    # Deduplicated within window — still merge/extend live interval!
                    if camera_source is not None:
                        cross_camera_deduplicated += 1
                        # Record camera-attributed diagnostic log without duplicating observation
                        RecognitionLogService.log(
                            session=session, result=result,
                            processing_time_ms=processing_ms,
                            frame=frame, frame_timestamp=ts,
                            camera_source=camera_source,
                        )
                    student = Student.objects.filter(id=result.student_id).first()
                    if student is not None:
                        AttendanceService._touch_live_interval(
                            session, student, ts, policy,
                            AttendanceObservation.VerificationState.ACCEPTED
                            if result.status == 'high_confidence'
                            else AttendanceObservation.VerificationState.UNVERIFIED,
                        )
                    tier1_deduplicated += 1
                    details.append({
                        'tier': 'tier1_enrolled',
                        'status': 'deduplicated',
                        'camera_id': str(camera_source.id) if camera_source is not None else None,
                        'student_id': str(result.student_id),
                        'confidence': result.confidence,
                        'margin': getattr(result, 'margin', 0.0),
                    })
                    continue

                RecognitionLogService.log(
                    session=session, result=result,
                    processing_time_ms=processing_ms,
                    frame=frame, frame_timestamp=ts,
                    camera_source=camera_source,
                )
                obs_source_arg = 'auto_high' if result.status == 'high_confidence' else 'auto_low'
                AttendanceService.record_observation(
                    session=session,
                    student_id=str(result.student_id),
                    confidence=result.confidence,
                    source=obs_source_arg,
                    observed_at=ts,
                    enforce_dedup=True,
                    dedup_window_seconds=dedup_sec,
                )
                tier1_enrolled += 1
                details.append({
                    'tier': 'tier1_enrolled',
                    'status': result.status,
                    'camera_id': str(camera_source.id) if camera_source is not None else None,
                    'student_id': str(result.student_id),
                    'confidence': result.confidence,
                    'margin': getattr(result, 'margin', 0.0),
                })

            # ── Tier 2: recognised institution student NOT in frozen roster ──
            elif result.status == 'unenrolled' and result.student_id:
                cutoff = ts - timedelta(seconds=dedup_sec) if dedup_sec > 0 else None
                recent_flag = False
                if cutoff is not None:
                    recent_flag = RecognitionLog.objects.filter(
                        session=session,
                        student_id=result.student_id,
                        recognition_status=RecognitionLog.RecognitionStatus.UNENROLLED,
                        frame_timestamp__gte=cutoff,
                        frame_timestamp__lte=ts,
                    ).exists()

                if recent_flag:
                    tier1_deduplicated += 1
                    details.append({
                        'tier': 'tier2_unenrolled',
                        'status': 'deduplicated',
                        'student_id': str(result.student_id),
                        'confidence': result.confidence,
                        'margin': getattr(result, 'margin', 0.0),
                    })
                    continue

                RecognitionLogService.log(
                    session=session, result=result,
                    processing_time_ms=processing_ms,
                    frame=frame, frame_timestamp=ts,
                    camera_source=camera_source,
                )
                student = Student.objects.filter(id=result.student_id).first()
                NotificationService.alert_unenrolled_face(session, student, result)
                tier2_unenrolled += 1
                details.append({
                    'tier': 'tier2_unenrolled',
                    'status': 'unenrolled',
                    'student_id': str(result.student_id),
                    'confidence': result.confidence,
                    'margin': getattr(result, 'margin', 0.0),
                })

            # ── Tier 3: unknown face ──────────────────────────────────────
            else:
                cutoff = ts - timedelta(seconds=dedup_sec) if dedup_sec > 0 else None
                recent_unknown = False
                if cutoff is not None:
                    recent_unknown = UnknownFace.objects.filter(
                        session=session,
                        detected_at__gte=cutoff,
                        detected_at__lte=ts,
                        reviewed=False,
                    ).exists()

                if recent_unknown:
                    unknown_deduplicated += 1
                    details.append({
                        'tier': 'tier3_unknown',
                        'status': 'deduplicated',
                        'confidence': result.confidence,
                        'margin': getattr(result, 'margin', 0.0),
                    })
                    continue

                RecognitionLogService.log(
                    session=session, result=result,
                    processing_time_ms=processing_ms,
                    frame=frame, frame_timestamp=ts,
                    camera_source=camera_source,
                )
                if camera_source is not None:
                    NotificationService.alert_unknown_face(session, frame, result, camera_source=camera_source)
                else:
                    NotificationService.alert_unknown_face(session, frame, result)
                tier3_unknown += 1
                details.append({
                    'tier': 'tier3_unknown',
                    'status': 'unknown',
                    'confidence': result.confidence,
                    'margin': getattr(result, 'margin', 0.0),
                })

        logger.info(
            f'3-tier recognition [{source}] session={session.id} '
            f'tier1={tier1_enrolled} (dedup={tier1_deduplicated}, cross_cam={cross_camera_deduplicated}) '
            f'tier2_unenrolled={tier2_unenrolled} '
            f'tier3_unknown={tier3_unknown} (dedup={unknown_deduplicated}) '
            f'ms={processing_ms}'
        )
        return {
            'status': 'processed',
            'source': source,
            'camera_id': str(camera_source.id) if camera_source is not None else None,
            'recognized': tier1_enrolled,
            'tier1_enrolled': tier1_enrolled,
            'tier1_deduplicated': tier1_deduplicated,
            'cross_camera_deduplicated': cross_camera_deduplicated,
            'tier2_unenrolled': tier2_unenrolled,
            'unknown': tier3_unknown,
            'unknown_deduplicated': unknown_deduplicated,
            'processing_ms': processing_ms,
            'detections': details,
        }
