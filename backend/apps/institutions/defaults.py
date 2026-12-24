"""
Callable defaults for institution-scoped models.

IMPORTANT — migration safety:
This callable is evaluated by Django's schema editor while *other apps'*
AddField operations add their non-nullable `institution` FK columns. At that
moment the `institutions` table only has the columns created by the
institutions migrations that the dependent migration depends on — which may
be OLDER than the latest institutions migration. Therefore:

  1. We must NOT use the Institution ORM class here (it would SELECT every
     column of the *current* model, including columns that do not exist in
     the migration-state database yet → "no such column" errors).
  2. We use raw SQL touching only columns that have existed since
     institutions.0001: id, name, code, status, external_id, contact_email,
     created_at, updated_at.

Used only as a migration/backfill default for pre-tenancy rows: any legacy
row is attached to a dedicated 'UNASSIGNED' bootstrap institution. New code
always sets the institution explicitly.
"""
import uuid


def bootstrap_default_institution():
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT id FROM institutions WHERE code = %s', ['UNASSIGNED'])
        row = cursor.fetchone()
        if row:
            return row[0]

        # Insert with an explicit column list and an explicit UUID so the
        # statement works regardless of which columns later migrations add.
        new_id = uuid.uuid4().hex
        cursor.execute(
            'INSERT INTO institutions '
            '  (id, name, code, status, external_id, contact_email, '
            '   created_at, updated_at) '
            'VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)',
            [new_id,
             'Unassigned (legacy bootstrap)',
             'UNASSIGNED',
             'suspended',
             '',
             ''],
        )
        return new_id
