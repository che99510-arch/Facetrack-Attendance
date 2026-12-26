"""
Student management views — institution-scoped (spec §6).
"""
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from facetrack.permissions import IsSuperAdmin, IsAdminOrLecturer, HasPermission
from facetrack.tenancy import get_institution_queryset, scope_to_department
from apps.embeddings.tasks import dispatch_student_training
from .models import Student, StudentPhoto
from .serializers import (
    StudentSerializer, StudentListSerializer,
    StudentPhotoSerializer, StudentPhotoUploadSerializer
)


class StudentListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAdminOrLecturer]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['department', 'level', 'embedding_trained', 'is_active']
    search_fields = ['student_id', 'first_name', 'last_name', 'email', 'external_id']
    ordering_fields = ['student_id', 'last_name', 'created_at']
    ordering = ['last_name']

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, Student).select_related(
                'department', 'level').prefetch_related('photos')
        # Stage 4: department admins only see their own department's students.
        return scope_to_department(qs, self.request.user)

    def get_serializer_class(self):
        if self.request.method == 'GET':
            return StudentListSerializer
        return StudentSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        from facetrack.tenancy import resolve_institution
        context['institution'] = resolve_institution(self.request)
        return context

    def perform_create(self, serializer):
        from facetrack.tenancy import require_institution
        institution = require_institution(self.request)
        serializer.save(institution=institution)


class StudentDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAdminOrLecturer]
    serializer_class = StudentSerializer

    def get_queryset(self):
        qs = get_institution_queryset(
            self.request.user, Student).prefetch_related('photos')
        return scope_to_department(qs, self.request.user)

    def destroy(self, request, *args, **kwargs):
        student = self.get_object()
        student.is_active = False
        student.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class StudentPhotoUploadView(APIView):
    """Upload photos for a student and trigger embedding training.
    Photos are temporary enrollment inputs, purged per retention policy."""
    permission_classes = [IsAdminOrLecturer]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        qs = get_institution_queryset(request.user, Student)
        qs = scope_to_department(qs, request.user)
        try:
            student = qs.get(pk=pk)
        except Student.DoesNotExist:
            return Response({'detail': 'Student not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = StudentPhotoUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        photos = serializer.validated_data['photos']
        source = serializer.validated_data['photo_source']
        created_photos = []

        for photo_file in photos:
            photo = StudentPhoto.objects.create(
                student=student,
                photo=photo_file,
                photo_source=source
            )
            created_photos.append(photo)

        train_student_embeddings.delay(str(student.id))

        return Response(
            StudentPhotoSerializer(created_photos, many=True).data,
            status=status.HTTP_201_CREATED
        )


class StudentAttendanceHistoryView(APIView):
    """Admin view of a student's full attendance history."""
    permission_classes = [IsAdminOrLecturer]

    def get(self, request, pk):
        from apps.attendance.models import AttendanceRecord
        from apps.attendance.serializers import AttendanceRecordSerializer

        qs = get_institution_queryset(request.user, Student)
        qs = scope_to_department(qs, request.user)
        try:
            student = qs.get(pk=pk)
        except Student.DoesNotExist:
            return Response({'detail': 'Student not found.'}, status=status.HTTP_404_NOT_FOUND)

        records = AttendanceRecord.objects.filter(
            student=student
        ).select_related('session', 'course').order_by('-created_at')

        serializer = AttendanceRecordSerializer(records, many=True)
        return Response(serializer.data)


class StudentAccountCreateView(APIView):
    """POST /api/v1/students/<pk>/create-account/ — provision a student login.

    A student signs in with a role='student' account linked to their
    ``Student`` profile (``Student.user``). This endpoint lets an institution
    admin create that account for a student who has none yet, or reset the
    password if one already exists. The student's email is the login email.

    Body: ``{}`` (optional ``password``; otherwise a temporary one is
    generated and returned once).
    """
    permission_classes = [HasPermission.require('can_manage_staff')]

    def post(self, request, pk):
        import secrets
        from django.contrib.auth import get_user_model
        from apps.audit.services import AuditService

        qs = get_institution_queryset(request.user, Student)
        qs = scope_to_department(qs, request.user)
        try:
            student = qs.get(pk=pk)
        except Student.DoesNotExist:
            return Response({'detail': 'Student not found.'},
                            status=status.HTTP_404_NOT_FOUND)

        User = get_user_model()
        email = (student.email or '').strip().lower()
        if not email:
            return Response(
                {'detail': 'Add an email address to the student before creating a login.'},
                status=status.HTTP_400_BAD_REQUEST)

        password = (request.data.get('password') or '').strip()
        generated = False
        if password:
            if len(password) < 8:
                return Response(
                    {'detail': 'Password must be at least 8 characters.'},
                    status=status.HTTP_400_BAD_REQUEST)
        else:
            password = f'Ft{secrets.token_urlsafe(9)}!'
            generated = True

        if student.user_id:
            user = student.user
            user.set_password(password)
            user.is_active = True
            user.save(update_fields=['password', 'is_active'])
            created = False
        else:
            if User.objects.filter(email__iexact=email).exists():
                return Response(
                    {'detail': 'An account with this email already exists.'},
                    status=status.HTTP_400_BAD_REQUEST)
            # ``username`` is unique on User; derive a collision-free handle.
            base_username = email.split('@')[0] or 'student'
            username = base_username
            suffix = 1
            while User.objects.filter(username__iexact=username).exists():
                username = f'{base_username}{suffix}'
                suffix += 1
            user = User.objects.create_user(
                email=email,
                username=username,
                password=password,
                first_name=student.first_name,
                last_name=student.last_name,
                role='student',
                institution=student.institution,
                is_verified=True,
            )
            student.user = user
            student.save(update_fields=['user'])
            created = True

        AuditService.log(
            user=request.user, action='STUDENT_ACCOUNT_CREATED',
            resource_type='student', resource_id=str(student.id),
            request=request,
            extra_data={'email': email, 'created': created})

        return Response({
            'student_id': str(student.id),
            'email': user.email,
            'created': created,
            # Only returned when the server generated the password.
            'temporary_password': password if generated else None,
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
