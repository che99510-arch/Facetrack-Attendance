"""
SQLite connection tuning (development mode).

Django 4.2 does not support `init_command` for SQLite (added in 5.1), so the
required pragmas from spec §8 are applied on every new SQLite connection:

- journal_mode=WAL      → concurrent readers during writes
- synchronous=NORMAL    → good durability/speed trade-off for dev
- foreign_keys=ON       → enforce FK constraints at the DB level
"""
from django.db.backends.signals import connection_created
from django.dispatch import receiver


@receiver(connection_created)
def configure_sqlite_connection(sender, connection, **kwargs):
    if connection.vendor != 'sqlite':
        return
    with connection.cursor() as cursor:
        cursor.execute('PRAGMA journal_mode=WAL;')
        cursor.execute('PRAGMA synchronous=NORMAL;')
        cursor.execute('PRAGMA foreign_keys=ON;')
