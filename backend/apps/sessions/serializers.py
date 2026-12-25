from rest_framework import serializers
from django.utils import timezone
from .models import AttendanceSession, Classroom, SessionRosterSnapshot
from .services import SessionService
from apps.courses.serializers import CourseSerializer
from apps.users.serializers import UserSerializer
from apps.cameras.serializers import CameraSourceSerializer


class ClassroomSerializer(serializers.ModelSerializer):
    camera_count = serializers.SerializerMethodField()
    cameras_summary = serializers.SerializerMethodField()
    active_sessions_count = serializers.SerializerMethodField()

    class Meta:
        model = Classroom
        fields = [
            'id', 'institution', 'code', 'name', 'capacity',
            'building', 'floor', 'notes', 'external_id',
            'camera_count', 'cameras_summary', 'active_sessions_count',
            'created_at',
        ]
        read_only_fields = ['id', 'institution', 'camera_count', 'cameras_summary',
                            'active_sessions_count', 'created_at']

    def validate_code(self, value):
        code = (value or '').strip()
        if not code:
            raise serializers.ValidationError('Classroom code is required.')
        return code

    def validate_capacity(self, value):
        if value is None:
            return 0
        if int(value) < 0:
            raise serializers.ValidationError('Capacity must be 0 or greater.')
        return int(value)

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        code = attrs.get('code', getattr(self.instance, 'code', None))
        institution_id = None
        if self.instance is not None:
            institution_id = self.instance.institution_id
        elif user is not None and getattr(user, 'institution_id', None):
            institution_id = user.institution_id
        if code and institution_id:
            qs = Classroom.objects.filter(institution_id=institution_id, code=code)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {'code': 'A classroom with this code already exists in your institution.'})
        return attrs

    def get_camera_count(self, obj):
        return obj.cameras.count()

    def get_cameras_summary(self, obj):
        cams = obj.cameras.all().order_by('dedup_priority', 'name')[:10]
        return [
            {
                'id': str(c.id),
                'name': c.name,
                'source_type': c.source_type,
                'is_active': c.is_active,
                'health_status': c.derive_health_state()['state'],
                'dedup_priority': c.dedup_priority,
                'dedup_notes': c.dedup_notes,
            }
            for c in cams
        ]

    def get_active_sessions_count(self, obj):
        return AttendanceSession.objects.filter(
            classroom=obj, status__in=['active', 'paused']
        ).count()


class AttendanceSessionSerializer(serializers.ModelSerializer):
    course_detail = CourseSerializer(source='course', read_only=True)
    lecturer_detail = UserSerializer(source='lecturer', read_only=True)
    classroom_detail = ClassroomSerializer(source='classroom', read_only=True)
    camera_detail = CameraSourceSerializer(source='camera_source', read_only=True)
    attendance_rate = serializers.ReadOnlyField()
    # Phase 4 — authoritative server timer & studio metadata
    server_time = serializers.SerializerMethodField()
    effective_end_time = serializers.SerializerMethodField()
    elapsed_seconds = serializers.SerializerMethodField()
    remaining_seconds = serializers.SerializerMethodField()
    is_expired = serializers.SerializerMethodField()
    can_extend = serializers.SerializerMethodField()
    can_stop = serializers.SerializerMethodField()
    can_finalize = serializers.SerializerMethodField()
    roster_frozen_count = serializers.SerializerMethodField()
    frozen_at = serializers.SerializerMethodField()
    pending_verification_count = serializers.SerializerMethodField()
    unknown_face_pending_count = serializers.SerializerMethodField()
    unenrolled_flag_count = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceSession
        fields = [
            'id', 'institution', 'timetable', 'course', 'course_detail', 'lecturer',
            'lecturer_detail', 'classroom', 'classroom_detail', 'camera_source',
            'camera_detail', 'session_date', 'start_time', 'end_time', 'scheduled_end_time',
            'status', 'trigger_type', 'total_registered', 'total_recognized',
            'total_approved', 'extension_count', 'attendance_rate', 'notes',
            'server_time', 'effective_end_time', 'elapsed_seconds', 'remaining_seconds',
            'is_expired', 'can_extend', 'can_stop', 'can_finalize',
            'roster_frozen_count', 'frozen_at',
            'pending_verification_count', 'unknown_face_pending_count',
            'unenrolled_flag_count',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'institution', 'total_registered', 'total_recognized',
                            'total_approved', 'extension_count', 'attendance_rate',
                            'server_time', 'effective_end_time', 'elapsed_seconds',
                            'remaining_seconds', 'is_expired', 'can_extend', 'can_stop',
                            'can_finalize', 'roster_frozen_count', 'frozen_at',
                            'pending_verification_count', 'unknown_face_pending_count',
                            'unenrolled_flag_count',
                            'created_at', 'updated_at']

    def _clock(self, obj):
        if not hasattr(self, '_clock_cache'):
            self._clock_cache = {}
        key = str(obj.id)
        if key not in self._clock_cache:
            self._clock_cache[key] = SessionService.get_clock_payload(obj)
        return self._clock_cache[key]

    def get_server_time(self, obj):
        return self._clock(obj)['server_time']

    def get_effective_end_time(self, obj):
        return self._clock(obj)['effective_end_time']

    def get_elapsed_seconds(self, obj):
        return self._clock(obj)['elapsed_seconds']

    def get_remaining_seconds(self, obj):
        return self._clock(obj)['remaining_seconds']

    def get_is_expired(self, obj):
        return self._clock(obj)['is_expired']

    def get_can_extend(self, obj):
        return self._clock(obj)['can_extend']

    def get_can_stop(self, obj):
        return self._clock(obj)['can_stop']

    def get_can_finalize(self, obj):
        return self._clock(obj)['can_finalize']

    def get_roster_frozen_count(self, obj):
        return obj.roster_snapshots.count()

    def get_frozen_at(self, obj):
        snap = obj.roster_snapshots.order_by('frozen_at').only('frozen_at').first()
        return snap.frozen_at.isoformat() if snap and snap.frozen_at else None

    def get_pending_verification_count(self, obj):
        from apps.attendance.models import AttendanceObservation, AttendanceRecord
        obs_cnt = AttendanceObservation.objects.filter(
            session=obj,
            verification_state=AttendanceObservation.VerificationState.UNVERIFIED,
        ).count()
        rec_cnt = AttendanceRecord.objects.filter(
            session=obj,
            status=AttendanceRecord.Status.PENDING_VERIFICATION,
        ).count()
        return obs_cnt + rec_cnt

    def get_unknown_face_pending_count(self, obj):
        from apps.recognition.models import UnknownFace
        return UnknownFace.objects.filter(session=obj, reviewed=False).count()

    def get_unenrolled_flag_count(self, obj):
        from apps.recognition.models import RecognitionLog
        return RecognitionLog.objects.filter(
            session=obj,
            recognition_status=RecognitionLog.RecognitionStatus.UNENROLLED,
        ).count()


class SessionCreateSerializer(serializers.ModelSerializer):
    roster_frozen_count = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceSession
        fields = ['id', 'course', 'classroom', 'camera_source', 'session_date', 'notes', 'roster_frozen_count']
        read_only_fields = ['id', 'roster_frozen_count']

    def get_roster_frozen_count(self, obj):
        return obj.roster_snapshots.count()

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
        from apps.timetables.models import SectionSlot
        from facetrack.tenancy import require_institution
        from .services import SessionRosterService

        request = self.context['request']
        institution = require_institution(request)
        lecturer = request.user
        course = validated_data['course']
        section_slot_id = request.data.get('section_slot')

        registered_count = CourseRegistration.objects.filter(
            course=course, institution=institution, status='enrolled').count()

        session = AttendanceSession.objects.create(
            **validated_data,
            institution=institution,
            lecturer=lecturer,
            start_time=timezone.now(),
            status=AttendanceSession.Status.SCHEDULED,
            trigger_type=AttendanceSession.TriggerType.MANUAL,
            total_registered=registered_count,
        )
        section_slot = None
        if section_slot_id:
            section_slot = SectionSlot.objects.filter(
                institution=institution, pk=section_slot_id).first()
        SessionRosterService.freeze_roster(session, section_slot=section_slot)
        return session


class SessionRosterSnapshotSerializer(serializers.ModelSerializer):
    embedding_trained = serializers.BooleanField(source='student.embedding_trained', read_only=True)

    class Meta:
        model = SessionRosterSnapshot
        fields = [
            'id', 'session', 'student', 'student_code', 'student_name',
            'course_code', 'external_student_id', 'section_slot_code',
            'snapshot_version', 'frozen_at', 'is_enrolled_at_freeze',
            'embedding_trained', 'metadata',
        ]
        read_only_fields = fields
