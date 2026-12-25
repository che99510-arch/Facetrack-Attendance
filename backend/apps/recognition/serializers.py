from rest_framework import serializers
from .models import RecognitionLog, UnknownFace
from apps.students.serializers import StudentListSerializer


class RecognitionLogSerializer(serializers.ModelSerializer):
    student_detail = StudentListSerializer(source='student', read_only=True)
    camera_name = serializers.SerializerMethodField()
    classroom_code = serializers.SerializerMethodField()
    course_code = serializers.SerializerMethodField()

    class Meta:
        model = RecognitionLog
        fields = [
            'id', 'session', 'student', 'student_detail',
            'camera_source', 'camera_name', 'classroom_code', 'course_code',
            'frame_timestamp', 'confidence_score', 'recognition_status',
            'match_tier', 'margin_score', 'second_best_confidence',
            'processing_time_ms', 'face_location', 'created_at',
        ]

    def get_camera_name(self, obj):
        if obj.camera_source_id and obj.camera_source:
            return obj.camera_source.name
        return ''

    def get_classroom_code(self, obj):
        if obj.session_id and getattr(obj.session, 'classroom_id', None) and obj.session.classroom:
            return obj.session.classroom.code
        return ''

    def get_course_code(self, obj):
        if obj.session_id and getattr(obj.session, 'course_id', None) and obj.session.course:
            return obj.session.course.course_code
        return ''


class UnknownFaceSerializer(serializers.ModelSerializer):
    reviewed_by_name = serializers.CharField(source='reviewed_by.full_name', read_only=True, default=None)
    matched_student_detail = StudentListSerializer(source='matched_student', read_only=True)
    session_course = serializers.SerializerMethodField()
    session_date = serializers.SerializerMethodField()
    snapshot_url = serializers.SerializerMethodField()

    class Meta:
        model = UnknownFace
        fields = [
            'id', 'session', 'session_course', 'session_date', 'snapshot_path',
            'snapshot_url', 'detected_at', 'confidence_score',
            'alert_sent', 'reviewed', 'reviewed_by', 'reviewed_by_name', 'notes',
            'review_action', 'matched_student', 'matched_student_detail',
            'reviewed_at', 'created_at',
        ]
        read_only_fields = ['id', 'created_at', 'alert_sent', 'reviewed',
                            'reviewed_by', 'review_action', 'matched_student',
                            'reviewed_at']

    def get_session_course(self, obj):
        course = getattr(obj.session, 'course', None)
        return f'{course.course_code} — {course.course_title}' if course else None

    def get_session_date(self, obj):
        return obj.session.session_date if obj.session_id else None

    def get_snapshot_url(self, obj):
        if not obj.snapshot_path:
            return None
        path = obj.snapshot_path
        if path.startswith('http://') or path.startswith('https://'):
            return path
        if not path.startswith('/'):
            path = '/' + path
        if path.startswith('/media/'):
            return path
        return f'/media/{path}'


class UnknownFaceReviewSerializer(serializers.Serializer):
    """Input for POST /recognition/unknown-faces/{id}/review/.

    action:
      - 'confirmed' — the face is genuinely an unknown person
      - 'rejected'  — false positive, nothing to follow up
      - 'matched'   — an authorised reviewer explicitly links the detection
                      to a registered student (requires ``student_id``)
    ``notes`` is optional free text stored on the record.
    """
    action = serializers.ChoiceField(
        choices=['confirmed', 'rejected', 'matched'], required=False, default='confirmed')
    student_id = serializers.UUIDField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, default='', max_length=2000)

    def validate(self, attrs):
        if attrs.get('action') == 'matched' and not attrs.get('student_id'):
            raise serializers.ValidationError(
                {'student_id': 'A student must be selected to match a detection.'})
        return attrs
