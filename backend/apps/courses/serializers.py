from rest_framework import serializers
from .models import Course, CourseRegistration
from apps.students.serializers import StudentListSerializer


class CourseSerializer(serializers.ModelSerializer):
    registered_count = serializers.SerializerMethodField()
    department_name = serializers.CharField(source='department.name', read_only=True,
                                             default=None)

    class Meta:
        model = Course
        fields = ['id', 'institution', 'course_code', 'course_title', 'department',
                  'department_name', 'level', 'credits', 'external_id', 'is_active',
                  'registered_count', 'created_at']
        read_only_fields = ['id', 'created_at', 'institution']

    def get_registered_count(self, obj):
        return obj.registrations.count()


class CourseRegistrationSerializer(serializers.ModelSerializer):
    student_detail = StudentListSerializer(source='student', read_only=True)
    course_detail = CourseSerializer(source='course', read_only=True)

    class Meta:
        model = CourseRegistration
        fields = ['id', 'institution', 'student', 'course', 'student_detail',
                  'course_detail', 'semester', 'academic_year', 'external_id',
                  'registered_at']
        read_only_fields = ['id', 'registered_at', 'institution']


class BulkRegisterSerializer(serializers.Serializer):
    student_ids = serializers.ListField(child=serializers.UUIDField())
    semester = serializers.CharField(max_length=50)
    academic_year = serializers.CharField(max_length=20)
