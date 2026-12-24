"""
Phase C7 API views — biometric consent, deletion, DPA, retention.

Mounted under /api/v1/embeddings/ (admin-scoped) and /api/v1/public/
(unauthenticated policy documents).
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from django.utils import timezone

from facetrack.permissions import (
    IsSuperAdmin, IsAdminOrLecturer, IsStudent, HasPermission,
)
from facetrack.tenancy import (
    get_institution_queryset, require_institution, scope_to_department,
)

_CAN_MANAGE_COMPLIANCE = HasPermission.require('can_manage_compliance')
_CAN_MANAGE_STAFF = HasPermission.require('can_manage_staff')

from .consent_policy import (
    POLICY_VERSIONS, CURRENT_VERSION, current_policy, get_policy,
)
from .dpa import dpa_payload, acknowledge_dpa, DPA_VERSION
from .models import BiometricConsent, DataDeletionReceipt, FaceEmbedding
from .deletion import erase_student_data


def _policy_public(entry: dict) -> dict:
    return {
        'version': entry['version'],
        'effective_date': entry['effective_date'],
        'summary': entry['summary'],
        'text': entry['text'],
        'is_current': entry['version'] == CURRENT_VERSION,
    }


# ---------------------------------------------------------------------------
# Public policy documents (no auth) — C7-E
# ---------------------------------------------------------------------------

class PublicConsentPolicyView(APIView):
    """GET /api/v1/public/consent-policy/ — current + all policy versions."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        version = request.query_params.get('version')
        if version:
            entry = get_policy(version)
            if not entry:
                return Response({'detail': 'Unknown policy version.'},
                                status=status.HTTP_404_NOT_FOUND)
            return Response(_policy_public(entry))
        return Response({
            'current_version': CURRENT_VERSION,
            'versions': [_policy_public(v) for v in POLICY_VERSIONS],
        })


class PublicDPAView(APIView):
    """GET /api/v1/public/dpa/ — Data Processing Agreement text."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response(dpa_payload())


# ---------------------------------------------------------------------------
# Consent policy + consent evidence (admin) — C7-A
# ---------------------------------------------------------------------------

class ConsentPolicyListView(APIView):
    """GET /api/v1/embeddings/consent-policy/ — versions for admin UI."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request):
        return Response({
            'current_version': CURRENT_VERSION,
            'versions': [_policy_public(v) for v in POLICY_VERSIONS],
        })


class StudentConsentEvidenceView(APIView):
    """GET /api/v1/embeddings/consent/<student_id>/evidence/ — versioned record."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request, student_id):
        from apps.students.models import Student
        student = scope_to_department(
            get_institution_queryset(request.user, Student), request.user
        ).filter(pk=student_id).first()
        if not student:
            return Response({'detail': 'Student not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        consent = BiometricConsent.objects.filter(student=student).first()
        if not consent:
            return Response({'detail': 'No consent record for this student.'},
                            status=status.HTTP_404_NOT_FOUND)
        return Response({
            'student_id': str(student.id),
            'student_identifier': student.student_id,
            'state': consent.state,
            'granted_at': consent.granted_at,
            'withdrawn_at': consent.withdrawn_at,
            'policy_version': consent.policy_version,
            'policy_text_snapshot': consent.policy_text_snapshot,
            'is_current_policy': consent.policy_version == CURRENT_VERSION,
            'recorded_by': getattr(consent.recorded_by, 'email', None),
        })


class StudentsNeedingReconsentView(APIView):
    """
    GET /api/v1/embeddings/consent/reconsent-needed/ — students whose
    recorded consent is against an older policy version (or none).
    """
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request):
        from apps.students.models import Student
        qs = scope_to_department(
            get_institution_queryset(request.user, Student).filter(is_active=True),
            request.user,
        )
        rows = []
        for student in qs.select_related('biometric_consent'):
            consent = getattr(student, 'biometric_consent', None)
            if consent is None:
                continue
            if consent.is_granted and consent.policy_version != CURRENT_VERSION:
                rows.append({
                    'student_id': str(student.id),
                    'student_identifier': student.student_id,
                    'full_name': student.full_name,
                    'policy_version': consent.policy_version or '(unversioned)',
                    'granted_at': consent.granted_at,
                })
        return Response({
            'current_version': CURRENT_VERSION,
            'count': len(rows),
            'students': rows[:500],
        })


# ---------------------------------------------------------------------------
# Deletion workflow + receipts — C7-B
# ---------------------------------------------------------------------------

class AdminDeleteStudentDataView(APIView):
    """
    POST /api/v1/embeddings/students/<student_id>/erase/
      body: { "reason": "..." }  (optional)
    Erases templates + photos, issues a deletion receipt.
    """
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def post(self, request, student_id):
        from apps.students.models import Student
        student = scope_to_department(
            get_institution_queryset(request.user, Student), request.user
        ).filter(pk=student_id).first()
        if not student:
            return Response({'detail': 'Student not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        result = erase_student_data(
            student=student, trigger='admin_delete',
            requested_by=request.user, request=request,
            note=(request.data.get('reason') or '')[:500])
        receipt = result.get('receipt')
        return Response({
            'status': 'deleted',
            'student_identifier': student.student_id,
            'deleted_embeddings': result['deleted_embeddings'],
            'deleted_photos': result['deleted_photos'],
            'receipt_number': receipt.receipt_number if receipt else None,
        }, status=status.HTTP_200_OK)


class DeletionReceiptListView(APIView):
    """GET /api/v1/embeddings/deletion-receipts/ — institution receipts."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request):
        institution = require_institution(request)
        qs = DataDeletionReceipt.objects.filter(
            institution=institution).select_related('requested_by')[:200]
        return Response([{
            'id': str(r.id),
            'receipt_number': r.receipt_number,
            'student_identifier': r.student_identifier,
            'trigger': r.trigger,
            'deleted_embeddings': r.deleted_embeddings,
            'deleted_photos': r.deleted_photos,
            'note': r.note,
            'requested_by': getattr(r.requested_by, 'email', None),
            'created_at': r.created_at,
        } for r in qs])


class DeletionReceiptDetailView(APIView):
    """GET /api/v1/embeddings/deletion-receipts/<receipt_number>/"""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request, receipt_number):
        institution = require_institution(request)
        r = DataDeletionReceipt.objects.filter(
            institution=institution, receipt_number=receipt_number).first()
        if not r:
            return Response({'detail': 'Receipt not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        return Response({
            'id': str(r.id),
            'receipt_number': r.receipt_number,
            'student_identifier': r.student_identifier,
            'trigger': r.trigger,
            'deleted_embeddings': r.deleted_embeddings,
            'deleted_photos': r.deleted_photos,
            'deleted_other': r.deleted_other,
            'note': r.note,
            'requested_by': getattr(r.requested_by, 'email', None),
            'created_at': r.created_at,
        })


class StudentRequestDeletionView(APIView):
    """
    POST /api/v1/student/data/delete/ — student erases their own data.
    Withdraws consent (if granted), deletes templates + photos, issues a
    receipt. The student account itself stays; they may re-enroll later.
    """
    permission_classes = [IsAuthenticated, IsStudent]

    def post(self, request):
        student = getattr(request.user, 'student_profile', None)
        if student is None:
            return Response({'detail': 'No student profile is linked to this account.'},
                            status=status.HTTP_404_NOT_FOUND)
        consent = BiometricConsent.objects.filter(student=student).first()
        if consent and consent.is_granted:
            consent.withdraw(recorded_by=request.user, request=request)
            receipt = DataDeletionReceipt.objects.filter(
                student=student).order_by('-created_at').first()
            return Response({
                'status': 'deleted',
                'receipt_number': receipt.receipt_number if receipt else None,
                'message': 'Your biometric data has been deleted.',
            })
        result = erase_student_data(
            student=student, trigger='student_request',
            requested_by=request.user, request=request)
        receipt = result.get('receipt')
        return Response({
            'status': 'deleted',
            'receipt_number': receipt.receipt_number if receipt else None,
            'message': 'Your biometric data has been deleted.',
        })


# ---------------------------------------------------------------------------
# DPA acknowledgement + retention config — C7-D / C7-C
# ---------------------------------------------------------------------------

class DPAStatusView(APIView):
    """GET /api/v1/embeddings/dpa/ — current DPA + institution ack state."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request):
        institution = require_institution(request)
        from apps.institutions.models import InstitutionSettings
        settings_obj, _ = InstitutionSettings.objects.get_or_create(
            institution=institution)
        return Response({
            **dpa_payload(),
            'acknowledged': settings_obj.dpa_acknowledged,
            'acknowledged_at': settings_obj.dpa_acknowledged_at,
            'acknowledged_version': settings_obj.dpa_version,
            'acknowledged_by': getattr(settings_obj.dpa_acknowledged_by, 'email', None),
            'is_current': (settings_obj.dpa_acknowledged
                           and settings_obj.dpa_version == DPA_VERSION),
        })


class DPAAcknowledgeView(APIView):
    """POST /api/v1/embeddings/dpa/acknowledge/  body: {version: "1.0"}"""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def post(self, request):
        institution = require_institution(request)
        from apps.institutions.models import InstitutionSettings
        settings_obj, _ = InstitutionSettings.objects.get_or_create(
            institution=institution)
        version = request.data.get('version')
        try:
            acknowledge_dpa(settings_obj, request.user, version)
        except ValueError as e:
            return Response({'detail': str(e)},
                            status=status.HTTP_409_CONFLICT)
        # Stage 3: persist an immutable DPA acceptance record.
        from apps.institutions.models import DPARecord
        ip = None
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
        ip = (forwarded.split(',')[0].strip() if forwarded
              else request.META.get('REMOTE_ADDR')) or None
        DPARecord.objects.create(
            institution=institution,
            version=settings_obj.dpa_version,
            accepted_by=request.user,
            accepted_by_email=request.user.email,
            accepted_at=settings_obj.dpa_acknowledged_at,
            ip_address=ip,
        )
        return Response({
            'status': 'acknowledged',
            'dpa_version': settings_obj.dpa_version,
            'acknowledged_at': settings_obj.dpa_acknowledged_at,
        })


class RetentionConfigView(APIView):
    """
    GET/PUT /api/v1/embeddings/retention/
    Reads/updates the institution's retention periods.
    """
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    FIELDS = ('media_retention_days', 'attendance_retention_days',
              'student_data_retention_days', 'reenrollment_period_days')

    def get(self, request):
        institution = require_institution(request)
        from apps.institutions.models import InstitutionSettings
        s, _ = InstitutionSettings.objects.get_or_create(institution=institution)
        return Response({f: getattr(s, f) for f in self.FIELDS})

    def put(self, request):
        institution = require_institution(request)
        from apps.institutions.models import InstitutionSettings
        s, _ = InstitutionSettings.objects.get_or_create(institution=institution)
        updated = {}
        for field in self.FIELDS:
            if field in request.data:
                try:
                    value = int(request.data[field])
                except (TypeError, ValueError):
                    return Response(
                        {'detail': f'{field} must be a non-negative integer.'},
                        status=status.HTTP_400_BAD_REQUEST)
                if value < 0:
                    return Response(
                        {'detail': f'{field} must be a non-negative integer.'},
                        status=status.HTTP_400_BAD_REQUEST)
                setattr(s, field, value)
                updated[field] = value
        s.save(update_fields=list(updated.keys()) or None)
        from apps.audit.services import AuditService
        AuditService.log(user=request.user, action='retention_config_updated',
                         resource_type='institution_settings',
                         resource_id=str(institution.id),
                         new_value=updated)
        return Response({f: getattr(s, f) for f in self.FIELDS})
