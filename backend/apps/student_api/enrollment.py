"""
Student self-enrollment — Phase C5.4.

A student authenticates with their own account (role='student', linked to a
Student profile via ``Student.user``) and enrolls their biometric template
themselves:

  1. GET  /api/v1/student/enrollment/         — status + consent policy text
  2. POST /api/v1/student/enrollment/consent/ — accept the consent policy
  3. POST /api/v1/student/enrollment/photo/   — upload a photo, validate,
                                                 generate + store the template

Identity protection: the student is ALWAYS resolved from
``request.user.student_profile``. Any client-supplied student ID must match
the profile's institution-issued ``student_id`` — a mismatch is rejected, so
one student can never enroll another student's identity.

Privacy: uploaded photos are held in memory only (never written to media or
stored as StudentPhoto rows); only the encrypted template is persisted.
"""
from __future__ import annotations

import logging
import os
import tempfile

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from facetrack.permissions import IsStudent

logger = logging.getLogger('recognition')

# Policy text now comes from the versioned registry (Phase C7-A).
from apps.embeddings.consent_policy import (
    CURRENT_VERSION as CONSENT_POLICY_VERSION,
    current_policy,
)
CONSENT_POLICY_TEXT = current_policy()['text']


def _resolve_student(request):
    """Return (student, error_response). Identity comes only from the token."""
    student = getattr(request.user, 'student_profile', None)
    if student is None:
        return None, Response(
            {'detail': 'No student profile is linked to this account.'},
            status=status.HTTP_404_NOT_FOUND)
    supplied = (request.data.get('student_id')
                if hasattr(request, 'data') else None)
    if supplied is not None and str(supplied) != student.student_id:
        return None, Response(
            {'detail': 'You can only enroll your own student identity.'},
            status=status.HTTP_403_FORBIDDEN)
    return student, None


def _status_payload(student):
    from apps.embeddings.models import BiometricConsent, FaceEmbedding
    consent = BiometricConsent.objects.filter(student=student).first()
    has_template = FaceEmbedding.objects.filter(
        student=student, is_active=True).exists()
    return {
        'student_id': student.student_id,
        'full_name': student.full_name,
        'institution': student.institution.name,
        'consent_state': consent.state if consent else BiometricConsent.ConsentState.PENDING,
        'consent_granted_at': consent.granted_at if consent else None,
        'consent_policy_version': CONSENT_POLICY_VERSION,
        'consent_policy_text': CONSENT_POLICY_TEXT,
        'recorded_policy_version': consent.policy_version if consent else '',
        'needs_reconsent': bool(consent and consent.is_granted
                                and consent.policy_version != CONSENT_POLICY_VERSION),
        'is_enrolled': has_template,
        'embedding_trained': student.embedding_trained,
    }


class StudentEnrollmentStatusView(APIView):
    """GET /api/v1/student/enrollment/ — enrollment status + consent policy."""
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        student, err = _resolve_student(request)
        if err:
            return err
        return Response(_status_payload(student))


class StudentEnrollmentConsentView(APIView):
    """POST /api/v1/student/enrollment/consent/ — accept the consent policy.

    The consent is recorded against the authenticated student only. Body:
      { "accept": true, "policy_version": "1.0" }
    """
    permission_classes = [IsAuthenticated, IsStudent]

    def post(self, request):
        from apps.embeddings.models import BiometricConsent

        student, err = _resolve_student(request)
        if err:
            return err
        if not request.data.get('accept'):
            return Response(
                {'detail': 'You must accept the biometric consent policy to continue.'},
                status=status.HTTP_400_BAD_REQUEST)
        from apps.embeddings.consent_policy import get_policy
        policy_version = request.data.get('policy_version')
        if policy_version is not None and policy_version != CONSENT_POLICY_VERSION:
            return Response(
                {'detail': f'Consent policy has changed (current version '
                           f'{CONSENT_POLICY_VERSION}). Please reload and review it.'},
                status=status.HTTP_409_CONFLICT)
        policy = get_policy(CONSENT_POLICY_VERSION)

        consent, _ = BiometricConsent.objects.get_or_create(student=student)
        consent.grant(recorded_by=request.user,
                      policy_version=policy['version'],
                      policy_text=policy['text'])
        return Response({
            'status': 'granted',
            'consent_state': consent.state,
            'consent_policy_version': consent.policy_version,
            'granted_at': consent.granted_at,
        })


class StudentEnrollmentPhotoView(APIView):
    """POST /api/v1/student/enrollment/photo/ — upload + validate + enroll.

    Multipart field: ``photo`` (jpg/jpeg/png). The image is validated with the
    same quality gate used by bulk enrollment (readability, blur, exactly one
    face) and never stored — only the encrypted template is persisted.
    """
    permission_classes = [IsAuthenticated, IsStudent]
    parser_classes = [MultiPartParser, FormParser]

    MAX_PHOTO_BYTES = 10 * 1024 * 1024

    def post(self, request):
        from apps.embeddings.models import BiometricConsent, FaceEmbedding
        from apps.embeddings.engine import EmbeddingEngine, EmbeddingCache
        from apps.embeddings.bulk import validate_photo_quality, _insight_detect
        from apps.notifications.services import NotificationService

        student, err = _resolve_student(request)
        if err:
            return err

        # Consent gate — no template may be created without consent.
        consent = BiometricConsent.objects.filter(student=student).first()
        if not consent or not consent.is_granted:
            return Response(
                {'detail': 'Biometric consent has not been granted. Accept the '
                           'consent policy before uploading a photo.'},
                status=status.HTTP_403_FORBIDDEN)

        upload = request.FILES.get('photo')
        if not upload:
            return Response({'detail': 'A photo file is required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if upload.size > self.MAX_PHOTO_BYTES:
            return Response(
                {'detail': f'Photo exceeds the {self.MAX_PHOTO_BYTES // (1024 * 1024)} MB limit.'},
                status=status.HTTP_400_BAD_REQUEST)
        ext = os.path.splitext(upload.name or '')[1].lower()
        if ext not in ('.jpg', '.jpeg', '.png'):
            return Response(
                {'detail': 'Unsupported image format. Use JPG, JPEG or PNG.'},
                status=status.HTTP_400_BAD_REQUEST)

        # Hold the upload in a private temp file only for the duration of the
        # request, then delete it regardless of outcome.
        fd, tmp_path = tempfile.mkstemp(suffix=ext)
        try:
            with os.fdopen(fd, 'wb') as out:
                for chunk in upload.chunks():
                    out.write(chunk)

            ok, reason = validate_photo_quality(tmp_path, detect_faces=_insight_detect())
            if not ok:
                return Response(
                    {'detail': f'Photo rejected: {reason}', 'reason': reason},
                    status=status.HTTP_400_BAD_REQUEST)

            embedding = EmbeddingEngine.generate_embedding_from_image(tmp_path)
            if embedding is None:
                return Response(
                    {'detail': 'Photo rejected: no_face_detected',
                     'reason': 'no_face_detected'},
                    status=status.HTTP_400_BAD_REQUEST)
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

        with transaction.atomic():
            template = FaceEmbedding(
                student=student,
                photo_count=1,
                is_active=True,
                trained_at=timezone.now(),
                embedding_model='buffalo_l',
                # A fresh template clears any outstanding re-enrollment flag.
                reenrollment_flagged_at=None,
            )
            template.set_vector(embedding)
            template.save()
            FaceEmbedding.objects.filter(
                student=student, is_active=True).exclude(id=template.id).update(
                is_active=False)

            student.embedding_trained = True
            student.embedding_updated_at = timezone.now()
            student.save(update_fields=['embedding_trained', 'embedding_updated_at'])

        EmbeddingCache.invalidate_student_cache(str(student.id))

        if getattr(student, 'user_id', None):
            NotificationService.create(
                recipient=student.user,
                notification_type='biometric_enrollment',
                title='Biometric enrollment complete',
                message='Your face template has been enrolled successfully.',
                data={'student_id': student.student_id})

        return Response({
            'status': 'enrolled',
            'student_id': student.student_id,
            'embedding_id': str(template.id),
            'trained_at': template.trained_at,
            'message': 'Biometric enrollment complete.',
        }, status=status.HTTP_201_CREATED)


class StudentDataExportView(APIView):
    """GET /api/v1/student/data/export/ — JSON copy of the student's data."""
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        student, err = _resolve_student(request)
        if err:
            return err
        from .data_export import build_student_export
        return Response(build_student_export(student))
