"""
Celery Beat periodic task schedule.
"""
from celery.schedules import crontab

BEAT_SCHEDULE = {
    # Check timetable and auto-open sessions every minute
    'check-and-open-sessions': {
        'task': 'apps.recognition.tasks.check_and_open_sessions',
        'schedule': 60.0,
    },
    # Auto-close expired sessions every 5 minutes
    'auto-close-expired-sessions': {
        'task': 'apps.recognition.tasks.auto_close_expired_sessions',
        'schedule': 300.0,
    },
    # Clean up reviewed unknown-face snapshots nightly at 02:00 UTC
    'cleanup-unknown-face-snapshots': {
        'task': 'apps.embeddings.tasks.cleanup_unknown_face_snapshots',
        'schedule': crontab(hour=2, minute=0),
    },
    # Send attendance eligibility warnings nightly at 06:00 UTC
    'check-eligibility-warnings': {
        'task': 'apps.notifications.tasks.check_and_send_eligibility_warnings',
        'schedule': crontab(hour=6, minute=0),
    },
    # Flag cameras whose edge-agent heartbeat has gone stale (every minute)
    'mark-stale-cameras-offline': {
        'task': 'apps.cameras.tasks.mark_stale_cameras_offline',
        'schedule': 60.0,
    },
    # Phase C7-C: purge attendance records older than institution retention
    'purge-expired-attendance': {
        'task': 'apps.embeddings.retention.purge_expired_attendance',
        'schedule': crontab(hour=3, minute=30),
    },
    # Phase C7-C: erase personal data of inactive students past retention
    'purge-inactive-student-data': {
        'task': 'apps.embeddings.retention.purge_inactive_student_data',
        'schedule': crontab(hour=4, minute=0),
    },
    # Flag face templates older than one academic year for re-enrollment
    'flag-stale-embeddings': {
        'task': 'apps.embeddings.bulk_tasks.flag_stale_embeddings',
        'schedule': crontab(day_of_month=1, hour=3, minute=0),
    },
}
