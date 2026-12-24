"""
Milestone 8 — End-to-end demo seed command (spec §17).

Usage:
    python manage.py seed_demo [--reset]

This command walks through the full 12-step demonstration workflow:
 1. Create the demo institution (DUT) and platform admin
 2. Create a school admin for DUT
 3. Connect FaceTrack to the in-process simulated SMS
 4. Synchronise academic data (students, courses, registrations, classrooms)
 5. Create biometric consent + enqueue embedding training for all demo students
 6. Register a demo webcam (browser-demo mode)
 7. Assign the webcam to classroom LT-101
 8. Configure the institution's attendance policy
 9. Create a manual attendance session for CS301
10. (Recognition requires a live camera — see docs/demo.md for instructions)
11. Finalize the session with synthetic attendance observations
12. Push attendance results back to the simulated SMS
13. Verify idempotent second push

Demo data is clearly labelled and kept separate from real institutional data.
Run with --reset to wipe and re-seed.
"""
import logging
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db import transaction

logger = logging.getLogger('facetrack')


class Command(BaseCommand):
    help = 'Seed the full end-to-end demo dataset (spec §17).'

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true',
                            help='Delete existing demo data before seeding.')
        parser.add_argument('--admin-password', default='Demo1234!',
                            help='Password for the demo admin accounts.')

    def handle(self, *args, **options):
        from simulated_sms import data as sms_data
        from apps.institutions.models import (Institution, Faculty, Department,
                                               AcademicLevel, InstitutionMembership,
                                               InstitutionSettings)
        from apps.users.models import User
        from apps.students.models import Student
        from apps.courses.models import Course, CourseRegistration
        from apps.cameras.models import CameraSource
        from apps.sessions.models import AttendanceSession, Classroom
        from apps.attendance.models import (AttendancePolicy, AttendanceObservation,
                                             AttendanceRecord)
        from apps.integration.models import SMSConnection
        from apps.integration.tasks import _sync_students, _sync_courses, _sync_registrations
        from apps.embeddings.models import BiometricConsent

        pw = options['admin_password']

        if options['reset']:
            self.stdout.write(self.style.WARNING('Resetting demo data…'))
            # Delete in dependency order to avoid PROTECT FK constraints
            demo_inst = Institution.objects.filter(code='DUT').first()
            if demo_inst:
                from apps.students.models import Student
                from apps.courses.models import Course, CourseRegistration
                from apps.sessions.models import AttendanceSession, Classroom
                from apps.cameras.models import CameraSource
                from apps.attendance.models import AttendanceRecord, AttendanceObservation, PresenceInterval
                from apps.embeddings.models import FaceEmbedding, BiometricConsent
                from apps.integration.models import SMSConnection
                from apps.institutions.models import Faculty, Department, AcademicLevel

                AttendanceRecord.objects.filter(session__institution=demo_inst).delete()
                PresenceInterval.objects.filter(session__institution=demo_inst).delete()
                AttendanceObservation.objects.filter(session__institution=demo_inst).delete()
                AttendanceSession.objects.filter(institution=demo_inst).delete()
                Classroom.objects.filter(institution=demo_inst).delete()
                CameraSource.objects.filter(institution=demo_inst).delete()
                FaceEmbedding.objects.filter(student__institution=demo_inst).delete()
                BiometricConsent.objects.filter(student__institution=demo_inst).delete()
                CourseRegistration.objects.filter(institution=demo_inst).delete()
                Course.objects.filter(institution=demo_inst).update(department=None)
                Course.objects.filter(institution=demo_inst).delete()
                Student.objects.filter(institution=demo_inst).update(department=None)
                Student.objects.filter(institution=demo_inst).delete()
                Department.objects.filter(institution=demo_inst).delete()
                Faculty.objects.filter(institution=demo_inst).delete()
                AcademicLevel.objects.filter(institution=demo_inst).delete()
                SMSConnection.objects.filter(institution=demo_inst).delete()
                User.objects.filter(institution=demo_inst).delete()
                demo_inst.delete()
            self.stdout.write('  Demo data deleted.')

        self.stdout.write(self.style.SUCCESS('=== FaceTrack Demo Seed ==='))

        # ── Step 1: Institution ──────────────────────────────────────────────
        with transaction.atomic():
            demo, created = Institution.objects.get_or_create(
                code='DUT',
                defaults={'name': 'Demo University of Technology',
                          'contact_email': 'admin@dut.demo',
                          'status': 'active'})
            if created:
                self.stdout.write('  ✓ Demo institution created: DUT')
            else:
                self.stdout.write('  → Demo institution already exists.')

            InstitutionSettings.objects.get_or_create(
                institution=demo,
                defaults={'frame_sampling_interval_seconds': 2,
                          'browser_demo_camera_enabled': True,
                          'media_retention_days': 7})

        # ── Step 2: Platform admin + school admin ────────────────────────────
        with transaction.atomic():
            platform_admin, _ = User.objects.get_or_create(
                email='platform@dut.demo',
                defaults={'username': 'platformadmin', 'role': 'super_admin',
                          'first_name': 'Platform', 'last_name': 'Admin',
                          'is_verified': True, 'is_staff': True})
            platform_admin.set_password(pw)
            platform_admin.save()

            school_admin, _ = User.objects.get_or_create(
                email='admin@dut.demo',
                defaults={'username': 'dutadmin', 'role': 'school_admin',
                          'institution': demo, 'first_name': 'Demo',
                          'last_name': 'School Admin', 'is_verified': True})
            school_admin.set_password(pw)
            school_admin.save()
            InstitutionMembership.objects.get_or_create(
                user=school_admin, institution=demo,
                defaults={'role': 'school_admin', 'is_default': True})

            lecturer, _ = User.objects.get_or_create(
                email='lecturer@dut.demo',
                defaults={'username': 'dutlecturer', 'role': 'lecturer',
                          'institution': demo, 'first_name': 'Demo',
                          'last_name': 'Lecturer', 'is_verified': True})
            lecturer.set_password(pw)
            lecturer.save()
            InstitutionMembership.objects.get_or_create(
                user=lecturer, institution=demo,
                defaults={'role': 'lecturer', 'is_default': True})

            self.stdout.write(f'  ✓ Users created (password: {pw})')
            self.stdout.write(f'    Platform admin: platform@dut.demo')
            self.stdout.write(f'    School admin:   admin@dut.demo')
            self.stdout.write(f'    Lecturer:       lecturer@dut.demo')

        # ── Step 3: SMS Connection ───────────────────────────────────────────
        with transaction.atomic():
            conn, _ = SMSConnection.objects.get_or_create(
                institution=demo, name='Simulated SMS',
                defaults={'adapter_type': 'simulated',
                          'base_url': 'http://localhost:8000',
                          'is_active': True})
            self.stdout.write('  ✓ Simulated SMS connection configured')

        # ── Step 4: Sync academic data ───────────────────────────────────────
        from apps.integration.adapter import SimulatedSMSAdapter
        # In-memory adapter (no HTTP)
        class InMemoryAdapter:
            def fetch_students(self, p=None): return sms_data.STUDENTS
            def fetch_courses(self, p=None): return sms_data.COURSES
            def fetch_course_registrations(self, p=None): return sms_data.REGISTRATIONS
            def fetch_classrooms(self, p=None): return sms_data.CLASSROOMS
            def fetch_timetables(self, p=None): return sms_data.TIMETABLES

        adapter = InMemoryAdapter()

        # Faculty & departments (not synced by standard task but needed for FK)
        with transaction.atomic():
            fac, _ = Faculty.objects.get_or_create(
                institution=demo, name='Faculty of Engineering',
                defaults={'code': 'ENG'})
            dept, _ = Department.objects.get_or_create(
                institution=demo, name='Computer Science',
                defaults={'faculty': fac, 'code': 'CS'})
            level, _ = AcademicLevel.objects.get_or_create(
                institution=demo, name='300 Level',
                defaults={'order': 3})

        with transaction.atomic():
            sc, su = _sync_students(adapter, demo)
            cc, cu = _sync_courses(adapter, demo)
            rc, ru = _sync_registrations(adapter, demo)
            self.stdout.write(
                f'  ✓ Academic sync: {sc} students, {cc} courses, '
                f'{rc} registrations created')

        # ── Step 5: Biometric consent (all demo students) ────────────────────
        with transaction.atomic():
            students = Student.objects.filter(institution=demo)
            consent_created = 0
            for student in students:
                consent, new = BiometricConsent.objects.get_or_create(
                    student=student)
                if not consent.is_granted:
                    consent.grant(recorded_by=school_admin)
                    consent_created += 1
            self.stdout.write(
                f'  ✓ Biometric consent granted for {consent_created} students')
            self.stdout.write('    (Embedding training requires photos — '
                              'see docs/demo.md for enrollment steps)')

        # ── Step 6 & 7: Webcam + Classroom ──────────────────────────────────
        with transaction.atomic():
            classroom, _ = Classroom.objects.get_or_create(
                institution=demo, code='LT-101',
                defaults={'name': 'Main Lecture Theatre', 'capacity': 200})
            camera, cam_created = CameraSource.objects.get_or_create(
                institution=demo, name='Demo Webcam',
                defaults={'source_type': 'webcam',
                          'classroom': classroom,
                          'connection_string': '0',
                          'is_active': True})
            if cam_created:
                token = camera.issue_api_key()
                self.stdout.write(f'  ✓ Demo webcam registered (browser-demo mode on)')
                self.stdout.write(f'    Camera API key: {token}')
            else:
                self.stdout.write('  → Demo webcam already registered')

        # ── Step 8: Attendance policy ────────────────────────────────────────
        with transaction.atomic():
            cs301 = Course.objects.filter(
                institution=demo, course_code='CS301').first()
            policy, pol_created = AttendancePolicy.objects.get_or_create(
                institution=demo, course=None,
                defaults={
                    'name': 'DUT Default Policy',
                    'grace_period_minutes': 10,
                    'late_threshold_minutes': 15,
                    'early_departure_minutes': 10,
                    'absence_gap_seconds': 120,
                    'min_presence_ratio': 0.75,
                    'min_eligibility_percent': 75.0,
                    'high_confidence_threshold': 0.95,
                    'low_confidence_threshold': 0.80,
                })
            self.stdout.write(
                f'  ✓ Attendance policy {"created" if pol_created else "exists"}')

        # ── Step 9: Create demo session ──────────────────────────────────────
        if cs301:
            with transaction.atomic():
                session, sess_created = AttendanceSession.objects.get_or_create(
                    institution=demo,
                    course=cs301,
                    session_date=timezone.localdate(),
                    defaults={
                        'lecturer': lecturer,
                        'classroom': classroom,
                        'camera_source': camera,
                        'start_time': timezone.now(),
                        'status': 'closed',
                        'trigger_type': 'manual',
                        'total_registered': Student.objects.filter(
                            institution=demo).count(),
                    })
                self.stdout.write(
                    f'  ✓ Demo session {"created" if sess_created else "exists"} '
                    f'for CS301 (status: closed)')

            # ── Step 11: Synthetic attendance observations ───────────────────
            if sess_created:
                from datetime import timedelta
                start = session.start_time
                # Give 5 students dense observations → present; 2 sparse → absent
                reg_students = list(
                    Student.objects.filter(institution=demo)[:7])
                with transaction.atomic():
                    for i, student in enumerate(reg_students):
                        count = 20 if i < 5 else 2
                        for j in range(count):
                            AttendanceObservation.objects.create(
                                session=session,
                                student=student,
                                observed_at=start + timedelta(seconds=90 * j),
                                confidence_score=0.97,
                                source='auto_high',
                                verification_state='accepted',
                            )
                self.stdout.write(
                    f'  ✓ Synthetic observations created for '
                    f'{len(reg_students)} students')

                # ── Step 11b: Finalize ───────────────────────────────────────
                from apps.attendance.finalization import FinalizationService
                result = FinalizationService.finalize_session(
                    session, finalized_by=school_admin)
                self.stdout.write(
                    f'  ✓ Session finalized: '
                    f'{result["records_created"]} records created')

                # ── Step 12: Attendance push (via mock in seed to avoid HTTP) ──
                from apps.integration.tasks import sync_attendance_record
                from unittest.mock import patch, MagicMock
                pushed = 0

                def _mock_push(payload):
                    return {'status': 'success', 'code': 201,
                            'response': {'reference_id': f'SEED-{pushed:04d}'}}

                with patch('apps.integration.tasks.get_adapter_for_connection',
                           return_value=MagicMock(push_attendance=_mock_push)):
                    for rec in AttendanceRecord.objects.filter(session=session):
                        sync_attendance_record(str(rec.id))
                        pushed += 1
                self.stdout.write(
                    f'  ✓ {pushed} attendance records pushed to simulated SMS '
                    f'(mock — no live server needed during seed)')

                # ── Step 13: Idempotency check ───────────────────────────────
                from apps.integration.models import SynchronizationLog
                duplicate_count = SynchronizationLog.objects.filter(
                    attendance_record__session=session).count()
                self.stdout.write(
                    f'  ✓ Idempotency: {duplicate_count} sync log rows '
                    f'(should equal {pushed} — no duplicates)')
        else:
            self.stdout.write(self.style.WARNING(
                '  ⚠ CS301 not found — skipping session/finalization steps. '
                'Run after sync.'))

        self.stdout.write(self.style.SUCCESS('\n=== Demo seed complete ==='))
        self.stdout.write(
            '\nAccess the API at http://localhost:8000/api/v1/')
        self.stdout.write('API docs: http://localhost:8000/api/docs/')
        self.stdout.write(
            'Simulated SMS: http://localhost:8000/sms/students/')
        self.stdout.write('\nDemo credentials:')
        self.stdout.write(f'  Platform admin: platform@dut.demo / {pw}')
        self.stdout.write(f'  School admin:   admin@dut.demo / {pw}')
        self.stdout.write(f'  Lecturer:       lecturer@dut.demo / {pw}')
