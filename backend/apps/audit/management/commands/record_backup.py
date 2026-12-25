"""
Record a verified backup run.

Operators run the database dump + media snapshot from
``docs/deployment.md`` §Backup Strategy, verify the artifacts, then::

    python manage.py record_backup --scope full --location s3://.../2026-12-24/ \\
        --size-bytes 123456789 --checksum-sha256 abc... --note "nightly cron"

The platform health endpoint (/api/v1/platform/health/) surfaces the
latest run and flags stale/failed backups.
"""
from django.core.management.base import BaseCommand

from apps.audit.models import BackupLog, SystemAuditLog


class Command(BaseCommand):
    help = 'Record a verified platform backup run in the immutable backup log.'

    def add_arguments(self, parser):
        parser.add_argument('--scope', default='full',
                            choices=['full', 'database', 'media'])
        parser.add_argument('--status', default='verified',
                            choices=['verified', 'failed'])
        parser.add_argument('--location', default='',
                            help='Artifact locator (path/URI), never a secret')
        parser.add_argument('--size-bytes', type=int, default=None)
        parser.add_argument('--checksum-sha256', default='')
        parser.add_argument('--note', default='')

    def handle(self, *args, **options):
        log = BackupLog.objects.create(
            scope=options['scope'],
            status=options['status'],
            location=options['location'][:500],
            size_bytes=options['size_bytes'],
            checksum_sha256=options['checksum_sha256'][:64],
            note=options['note'][:500],
        )
        SystemAuditLog.objects.create(
            action='BACKUP_RECORDED',
            resource_type='backup_log',
            resource_id=str(log.id),
            new_value={'scope': log.scope, 'status': log.status,
                       'size_bytes': log.size_bytes},
        )
        self.stdout.write(self.style.SUCCESS(
            f'Recorded {log.scope} backup ({log.status}) at {log.created_at}'))
