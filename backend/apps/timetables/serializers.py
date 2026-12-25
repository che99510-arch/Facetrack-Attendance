from rest_framework import serializers
from .models import Timetable, SectionSlot
from apps.courses.serializers import CourseSerializer
from apps.users.serializers import UserSerializer


class TimetableSerializer(serializers.ModelSerializer):
    course_detail = CourseSerializer(source='course', read_only=True)
    lecturer_detail = UserSerializer(source='lecturer', read_only=True)
    is_currently_active = serializers.SerializerMethodField()

    class Meta:
        model = Timetable
        fields = [
            'id', 'institution', 'course', 'course_detail', 'lecturer', 'lecturer_detail',
            'classroom', 'day_of_week', 'start_time', 'end_time',
            'semester', 'academic_year', 'external_id', 'is_active',
            'is_currently_active', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at', 'institution']

    def get_is_currently_active(self, obj):
        return obj.is_currently_active()

    def validate(self, attrs):
        if attrs.get('start_time') and attrs.get('end_time'):
            if attrs['start_time'] >= attrs['end_time']:
                raise serializers.ValidationError('Start time must be before end time.')
        return attrs


# Re-export canonical flat SectionSlotSerializer so timetables and integration share one schema.
from apps.integration.canonical_serializers import SectionSlotSerializer  # noqa: E402, F401
