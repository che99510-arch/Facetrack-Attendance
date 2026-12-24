from django.utils import timezone
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from facetrack.permissions import IsAdminOrLecturer, IsSuperAdmin
from facetrack.tenancy import (
    get_institution_queryset, scope_to_department, scope_to_lecturer,
    get_user_department,
)
from .models import UnknownFace, RecognitionLog
from .serializers import (UnknownFaceSerializer, RecognitionLogSerializer,
                          UnknownFaceReviewSerializer)


class UnknownFaceListView(generics.ListAPIView):
    """List unknown face detections, scoped to the user's institution."""
    serializer_class = UnknownFaceSerializer
    permission_classes = [IsAdminOrLecturer]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['reviewed', 'session', 'review_action']

    def get_queryset(self):
        # UnknownFace has no direct institution FK — scope via session
        user = self.request.user
        qs = UnknownFace.objects.select_related(
            'session', 'session__course', 'reviewed_by', 'matched_student'
        ).order_by('-detected_at')
        if user.role != 'super_admin':
            if user.institution_id:
                qs = qs.filter(session__institution_id=user.institution_id)
            else:
                return qs.none()
        # Stage 4: lecturers see only their own sessions' detections;
        # department admins see only their department's courses.
        qs = scope_to_lecturer(qs, user, 'session__lecturer')
        qs = scope_to_department(qs, user, 'session__course__department')
        return qs


class MarkUnknownFaceReviewedView(APIView):
    """Review an unknown-face detection (Stage 2-G).

    POST /api/v1/recognition/unknown-faces/{id}/review/
        { "action": "confirmed" | "rejected" | "matched",
          "student_id": "<uuid>",   # required only when action == "matched"
          "notes": "..." }

    - The detection is never assigned to a student automatically: a
      ``matched`` outcome requires an explicit reviewer choice and the
      student must belong to the same institution as the session.
    - Legacy callers that send only ``{"notes": ...}`` keep working
      (defaults to ``action = "confirmed"``).
    - Every review is audit logged.
    """
    permission_classes = [IsAdminOrLecturer]

    def post(self, request, pk):
        try:
            face = UnknownFace.objects.select_related('session').get(pk=pk)
        except UnknownFace.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Enforce institution scoping manually (UnknownFace has no institution FK)
        user = request.user
        if user.role != 'super_admin' and user.institution_id:
            if str(face.session.institution_id) != str(user.institution_id):
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        elif user.role != 'super_admin' and not user.institution_id:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Stage 4: lecturers may only review their own sessions; department
        # admins only their department's courses.
        if user.role != 'super_admin':
            if user.role == 'lecturer' and face.session.lecturer_id != user.id:
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
            dept_id = get_user_department(user)
            if dept_id and str(face.session.course.department_id) != str(dept_id):
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = UnknownFaceReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        action = data['action']

        matched_student = None
        if action == UnknownFace.ReviewAction.MATCHED:
            from apps.students.models import Student
            try:
                matched_student = get_institution_queryset(
                    request.user, Student).get(pk=data['student_id'])
            except Student.DoesNotExist:
                return Response(
                    {'student_id': ['Selected student was not found in this institution.']},
                    status=status.HTTP_400_BAD_REQUEST)

        previous = {'reviewed': face.reviewed, 'review_action': face.review_action,
                    'matched_student': str(face.matched_student_id or '')}

        face.reviewed = True
        face.reviewed_by = request.user
        face.reviewed_at = timezone.now()
        face.review_action = action
        face.matched_student = matched_student
        if 'notes' in request.data:
            face.notes = data.get('notes', '') or ''
        face.save(update_fields=['reviewed', 'reviewed_by', 'reviewed_at',
                                 'review_action', 'matched_student', 'notes'])

        from apps.audit.services import AuditService
        AuditService.log(
            user=request.user,
            action='UNKNOWN_FACE_REVIEWED',
            resource_type='unknown_face',
            resource_id=str(face.id),
            old_value=previous,
            new_value={'reviewed': True, 'review_action': action,
                       'matched_student': str(matched_student.id) if matched_student else '',
                       'notes': face.notes},
            request=request,
        )
        return Response(UnknownFaceSerializer(face).data)


class RecognitionLogListView(generics.ListAPIView):
    """List recognition events for a session or across the institution."""
    serializer_class = RecognitionLogSerializer
    permission_classes = [IsAdminOrLecturer]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['session', 'recognition_status']

    def get_queryset(self):
        # RecognitionLog has no direct institution FK — scope via session
        user = self.request.user
        qs = RecognitionLog.objects.select_related('student', 'session').order_by('-created_at')
        if user.role != 'super_admin':
            if user.institution_id:
                qs = qs.filter(session__institution_id=user.institution_id)
            else:
                return qs.none()
        qs = scope_to_lecturer(qs, user, 'session__lecturer')
        qs = scope_to_department(qs, user, 'session__course__department')
        return qs


urlpatterns = [
    # NOTE: URL patterns for this app live in apps/recognition/urls.py; this
    # module only defines views (urlpatterns here is intentionally empty).
]
