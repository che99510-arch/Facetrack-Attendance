from datetime import timedelta
from django.utils import timezone
from django.db.models import Q
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from facetrack.permissions import IsAdminOrLecturer, IsSuperAdmin, CanGradeAttendance, HasPermission, AnyOf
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
    permission_classes = [CanGradeAttendance('can_verify_attendance')]

    def post(self, request, pk):
        try:
            face = UnknownFace.objects.select_related('session', 'session__course').get(pk=pk)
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
            if dept_id and face.session.course_id and str(face.session.course.department_id) != str(dept_id):
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = UnknownFaceReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        action = data['action']

        matched_student = None
        enrolled_in_roster = False
        if action == UnknownFace.ReviewAction.MATCHED:
            from apps.students.models import Student
            from apps.sessions.models import SessionRosterSnapshot
            try:
                matched_student = get_institution_queryset(
                    request.user, Student).get(pk=data['student_id'])
            except Student.DoesNotExist:
                return Response(
                    {'student_id': ['Selected student was not found in this institution.']},
                    status=status.HTTP_400_BAD_REQUEST)
            enrolled_in_roster = SessionRosterSnapshot.objects.filter(
                session=face.session, student=matched_student
            ).exists()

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
        resp_data = UnknownFaceSerializer(face).data
        if matched_student is not None:
            resp_data['enrolled_in_roster'] = enrolled_in_roster
        return Response(resp_data)


class RecognitionLogListView(generics.ListAPIView):
    """List scoped recognition events for diagnostics (Phase 5).

    Strictly read-only. Accessible to institution admins/lecturers AND
    technical operators (`can_manage_devices`) for fleet diagnostics while
    strictly enforcing `institution_id` tenancy. Technical operators remain
    blocked from grading, unknown-face review, and `/lecturer/*`.
    """
    serializer_class = RecognitionLogSerializer
    permission_classes = [AnyOf(IsAdminOrLecturer, HasPermission.require('can_manage_devices'))]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['session', 'recognition_status', 'camera_source', 'match_tier']

    def get_queryset(self):
        # RecognitionLog has no direct institution FK — scope strictly via session.institution_id
        user = self.request.user
        qs = RecognitionLog.objects.select_related(
            'student', 'session', 'session__course', 'session__classroom', 'camera_source'
        ).order_by('-created_at')
        if user.role != 'super_admin':
            if user.institution_id:
                qs = qs.filter(session__institution_id=user.institution_id)
            else:
                return qs.none()

        # Lecturers & department admins remain scoped to their sessions/department;
        # technical_operator is never a lecturer/dept_admin and stays strictly tenant-scoped.
        qs = scope_to_lecturer(qs, user, 'session__lecturer')
        qs = scope_to_department(qs, user, 'session__course__department')

        params = self.request.query_params
        camera_id = params.get('camera_source') or params.get('camera_id')
        if camera_id:
            qs = qs.filter(camera_source_id=camera_id)
        classroom_id = params.get('classroom_id')
        if classroom_id:
            qs = qs.filter(session__classroom_id=classroom_id)
        session_id = params.get('session_id')
        if session_id:
            qs = qs.filter(session_id=session_id)
        rec_status = params.get('recognition_status') or params.get('status')
        if rec_status:
            qs = qs.filter(recognition_status=rec_status)
        since_hours = params.get('since_hours')
        if since_hours:
            try:
                hours = max(1, min(int(since_hours), 720))
                qs = qs.filter(created_at__gte=timezone.now() - timedelta(hours=hours))
            except (TypeError, ValueError):
                pass
        search = (params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(student__student_id__icontains=search)
                | Q(camera_source__name__icontains=search)
            )
        return qs


urlpatterns = [
    # NOTE: URL patterns for this app live in apps/recognition/urls.py; this
    # module only defines views (urlpatterns here is intentionally empty).
]
