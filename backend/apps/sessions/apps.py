from django.apps import AppConfig


class SessionsConfig(AppConfig):
    # Avoid colliding with django.contrib.sessions (label 'sessions').
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.sessions'
    label = 'attendance_sessions'
