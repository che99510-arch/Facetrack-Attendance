from rest_framework import serializers
from .models import AttendanceSession, Classroom
from apps.courses.serializers import CourseSerializer
from apps.users.serializers import UserSerializer
from apps.cameras.serializers import CameraSourceSerializer


class ClassroomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Classroom
        fields = ['id', 'institution', 'code', 'name', 'capacity', 'external_id',
                  'created_at']
        read_only_fields = ['id', 'institution', 'created_at']


class AttendanceSessionSerializer(serializers.ModelSerializer):
    course_detail = CourseSerializer(source='course', read_only=True)
    lecturer_detail = UserSerializer(source='lecturer', read_only=True)
    camera_detail = CameraSourceSerializer(source='camera_source', read_only=True)
    attendance_rate = serializers.ReadOnlyField()

    class Meta:
        model = AttendanceSession
        fields = [
            'id', 'institution', 'timetable', 'course', 'course_detail', 'lecturer',
            'lecturer_detail', 'classroom', 'camera_source', 'camera_detail',
            'session_date', 'start_time', 'end_time', 'scheduled_end_time',
            'status', 'trigger_type', 'total_registered', 'total_recognized',
            'total_approved', 'extension_count', 'attendance_rate', 'notes',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'institution', 'total_registered', 'total_recognized',
                            'total_approved', 'extension_count', 'attendance_rate',
                            'created_at', 'updated_at']


class SessionCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttendanceSession
        fields = ['course', 'classroom', 'camera_source', 'session_date', 'notes']

    def validate_course(self, course):
        """Stage 4: a lecturer may only start sessions on courses they are
        assigned to (via a timetable or an existing session); admins may use
        any course in their institution. Department admins are scoped to
        their department."""
        from facetrack.tenancy import (
            get_institution_queryset, get_user_department, lecturer_course_ids,
        )
        from apps.courses.models import Course

        user = self.context['request'].user
        qs = get_institution_queryset(user, Course)
        if user.role == 'lecturer':
            qs = qs.filter(lecturer_course_ids(user))
        elif user.role == 'department_admin':
            dept_id = get_user_department(user)
            if dept_id is None:
                raise serializers.ValidationError(
                    'No department is assigned to your account.')
            qs = qs.filter(department_id=dept_id)
        if not qs.filter(pk=course.pk).exists():
            raise serializers.ValidationError(
                'You are not allowed to start sessions for this course.')
        return course

    def create(self, validated_data):
        from django.utils import timezone
        from apps.courses.models import CourseRegistration
        from facetrack.tenancy import require_institution

        request = self.context['request']
        institution = require_institution(request)
        lecturer = request.user
        course = validated_data['course']

        registered_count = CourseRegistration.objects.filter(
            course=course).count()

        return AttendanceSession.objects.create(
            **validated_data,
            institution=institution,
            lecturer=lecturer,
            start_time=timezone.now(),
            status=AttendanceSession.Status.SCHEDULED,
            trigger_type=AttendanceSession.TriggerType.MANUAL,
            total_registered=registered_count,
        )
