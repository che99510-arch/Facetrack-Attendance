from .celery import app as celery_app
from . import db_sqlite  # noqa: F401  (registers SQLite PRAGMA receiver)

__all__ = ('celery_app',)
