"""
Student-facing API endpoints — consumed by the existing school portal.
Students interact ONLY through these APIs, not through a FaceTrack frontend.
"""
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import generics
from django.utils import timezone
from facetrack.permissions import IsStudent


class StudentAttendanceHistoryView(APIView):
    """GET /api/v1/student/attendance/ — Full attendance history for the authenticated student."""
    permission_classes = [IsStudent]

    def get(self, request):
        from apps.attendance.models import AttendanceRecord
        from apps.attendance.serializers import AttendanceRecordSerializer

        student = getattr(request.user, 'student_profile', None)
        if not student:
            return Response({'detail': 'Student profile not found.'}, status=404)

        records = AttendanceRecord.objects.filter(
            student=student,
            status__in=[
                AttendanceRecord.Status.PRESENT,
                AttendanceRecord.Status.LATE,
                AttendanceRecord.Status.LEFT_EARLY,
            ],
        ).select_related('course', 'session').order_by('-session__session_date')

        serializer = AttendanceRecordSerializer(records, many=True)
        return Response(serializer.data)


class StudentAttendanceByCourseView(APIView):
    """GET /api/v1/student/attendance/{course_id}/ — Attendance for a specific course."""
    permission_classes = [IsStudent]

    def get(self, request, course_id):
        from apps.attendance.models import AttendanceRecord
        from apps.attendance.serializers import AttendanceRecordSerializer

        student = getattr(request.user, 'student_profile', None)
        if not student:
            return Response({'detail': 'Student profile not found.'}, status=404)

        records = AttendanceRecord.objects.filter(
            student=student,
            course_id=course_id,
            status__in=[
                AttendanceRecord.Status.PRESENT,
                AttendanceRecord.Status.LATE,
                AttendanceRecord.Status.LEFT_EARLY,
            ],
        ).select_related('course', 'session').order_by('-session__session_date')

        # Calculate attendance summary
        from apps.sessions.models import AttendanceSession
        total_sessions = AttendanceSession.objects.filter(
            course_id=course_id,
            status__in=['approved', 'finalized', 'closed']
        ).count()

        attended = sum(
            1 for r in records
            if r.status in (AttendanceRecord.Status.PRESENT, AttendanceRecord.Status.LATE)
        )
        rate = round((attended / total_sessions * 100) if total_sessions > 0 else 0, 1)

        return Response({
            'course_id': str(course_id),
            'total_sessions': total_sessions,
            'attended': attended,
            'attendance_rate': rate,
            'records': AttendanceRecordSerializer(records, many=True).data,
        })


class StudentNotificationsView(APIView):
    """GET /api/v1/student/notifications/ — Student notifications."""
    permission_classes = [IsStudent]

    def get(self, request):
        from apps.notifications.models import Notification
        from apps.notifications.serializers import NotificationSerializer

        notifications = Notification.objects.filter(
            recipient=request.user
        ).order_by('-created_at')[:50]

        return Response(NotificationSerializer(notifications, many=True).data)


class StudentMarkNotificationReadView(APIView):
    """PATCH /api/v1/student/notifications/{id}/read/"""
    permission_classes = [IsStudent]

    def patch(self, request, pk):
        from apps.notifications.models import Notification

        try:
            notification = Notification.objects.get(pk=pk, recipient=request.user)
        except Notification.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)

        notification.is_read = True
        notification.read_at = timezone.now()
        notification.save()
        return Response({'id': str(notification.id), 'is_read': True})


class StudentTimetableView(APIView):
    """GET /api/v1/student/timetable/ — Student's timetable."""
    permission_classes = [IsStudent]

    def get(self, request):
        from apps.timetables.models import Timetable
        from apps.timetables.serializers import TimetableSerializer
        from apps.courses.models import CourseRegistration

        student = getattr(request.user, 'student_profile', None)
        if not student:
            return Response({'detail': 'Student profile not found.'}, status=404)

        course_ids = CourseRegistration.objects.filter(
            student=student
        ).values_list('course_id', flat=True)

        timetables = Timetable.objects.filter(
            course_id__in=course_ids,
            is_active=True
        ).select_related('course', 'lecturer')

        return Response(TimetableSerializer(timetables, many=True).data)


class StudentActiveSessionsView(APIView):
    """GET /api/v1/student/active-sessions/ — Active sessions for student's courses."""
    permission_classes = [IsStudent]

    def get(self, request):
        from apps.sessions.models import AttendanceSession
        from apps.sessions.serializers import AttendanceSessionSerializer
        from apps.courses.models import CourseRegistration

        student = getattr(request.user, 'student_profile', None)
        if not student:
            return Response({'detail': 'Student profile not found.'}, status=404)

        course_ids = CourseRegistration.objects.filter(
            student=student
        ).values_list('course_id', flat=True)

        active_sessions = AttendanceSession.objects.filter(
            course_id__in=course_ids,
            status='active'
        ).select_related('course', 'lecturer')

        return Response(AttendanceSessionSerializer(active_sessions, many=True).data)


class StudentAttendanceStatusView(APIView):
    """GET /api/v1/student/attendance-status/{session_id}/ — Student's status in a session."""
    permission_classes = [IsStudent]

    def get(self, request, session_id):
        from apps.attendance.models import AttendanceRecord

        student = getattr(request.user, 'student_profile', None)
        if not student:
            return Response({'detail': 'Student profile not found.'}, status=404)

        try:
            record = AttendanceRecord.objects.get(
                session_id=session_id,
                student=student
            )
            return Response({
                'session_id': str(session_id),
                'status': record.status,
                'first_seen_at': record.first_seen_at,
                'last_seen_at': record.last_seen_at,
                'updated_at': record.updated_at,
                'attendance_percentage': record.attendance_percentage,
                'is_overridden': record.is_overridden,
            })
        except AttendanceRecord.DoesNotExist:
            return Response({
                'session_id': str(session_id),
                'status': 'not_recorded',
                'message': 'No attendance record found for this session.',
            })
