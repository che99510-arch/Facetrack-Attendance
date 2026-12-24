"""
FaceTrack Celery Configuration
"""
import os
from celery import Celery
from django.conf import settings

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'facetrack.settings.development')

app = Celery('facetrack')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks(lambda: settings.INSTALLED_APPS)

# Task routing
app.conf.task_routes = {
    'apps.recognition.tasks.*': {'queue': 'recognition'},
    'apps.embeddings.tasks.*': {'queue': 'recognition'},
    'apps.embeddings.bulk_tasks.run_bulk_enrollment_task': {'queue': 'recognition'},
    'apps.embeddings.bulk_tasks.flag_stale_embeddings': {'queue': 'notifications'},
    'apps.integration.tasks.*': {'queue': 'sync'},
    'apps.notifications.tasks.*': {'queue': 'notifications'},
    'apps.embeddings.tasks.delete_enrollment_photos': {'queue': 'retention'},
    'apps.embeddings.tasks.cleanup_unknown_face_snapshots': {'queue': 'retention'},
    '*': {'queue': 'default'},
}

@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f'Request: {self.request!r}')
