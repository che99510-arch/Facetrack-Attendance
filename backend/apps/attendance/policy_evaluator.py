"""
PolicyEvaluator — maps PresenceResult + AttendancePolicy → AttendanceRecord.Status.

Pure function, no database access.
"""
from __future__ import annotations
from datetime import datetime
from typing import Optional
from .interval_engine import PresenceResult


def evaluate_status(
    result: PresenceResult,
    policy,                     # AttendancePolicy instance or duck-typed equivalent
    session_start: datetime,
    session_end: Optional[datetime],
    has_pending_verification: bool = False,
) -> str:
    """
    Return one of:
        'present', 'late', 'absent', 'left_early', 'pending_verification'

    Decision order (spec §11):
    1. Any unverified low-confidence observation → pending_verification
    2. No valid presence at all → absent
    3. First arrival after late_threshold → late
    4. Last seen before (session_end - early_departure) → left_early
    5. Presence ratio below min_presence_ratio → absent
    6. Otherwise → present
    """
    if has_pending_verification:
        return 'pending_verification'

    if result.attended_seconds == 0 or result.first_seen_at is None:
        return 'absent'

    session_duration = result.eligible_seconds
    if session_duration <= 0:
        return 'absent'

    # Presence ratio check
    ratio = result.attended_seconds / session_duration
    if ratio < policy.min_presence_ratio:
        return 'absent'

    # Late arrival
    from datetime import timedelta
    late_cutoff = session_start + timedelta(minutes=policy.late_threshold_minutes)
    if result.first_seen_at > late_cutoff:
        return 'late'

    # Early departure (only meaningful if session end is known)
    if session_end is not None:
        early_cutoff = session_end - timedelta(minutes=policy.early_departure_minutes)
        if result.last_seen_at < early_cutoff:
            return 'left_early'

    return 'present'
