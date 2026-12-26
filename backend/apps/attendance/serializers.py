from rest_framework import serializers
from .models import AttendanceRecord, AttendanceObservation, PresenceInterval, AttendancePolicy
from apps.students.serializers import StudentListSerializer
from apps.courses.serializers import CourseSerializer


class AttendanceObservationSerializer(serializers.ModelSerializer):
    student_detail = StudentListSerializer(source='student', read_only=True)
    session_course_code = serializers.CharField(source='session.course.course_code', read_only=True)
    enrolled_in_roster = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceObservation
        fields = [
            'id', 'session', 'session_course_code', 'student', 'student_detail',
            'enrolled_in_roster', 'observed_at',
            'confidence_score', 'source', 'verification_state',
            'verified_by', 'verified_at', 'created_at',
        ]
        read_only_fields = ['id', 'created_at', 'verified_at']

    def get_enrolled_in_roster(self, obj):
        from apps.sessions.models import SessionRosterSnapshot
        return SessionRosterSnapshot.objects.filter(
            session_id=obj.session_id,
            student_id=obj.student_id,
        ).exists()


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
    session_date = serializers.DateField(source='session.session_date', read_only=True)
    course_code = serializers.CharField(source='course.course_code', read_only=True)
    student_display_name = serializers.SerializerMethodField()
    student_code = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceRecord
        fields = [
            'id', 'session', 'session_date', 'student', 'student_detail',
            'student_display_name', 'student_code',
            'is_anonymized', 'anonymized_label',
            'course', 'course_code', 'course_detail',
            'status', 'attended_seconds', 'eligible_seconds', 'attendance_percentage',
            'first_seen_at', 'last_seen_at', 'recognition_method',
            'sync_status', 'synchronized_at', 'sync_reference_id',
            'is_overridden', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_student_display_name(self, obj):
        if obj.is_anonymized or obj.student_id is None:
            return obj.anonymized_label or 'Anonymized Student'
        return obj.student.full_name

    def get_student_code(self, obj):
        if obj.is_anonymized or obj.student_id is None:
            return obj.anonymized_label or 'ANONYMIZED'
        return obj.student.student_id


class AttendancePolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = AttendancePolicy
        fields = [
            'id', 'institution', 'course', 'name',
            'grace_period_minutes', 'late_threshold_minutes',
            'early_departure_minutes', 'absence_gap_seconds',
            'min_presence_ratio', 'min_eligibility_percent',
            'high_confidence_threshold', 'low_confidence_threshold',
            'match_margin_threshold', 'dedup_window_seconds',
            'flag_unenrolled_matches',
            'is_active', 'created_at', 'updated_at',
        ]
        # institution is resolved from tenancy in perform_create (and must not
        # be client-spoofable); requiring it here 400s every legitimate save.
        read_only_fields = ['id', 'institution', 'created_at', 'updated_at']

    def validate(self, attrs):
        """Enforce the per-institution policy uniqueness in API space.

        DRF does not introspect conditional UniqueConstraints, so without
        this check a duplicate POST slips past validation and 500s on the
        database IntegrityError instead of 400ing with guidance.
        """
        from facetrack.tenancy import require_institution
        from .models import AttendancePolicy
        request = self.context.get('request') if self.context else None
        try:
            institution = require_institution(request) if request else None
        except Exception:
            institution = None
        if institution is not None:
            course = attrs.get('course', getattr(self.instance, 'course', None))
            qs = AttendancePolicy.objects.filter(institution=institution)
            if course is None:
                qs = qs.filter(course__isnull=True)
                message = ('A default policy already exists for this institution. '
                           'Edit it instead of creating another.')
            else:
                qs = qs.filter(course=course)
                message = 'A policy already exists for this course.'
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(message)
        return attrs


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
