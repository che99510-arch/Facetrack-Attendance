"""
Embedding management views — consent-gated (M4).
"""
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.parsers import MultiPartParser, FormParser
from django.utils import timezone
from facetrack.permissions import IsSuperAdmin, IsAdminOrLecturer, HasPermission
from facetrack.tenancy import get_institution_queryset, scope_to_department
from .models import FaceEmbedding, EmbeddingTrainingJob, BiometricConsent
from .tasks import train_student_embeddings, train_all_embeddings

_CAN_MANAGE_COMPLIANCE = HasPermission.require('can_manage_compliance')


class BiometricConsentView(APIView):
    """Grant or withdraw biometric consent for a student."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def get(self, request, student_id):
        from apps.students.models import Student
        from .consent_policy import CURRENT_VERSION
        student = scope_to_department(
            get_institution_queryset(request.user, Student), request.user
        ).filter(pk=student_id).first()
        if not student:
            return Response({'detail': 'Student not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        consent, _ = BiometricConsent.objects.get_or_create(student=student)
        template_count = FaceEmbedding.objects.filter(student=student).count()
        return Response({
            'student_id': str(student.id),
            'student_identifier': student.student_id,
            'full_name': student.full_name,
            'consent_state': consent.state,
            'granted_at': consent.granted_at,
            'withdrawn_at': consent.withdrawn_at,
            'policy_version': consent.policy_version,
            'is_current_policy': bool(consent.policy_version and consent.policy_version == CURRENT_VERSION),
            'current_policy_version': CURRENT_VERSION,
            'recorded_by': getattr(consent.recorded_by, 'email', None),
            'scope': consent.scope,
            'has_face_template': template_count > 0,
            'template_count': template_count,
        })

    def post(self, request, student_id):
        from apps.students.models import Student
        from .consent_policy import CURRENT_VERSION
        student = scope_to_department(
            get_institution_queryset(request.user, Student), request.user
        ).filter(pk=student_id).first()
        if not student:
            return Response({'detail': 'Student not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        action = request.data.get('action')
        if action not in ('grant', 'withdraw'):
            return Response({'detail': 'action must be "grant" or "withdraw".'},
                            status=status.HTTP_400_BAD_REQUEST)
        consent, _ = BiometricConsent.objects.get_or_create(student=student)
        if action == 'grant':
            policy_version = (request.data.get('policy_version') or CURRENT_VERSION).strip()
            consent.grant(recorded_by=request.user, policy_version=policy_version)
            return Response({
                'status': 'granted',
                'student_id': str(student.id),
                'consent_state': consent.state,
                'policy_version': consent.policy_version,
                'granted_at': consent.granted_at,
            })
        else:
            consent.withdraw(recorded_by=request.user)
            receipt = student.deletion_receipts.order_by('-created_at').first()
            return Response({
                'status': 'withdrawn',
                'consent_state': consent.state,
                'embeddings_deleted': True,
                'student_id': str(student.id),
                'withdrawn_at': consent.withdrawn_at,
                'receipt_number': receipt.receipt_number if receipt else None,
                'anonymized_historical_totals': (
                    receipt.anonymized_historical_totals if receipt else {}
                ),
            })


class TrainAllEmbeddingsView(APIView):
    """Trigger full embedding training for all consenting students."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def post(self, request):
        job = EmbeddingTrainingJob.objects.create(job_type='full')
        train_all_embeddings.delay(str(job.id))
        return Response({
            'job_id': str(job.id),
            'status': 'queued',
            'message': 'Full embedding training job queued.',
        }, status=status.HTTP_202_ACCEPTED)


class TrainStudentEmbeddingView(APIView):
    """Trigger embedding training for a single student (consent-gated)."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def post(self, request, student_id):
        from apps.students.models import Student
        student = scope_to_department(
            get_institution_queryset(request.user, Student), request.user
        ).filter(pk=student_id).first()
        if not student:
            return Response({'detail': 'Student not found.'},
                            status=status.HTTP_404_NOT_FOUND)

        # Consent check surfaced here too (task also checks, but fail fast)
        consent = BiometricConsent.objects.filter(student=student).first()
        if not consent or not consent.is_granted:
            return Response(
                {'detail': 'Biometric consent has not been granted for this student.'},
                status=status.HTTP_403_FORBIDDEN)

        train_student_embeddings.delay(str(student.id))
        return Response({
            'student_id': str(student.id),
            'status': 'queued',
            'message': f'Embedding training queued for {student.full_name}.',
        }, status=status.HTTP_202_ACCEPTED)


class EmbeddingStatusView(APIView):
    """Get embedding training status overview for the institution."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request):
        from apps.students.models import Student
        students = scope_to_department(
            get_institution_queryset(request.user, Student).filter(is_active=True),
            request.user,
        )
        total = students.count()
        trained = students.filter(embedding_trained=True).count()
        consented = BiometricConsent.objects.filter(
            student__in=students, state='granted').count()
        latest_job = EmbeddingTrainingJob.objects.order_by('-created_at').first()

        return Response({
            'total_students': total,
            'consented_students': consented,
            'trained_students': trained,
            'untrained_students': total - trained,
            'training_coverage': round((trained / total * 100) if total > 0 else 0, 1),
            'latest_job': {
                'id': str(latest_job.id),
                'status': latest_job.status,
                'created_at': latest_job.created_at,
                'total': latest_job.total_students,
                'processed': latest_job.processed_students,
                'failed': latest_job.failed_students,
            } if latest_job else None,
        })


class DeleteStudentEmbeddingView(APIView):
    """Delete all embeddings for a student (e.g. on consent withdrawal)."""
    permission_classes = [_CAN_MANAGE_COMPLIANCE]

    def delete(self, request, student_id):
        from apps.students.models import Student
        student = scope_to_department(
            get_institution_queryset(request.user, Student), request.user
        ).filter(pk=student_id).first()
        if not student:
            return Response({'detail': 'Student not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        deleted, _ = FaceEmbedding.objects.filter(student=student).delete()
        if deleted:
            student.embedding_trained = False
            student.save(update_fields=['embedding_trained'])
        return Response({
            'deleted': deleted > 0,
            'templates_removed': deleted,
        })


# ---------------------------------------------------------------------------
# Bulk CSV + photo-ZIP enrollment — Phase C5
# ---------------------------------------------------------------------------

class BulkEnrollView(APIView):
    """
    POST /api/v1/embeddings/bulk-enroll/   (multipart)
      students_csv: roster file (required)
      photos_zip:   photo archive keyed by student_id (required)

    Stages the uploads, creates a BulkEnrollmentJob, and queues the batch
    pipeline. Consent is recorded institutionally (supervised enrollment).
    """
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser]

    MAX_CSV_BYTES = 5 * 1024 * 1024          # 5 MB roster
    MAX_ZIP_BYTES = 500 * 1024 * 1024         # 500 MB photo archive
    MAX_CSV_ROWS = 5000

    def post(self, request):
        from facetrack.tenancy import require_institution
        from .models import BulkEnrollmentJob
        from .bulk import parse_students_csv
        from .bulk_tasks import run_bulk_enrollment_task

        csv_file = request.FILES.get('students_csv')
        zip_file = request.FILES.get('photos_zip')
        if not csv_file or not zip_file:
            return Response(
                {'detail': 'Both students_csv and photos_zip are required.'},
                status=status.HTTP_400_BAD_REQUEST)

        if csv_file.size > self.MAX_CSV_BYTES:
            return Response(
                {'detail': f'students_csv exceeds the {self.MAX_CSV_BYTES // (1024 * 1024)} MB limit.'},
                status=status.HTTP_400_BAD_REQUEST)
        if zip_file.size > self.MAX_ZIP_BYTES:
            return Response(
                {'detail': f'photos_zip exceeds the {self.MAX_ZIP_BYTES // (1024 * 1024)} MB limit.'},
                status=status.HTTP_400_BAD_REQUEST)

        # Validate CSV structure up-front so users get instant feedback
        try:
            rows = parse_students_csv(csv_file.read())
        except ValueError as e:
            return Response({'detail': str(e)},
                            status=status.HTTP_400_BAD_REQUEST)
        finally:
            csv_file.seek(0)
        if len(rows) > self.MAX_CSV_ROWS:
            return Response(
                {'detail': f'students_csv has {len(rows)} rows; the limit is {self.MAX_CSV_ROWS} per batch.'},
                status=status.HTTP_400_BAD_REQUEST)

        institution = require_institution(request)
        job = BulkEnrollmentJob.objects.create(
            institution=institution,
            created_by=request.user,
            csv_filename=csv_file.name,
            zip_filename=zip_file.name,
            students_total=len(rows),
        )

        from .bulk import stage_bulk_upload
        stage_bulk_upload(job.id, csv_file, zip_file)

        run_bulk_enrollment_task.delay(str(job.id))
        return Response({
            'job_id': str(job.id),
            'status': 'queued',
            'students_in_csv': len(rows),
        }, status=status.HTTP_202_ACCEPTED)


def _job_payload(job, include_failure_detail=False):
    """Serialise a BulkEnrollmentJob for the progress interface."""
    finished = job.embeddings_trained + job.failures_count
    payload = {
        'id': str(job.id),
        'status': job.status,
        'csv_filename': job.csv_filename,
        'zip_filename': job.zip_filename,
        'students_total': job.students_total,
        'students_created': job.students_created,
        'photos_matched': job.photos_matched,
        'photos_valid': job.photos_valid,
        'embeddings_trained': job.embeddings_trained,
        'failures_count': job.failures_count,
        'pending': max(job.students_total - finished, 0),
        'started_at': job.started_at,
        'completed_at': job.completed_at,
        'created_at': job.created_at,
    }
    if include_failure_detail:
        payload['failure_detail'] = job.failure_detail
    return payload


class BulkEnrollmentJobListView(ListAPIView):
    """Recent bulk enrollment jobs for the institution, newest first."""
    permission_classes = [IsAdminOrLecturer]

    def get_queryset(self):
        from .models import BulkEnrollmentJob
        return get_institution_queryset(
            self.request.user, BulkEnrollmentJob)[:25]

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset()
        return Response([_job_payload(job) for job in qs])


class BulkEnrollmentJobDetailView(RetrieveAPIView):
    """Full detail (including capped failure reasons) for one job."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request, job_id):
        from .models import BulkEnrollmentJob
        job = get_institution_queryset(
            request.user, BulkEnrollmentJob).filter(pk=job_id).first()
        if not job:
            return Response({'detail': 'Job not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        return Response(_job_payload(job, include_failure_detail=True))
