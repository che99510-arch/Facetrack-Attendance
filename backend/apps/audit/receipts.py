"""
Versioned Session Attendance Receipt Service (Phase 4 & Phase 6 — Compliance).

Issues an immutable, canonical-JSON SHA-256 hashed & cryptographically signed
receipt (Ed25519 or HMAC-SHA256) whenever a session is finalized (v1) and
re-versions it whenever a manual override modifies a record in that session
(v2, v3, ...) with ``supersedes_receipt`` / ``supersedes_receipt_id`` lineage.
"""
import base64
import hashlib
import hmac
import json
import logging
import uuid
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

logger = logging.getLogger('facetrack')

SUPPORTED_ALGORITHMS = ('Ed25519', 'HMAC-SHA256')


def _receipt_number(version: int) -> str:
    stamp = timezone.now().strftime('%Y%m%d')
    short = uuid.uuid4().hex[:8].upper()
    return f'RCP-{stamp}-V{version}-{short}'


def _canonical_json_bytes(payload: dict) -> bytes:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(',', ':'),
        ensure_ascii=True,
        default=str,
    ).encode('utf-8')


def _hmac_secret_bytes() -> bytes:
    configured = getattr(settings, 'FACETRACK_RECEIPT_HMAC_SECRET', '')
    if configured:
        return str(configured).encode('utf-8')
    return str(getattr(settings, 'SECRET_KEY', 'facetrack-receipt-secret')).encode('utf-8')


def _load_or_derive_ed25519_private_key() -> Ed25519PrivateKey:
    """
    Load configured Ed25519 private key (PEM or raw base64 32-byte seed) if set,
    otherwise deterministically derive a 32-byte Ed25519 seed from SECRET_KEY
    using domain-separated SHA-256 (local development / test fallback only).

    Supports both literal and ``\\n``-escaped PEM strings (for Render env vars).
    If ``FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM`` is explicitly set but malformed,
    raises ``ValueError`` without leaking key material.
    """
    configured = getattr(settings, 'FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM', '')
    if configured and str(configured).strip():
        raw_cfg = str(configured).strip()
        if 'BEGIN' in raw_cfg:
            pem_text = raw_cfg.replace('\\n', '\n')
            try:
                key = serialization.load_pem_private_key(pem_text.encode('utf-8'), password=None)
            except Exception as exc:
                raise ValueError(
                    'Configured FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM is not a valid unencrypted PEM private key.'
                ) from exc
            if not isinstance(key, Ed25519PrivateKey):
                raise ValueError(
                    'Configured FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM must be an Ed25519 private key.'
                )
            return key
        try:
            seed = base64.b64decode(raw_cfg, validate=True)
        except Exception as exc:
            raise ValueError(
                'Configured FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM is neither PEM nor valid base64.'
            ) from exc
        if len(seed) < 32:
            raise ValueError(
                'Configured FACETRACK_RECEIPT_ED25519_PRIVATE_KEY_PEM decoded seed must be at least 32 bytes.'
            )
        return Ed25519PrivateKey.from_private_bytes(seed[:32])

    secret = str(getattr(settings, 'SECRET_KEY', 'facetrack-receipt-secret'))
    seed = hashlib.sha256(f'facetrack:ed25519:session-receipt:v1:{secret}'.encode('utf-8')).digest()
    return Ed25519PrivateKey.from_private_bytes(seed)


def _ed25519_key_id(pub_key: Ed25519PublicKey) -> str:
    raw_pub = pub_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return 'ed25519:' + hashlib.sha256(raw_pub).hexdigest()[:16]


def _hmac_key_id() -> str:
    fp = hashlib.sha256(_hmac_secret_bytes()).hexdigest()[:16]
    return f'hmac-sha256:{fp}'


def _normalize_algorithm(algorithm: str | None = None) -> str:
    raw = (algorithm or getattr(settings, 'FACETRACK_RECEIPT_SIGNING_ALGORITHM', 'Ed25519') or 'Ed25519').strip()
    low = raw.lower()
    if low in ('ed25519', 'ed-25519'):
        return 'Ed25519'
    if low in ('hmac-sha256', 'hmac_sha256', 'hmac'):
        return 'HMAC-SHA256'
    return 'Ed25519'


def compute_canonical_hash(payload: dict) -> str:
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()


def _compute_hash_and_sig(payload: dict, algorithm: str | None = None) -> tuple[str, str, str, str, str]:
    """
    Returns (canonical_hash, signature, signature_algorithm, signing_key_id, public_key_pem).
    """
    raw = _canonical_json_bytes(payload)
    canonical_hash = hashlib.sha256(raw).hexdigest()
    alg = _normalize_algorithm(algorithm)

    if alg == 'Ed25519':
        priv = _load_or_derive_ed25519_private_key()
        pub = priv.public_key()
        sig_bytes = priv.sign(raw)
        sig_b64 = base64.b64encode(sig_bytes).decode('ascii')
        pub_pem = pub.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode('ascii')
        key_id = _ed25519_key_id(pub)
        return canonical_hash, sig_b64, 'Ed25519', key_id, pub_pem

    # HMAC-SHA256
    secret = _hmac_secret_bytes()
    sig_hex = hmac.new(secret, raw, hashlib.sha256).hexdigest()
    return canonical_hash, sig_hex, 'HMAC-SHA256', _hmac_key_id(), ''


def build_session_canonical_payload(
    session,
    *,
    receipt_number: str,
    version: int,
    receipt_type: str,
    supersedes_receipt_id: str = '',
    reason: str = '',
    override_record=None,
) -> dict:
    """Construct the deterministic canonical JSON payload for a session receipt."""
    from apps.attendance.models import AttendanceRecord
    from apps.sessions.models import SessionRosterSnapshot

    records = list(
        AttendanceRecord.objects.filter(session=session)
        .select_related('student')
        .order_by('student__student_id', 'anonymized_label', 'id')
    )
    frozen_count = SessionRosterSnapshot.objects.filter(session=session).count()

    status_counts = {'present': 0, 'late': 0, 'absent': 0, 'left_early': 0, 'pending_verification': 0}
    record_entries = []
    for rec in records:
        if rec.status in status_counts:
            status_counts[rec.status] += 1
        student_code = (
            rec.student.student_id if rec.student_id
            else (rec.anonymized_label or '')
        )
        record_entries.append({
            'record_id': str(rec.id),
            'student_id': str(rec.student_id) if rec.student_id else None,
            'student_code': student_code,
            'is_anonymized': bool(getattr(rec, 'is_anonymized', False)),
            'status': rec.status,
            'attendance_percentage': round(float(rec.attendance_percentage or 0.0), 2),
            'is_overridden': bool(rec.is_overridden),
        })

    payload = {
        'receipt_number': receipt_number,
        'receipt_type': receipt_type,
        'version': version,
        'supersedes_receipt_id': str(supersedes_receipt_id or ''),
        'institution_id': str(session.institution_id),
        'session_id': str(session.id),
        'course_code': session.course.course_code if session.course_id else '',
        'session_date': str(session.session_date),
        'session_status': session.status,
        'frozen_roster_count': frozen_count or session.total_registered,
        'status_counts': status_counts,
        'records': record_entries,
        'reason': reason or '',
    }
    if override_record is not None:
        payload['override_record_id'] = str(override_record.id)
        payload['override_student_code'] = (
            override_record.student.student_id if override_record.student_id
            else (override_record.anonymized_label or '')
        )
    return payload


class SessionReceiptService:
    """Creates, re-versions, and cryptographically verifies immutable SessionReceipt records."""

    @staticmethod
    @transaction.atomic
    def issue_receipt(
        session,
        *,
        receipt_type: str = 'session_finalization',
        issued_by=None,
        reason: str = '',
        override_record=None,
        request=None,
        algorithm: str | None = None,
    ):
        from apps.audit.models import SessionReceipt
        from apps.audit.services import AuditService

        previous = (
            SessionReceipt.objects.select_for_update()
            .filter(session=session, is_current=True)
            .order_by('-version', '-created_at')
            .first()
        )
        if previous is None:
            previous = (
                SessionReceipt.objects.filter(session=session)
                .order_by('-version', '-created_at')
                .first()
            )

        next_version = (previous.version + 1) if previous else 1
        if previous and previous.is_current:
            previous.is_current = False
            previous.save(update_fields=['is_current'])

        rcpt_num = _receipt_number(next_version)
        supersedes_id = str(previous.id) if previous else ''

        payload = build_session_canonical_payload(
            session,
            receipt_number=rcpt_num,
            version=next_version,
            receipt_type=receipt_type,
            supersedes_receipt_id=supersedes_id,
            reason=reason,
            override_record=override_record,
        )
        canonical_hash, signature, alg, signing_key_id, public_key_pem = _compute_hash_and_sig(
            payload, algorithm=algorithm
        )

        receipt = SessionReceipt.objects.create(
            institution=session.institution,
            session=session,
            receipt_number=rcpt_num,
            receipt_type=receipt_type,
            version=next_version,
            supersedes_receipt=previous,
            canonical_payload=payload,
            canonical_hash=canonical_hash,
            signature=signature,
            signature_algorithm=alg,
            signing_key_id=signing_key_id,
            public_key_pem=public_key_pem,
            is_current=True,
            issued_by=issued_by if (issued_by and getattr(issued_by, 'is_authenticated', False)) else None,
            reason=reason or '',
        )

        action = 'SESSION_RECEIPT_REVERSIONED' if previous else 'SESSION_RECEIPT_ISSUED'
        AuditService.log(
            user=issued_by if (issued_by and getattr(issued_by, 'is_authenticated', False)) else None,
            action=action,
            resource_type='session_receipt',
            resource_id=str(receipt.id),
            old_value={
                'receipt_id': str(previous.id),
                'receipt_number': previous.receipt_number,
                'version': previous.version,
                'canonical_hash': previous.canonical_hash,
            } if previous else None,
            new_value={
                'receipt_number': receipt.receipt_number,
                'receipt_type': receipt.receipt_type,
                'version': receipt.version,
                'signature_algorithm': alg,
                'signing_key_id': signing_key_id,
                'canonical_hash': receipt.canonical_hash,
                'supersedes_receipt_id': supersedes_id,
                'reason': reason or '',
            },
            request=request,
        )
        return receipt

    @staticmethod
    def verify_receipt(receipt) -> dict:
        """
        Recompute canonical JSON SHA-256 hash and verify HMAC-SHA256 or Ed25519 signature.
        Also verifies canonical payload integrity of ``supersedes_receipt_id``.
        """
        payload = receipt.canonical_payload or {}
        raw = _canonical_json_bytes(payload)
        recomputed_hash = hashlib.sha256(raw).hexdigest()
        hash_valid = hmac.compare_digest(recomputed_hash, receipt.canonical_hash or '')

        alg = (receipt.signature_algorithm or 'HMAC-SHA256').strip().lower()
        sig_valid = False
        if alg in ('ed25519', 'ed-25519'):
            try:
                sig_bytes = base64.b64decode(receipt.signature or '')
                if receipt.public_key_pem:
                    pub = serialization.load_pem_public_key(receipt.public_key_pem.encode('utf-8'))
                else:
                    pub = _load_or_derive_ed25519_private_key().public_key()
                pub.verify(sig_bytes, raw)
                sig_valid = True
            except Exception:
                sig_valid = False
        else:
            expected_sig = hmac.new(_hmac_secret_bytes(), raw, hashlib.sha256).hexdigest()
            sig_valid = hmac.compare_digest(expected_sig, receipt.signature or '')

        expected_supersedes = str(receipt.supersedes_receipt_id) if receipt.supersedes_receipt_id else ''
        payload_supersedes = str(payload.get('supersedes_receipt_id') or '')
        lineage_link_valid = (payload_supersedes == expected_supersedes)

        return {
            'receipt_id': str(receipt.id),
            'receipt_number': receipt.receipt_number,
            'version': receipt.version,
            'signature_algorithm': receipt.signature_algorithm,
            'signing_key_id': receipt.signing_key_id,
            'expected_hash': receipt.canonical_hash,
            'recomputed_hash': recomputed_hash,
            'hash_valid': hash_valid,
            'signature_valid': sig_valid,
            'lineage_link_valid': lineage_link_valid,
            'supersedes_receipt_id': expected_supersedes or None,
            'verified': bool(hash_valid and sig_valid and lineage_link_valid),
        }

    @staticmethod
    def verify_chain(receipt) -> dict:
        """
        Walk the full ``supersedes_receipt_id`` lineage chain for ``receipt``'s session
        and verify every link's cryptographic integrity and version continuity.
        """
        from apps.audit.models import SessionReceipt

        all_receipts = list(
            SessionReceipt.objects.filter(
                institution_id=receipt.institution_id,
                session_id=receipt.session_id,
            ).select_related('supersedes_receipt').order_by('version', 'created_at')
        )
        checks = [SessionReceiptService.verify_receipt(r) for r in all_receipts]
        by_id = {str(r.id): r for r in all_receipts}

        chain_valid = len(all_receipts) > 0
        for idx, r in enumerate(all_receipts):
            if r.version != idx + 1:
                chain_valid = False
            if idx == 0 and r.supersedes_receipt_id is not None:
                chain_valid = False
            if idx > 0:
                prev = all_receipts[idx - 1]
                if r.supersedes_receipt_id != prev.id:
                    chain_valid = False
            if not checks[idx]['verified']:
                chain_valid = False

        current_count = sum(1 for r in all_receipts if r.is_current)
        if current_count > 1:
            chain_valid = False

        # Build ancestor chain starting from requested receipt back to root v1
        lineage = []
        cursor = receipt
        seen = set()
        while cursor is not None and str(cursor.id) not in seen:
            seen.add(str(cursor.id))
            lineage.append({
                'id': str(cursor.id),
                'receipt_number': cursor.receipt_number,
                'version': cursor.version,
                'receipt_type': cursor.receipt_type,
                'signature_algorithm': cursor.signature_algorithm,
                'canonical_hash': cursor.canonical_hash,
                'supersedes_receipt_id': (
                    str(cursor.supersedes_receipt_id) if cursor.supersedes_receipt_id else None
                ),
                'is_current': cursor.is_current,
            })
            cursor = by_id.get(str(cursor.supersedes_receipt_id)) if cursor.supersedes_receipt_id else None
        lineage.reverse()

        return {
            'verified': bool(chain_valid and SessionReceiptService.verify_receipt(receipt)['verified']),
            'chain_valid': chain_valid,
            'chain_length': len(all_receipts),
            'current_receipt_id': next((str(r.id) for r in all_receipts if r.is_current), None),
            'lineage': lineage,
            'checks': checks,
        }
