from rest_framework import serializers
from .models import AttendanceRecord, AttendanceObservation, PresenceInterval, AttendancePolicy
from apps.students.serializers import StudentListSerializer
from apps.courses.serializers import CourseSerializer


class AttendanceObservationSerializer(serializers.ModelSerializer):
    student_detail = StudentListSerializer(source='student', read_only=True)

    class Meta:
        model = AttendanceObservation
        fields = [
            'id', 'session', 'student', 'student_detail', 'observed_at',
            'confidence_score', 'source', 'verification_state',
            'verified_by', 'verified_at', 'created_at',
        ]
        read_only_fields = ['id', 'created_at', 'verified_at']


class PresenceIntervalSerializer(serializers.ModelSerializer):
    duration_seconds = serializers.SerializerMethodField()

    class Meta:
        model = PresenceInterval
        fields = [
            'id', 'session', 'student', 'arrived_at', 'last_seen_at',
            'closed_at', 'is_open', 'duration_seconds', 'verification_state',
        ]
        read_only_fields = ['id']

    def get_duration_seconds(self, obj):
        return obj.duration_seconds()


class AttendanceRecordSerializer(serializers.ModelSerializer):
    student_detail = StudentListSerializer(source='student', read_only=True)
    course_detail = CourseSerializer(source='course', read_only=True)

    class Meta:
        model = AttendanceRecord
        fields = [
            'id', 'session', 'student', 'student_detail', 'course', 'course_detail',
            'status', 'attended_seconds', 'eligible_seconds', 'attendance_percentage',
            'first_seen_at', 'last_seen_at', 'recognition_method',
            'sync_status', 'synchronized_at', 'sync_reference_id',
            'is_overridden', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class AttendancePolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = AttendancePolicy
        fields = [
            'id', 'institution', 'course', 'name',
            'grace_period_minutes', 'late_threshold_minutes',
            'early_departure_minutes', 'absence_gap_seconds',
            'min_presence_ratio', 'min_eligibility_percent',
            'high_confidence_threshold', 'low_confidence_threshold',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class OverrideSerializer(serializers.Serializer):
    # Only states a human may set on a record. pending_verification is an
    # engine state and must not be chosen as a manual outcome.
    new_status = serializers.ChoiceField(choices=[
        AttendanceRecord.Status.PRESENT,
        AttendanceRecord.Status.LATE,
        AttendanceRecord.Status.ABSENT,
        AttendanceRecord.Status.LEFT_EARLY,
    ])
    reason = serializers.CharField(min_length=5, max_length=1000)


class VerifyObservationSerializer(serializers.Serializer):
    accepted = serializers.BooleanField()


class ApproveRejectSerializer(serializers.Serializer):
    """Legacy serializer retained for interim compatibility."""
    reason = serializers.CharField(required=False, allow_blank=True)
