"""
Data migration: align pre-Stage-3 institution statuses with the new lifecycle.

- legacy ``trial``      → ``trial_active``
- legacy ``active``     → ``active`` (unchanged — paid/active tenants)
- ``pending_verification`` / ``intake`` → ``pending_approval`` for institutions
  that already verified their email, otherwise left as ``intake``.

Institutions that were already verified by the old C3 flow (verified_at set)
are treated as having passed the proof step: their application row (if
created) is marked accordingly so the platform console shows them correctly.
No rows are deleted and no columns are dropped.
"""
from django.db import migrations


def forwards(apps, schema_editor):
    Institution = apps.get_model('institutions', 'Institution')
    InstitutionApplication = apps.get_model('institutions', 'InstitutionApplication')

    Institution.objects.filter(status='trial').update(status='trial_active')

    for inst in Institution.objects.filter(
            status__in=['pending_verification', 'intake']).iterator():
        if inst.verified_at:
            inst.status = 'pending_approval'
            inst.save(update_fields=['status'])
        else:
            inst.status = 'intake'
            inst.save(update_fields=['status'])

    # Backfill an application row for institutions that predate the lifecycle
    # so the platform console can show and approve them.
    for inst in Institution.objects.filter(
            status__in=['pending_approval', 'proof_verified', 'approved',
                        'trial_active', 'active', 'rejected', 'suspended',
                        'expired']).iterator():
        if InstitutionApplication.objects.filter(institution=inst).exists():
            continue
        status_map = {
            'pending_approval': 'pending_approval',
            'proof_verified': 'proof_verified',
            'approved': 'approved',
            'trial_active': 'trial_active',
            'active': 'trial_active',
            'rejected': 'rejected',
            'suspended': 'suspended',
            'expired': 'expired',
        }
        InstitutionApplication.objects.create(
            institution=inst,
            applicant_email=inst.contact_email or '',
            status=status_map.get(inst.status, 'pending_approval'),
            proof_method='manual' if inst.verified_at else '',
            email_domain=(inst.contact_email.split('@')[-1]
                          if '@' in (inst.contact_email or '') else ''),
            email_domain_verified=bool(inst.verified_at),
            proof_verified_at=inst.verified_at,
            trial_ends_at=inst.trial_ends_at,
        )


def backwards(apps, schema_editor):
    Institution = apps.get_model('institutions', 'Institution')
    Institution.objects.filter(status='trial_active').update(status='trial')
    Institution.objects.filter(status='intake').update(
        status='pending_verification')


class Migration(migrations.Migration):

    dependencies = [
        ('institutions', '0006_alter_institution_status_proofcode_dparecord_and_more'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
