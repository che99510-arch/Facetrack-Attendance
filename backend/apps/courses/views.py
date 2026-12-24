from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from facetrack.permissions import IsSuperAdmin, IsAdminOrLecturer
from facetrack.tenancy import (
    get_institution_queryset, scope_to_department, lecturer_course_ids,
)
from .models import Course, CourseRegistration
from .serializers import CourseSerializer, CourseRegistrationSerializer, BulkRegisterSerializer
from apps.students.models import Student


def _scope_courses(qs, user):
    """Stage 4: department admins see their department's courses; lecturers
    see only the courses they are assigned to (via a session or timetable).
    Admins and attendance officers keep the whole institution."""
    qs = scope_to_department(qs, user)
    if user.role == 'lecturer':
        qs = qs.filter(lecturer_course_ids(user))
    return qs


class CourseListCreateView(generics.ListCreateAPIView):
    serializer_class = CourseSerializer
    permission_classes = [IsAdminOrLecturer]
    filterset_fields = ['department', 'level', 'is_active']

    def get_queryset(self):
        qs = get_institution_queryset(self.request.user, Course).filter(is_active=True)
        return _scope_courses(qs, self.request.user)

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsSuperAdmin()]
        return super().get_permissions()

    def perform_create(self, serializer):
        from facetrack.tenancy import require_institution
        institution = require_institution(self.request)
        serializer.save(institution=institution)


class CourseDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = CourseSerializer

    def get_queryset(self):
        qs = get_institution_queryset(self.request.user, Course)
        return _scope_courses(qs, self.request.user)

    def get_permissions(self):
        if self.request.method == 'GET':
            return [IsAdminOrLecturer()]
        return [IsSuperAdmin()]


class CourseRegistrationsView(generics.ListAPIView):
    """List all students registered for a course."""
    serializer_class = CourseRegistrationSerializer
    permission_classes = [IsAdminOrLecturer]

    def get_queryset(self):
        course = self.get_course()
        if course is None:
            # Foreign or nonexistent course: behave like a missing resource
            # rather than returning 200 with an empty list, which would leak
            # existence/oracle information and confuse the client.
            from rest_framework.exceptions import NotFound
            raise NotFound('Course not found.')
        qs = CourseRegistration.objects.filter(course=course)
        return qs.select_related('student', 'course', 'course__institution')

    def get_course(self):
        courses = get_institution_queryset(self.request.user, Course)
        courses = _scope_courses(courses, self.request.user)
        return courses.filter(pk=self.kwargs['pk']).first()


class RegisterStudentView(APIView):
    """Register one or more students to a course."""
    permission_classes = [IsSuperAdmin]

    def post(self, request, pk):
        from facetrack.tenancy import require_institution

        institution = require_institution(request)
        course = get_institution_queryset(request.user, Course).filter(pk=pk).first()
        if not course:
            return Response({'detail': 'Course not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = BulkRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        created = []
        errors = []
        students = {
            str(s.id): s
            for s in Student.objects.filter(
                institution=institution, id__in=serializer.validated_data['student_ids'])
        }
        for student_id in serializer.validated_data['student_ids']:
            student = students.get(str(student_id))
            if not student:
                errors.append(f'Student {student_id} not found in this institution')
                continue
            reg, created_flag = CourseRegistration.objects.get_or_create(
                student=student,
                course=course,
                semester=serializer.validated_data['semester'],
                academic_year=serializer.validated_data['academic_year'],
                defaults={'institution': institution},
            )
            if created_flag:
                created.append(str(student_id))

        return Response({
            'registered': created,
            'errors': errors,
            'total_registered': len(created)
        }, status=status.HTTP_201_CREATED)
