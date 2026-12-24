"""
Data Processing Agreement (DPA) acknowledgement — Phase C7-D.

Each institution acknowledges the FaceTrack DPA version it is operating
under. The acknowledgement is recorded on ``InstitutionSettings``
(dpa_acknowledged / dpa_acknowledged_at / dpa_acknowledged_by / dpa_version)
and audited. A newer DPA version invalidates the acknowledgement until the
institution re-acknowledges.

This is an operational acknowledgement record, not a legal instrument.
"""
from __future__ import annotations

# Bump when the DPA wording changes; acknowledged institutions must re-ack.
DPA_VERSION = '1.0'

DPA_SUMMARY = (
    'FaceTrack processes student biometric templates on behalf of the '
    'institution for attendance recognition only. The institution is the '
    'data controller: it obtains consent, sets retention periods, and handles '
    'data-subject requests. FaceTrack encrypts templates at rest, deletes '
    'enrollment photos after template generation, and never shares templates '
    'across institutions.'
)

DPA_CLAUSES = [
    'Purpose limitation: biometric templates are used solely for attendance recognition.',
    'Storage limitation: retention periods are configured per institution and enforced by automated purge tasks.',
    'Security: templates are encrypted at rest (Fernet/AES-128-CBC + HMAC) and never returned by API.',
    'Data-subject rights: students can withdraw consent (deleting their template with a receipt) and export their data.',
    'No cross-institution sharing: templates are scoped to the institution that collected them.',
    'Breach notification: the institution is notified of security incidents affecting its data.',
]


def dpa_payload():
    return {
        'version': DPA_VERSION,
        'summary': DPA_SUMMARY,
        'clauses': DPA_CLAUSES,
    }


def acknowledge_dpa(settings_obj, user, version: str | None = None):
    """Record DPA acknowledgement on InstitutionSettings. Returns settings."""
    from django.utils import timezone
    from apps.audit.services import AuditService

    target = version or DPA_VERSION
    if target != DPA_VERSION:
        raise ValueError(
            f'DPA version mismatch: current is {DPA_VERSION}, got {target}.')
    settings_obj.dpa_acknowledged = True
    settings_obj.dpa_acknowledged_at = timezone.now()
    settings_obj.dpa_acknowledged_by = user
    settings_obj.dpa_version = target
    settings_obj.save(update_fields=[
        'dpa_acknowledged', 'dpa_acknowledged_at',
        'dpa_acknowledged_by', 'dpa_version'])
    AuditService.log(
        user=user, action='dpa_acknowledged',
        resource_type='institution_settings',
        resource_id=str(settings_obj.institution_id),
        new_value={'dpa_version': target})
    return settings_obj
