"""
Live Sample-Session Policy Preview engine.

Evaluates any draft (unsaved) or saved AttendancePolicy parameters against
realistic sample student attendance timelines using the production
IntervalEngine and evaluate_status functions — ZERO database writes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .interval_engine import IntervalEngine, ObservationRecord
from .policy_evaluator import evaluate_status

DEFAULT_POLICY_VALUES: Dict[str, Any] = {
    'grace_period_minutes': 10,
    'late_threshold_minutes': 15,
    'early_departure_minutes': 10,
    'absence_gap_seconds': 120,
    'min_presence_ratio': 0.75,
    'min_eligibility_percent': 75.0,
    'high_confidence_threshold': 0.50,
    'low_confidence_threshold': 0.35,
}

DEFAULT_SAMPLE_SCENARIOS: List[Dict[str, Any]] = [
    {
        'id': 'on_time_full',
        'label': 'On-time, full presence',
        'description': 'Arrives 4 min after start, stays until end, high confidence.',
        'arrive_after_minutes': 4,
        'leave_before_end_minutes': 0,
        'mid_session_gap_minutes': 0,
        'confidence': 0.68,
        'has_pending_verification': False,
        'cumulative_percent': 84.0,
    },
    {
        'id': 'late_arrival',
        'label': 'Late arrival (past threshold)',
        'description': 'Arrives 18 min after start, stays until end, high confidence.',
        'arrive_after_minutes': 18,
        'leave_before_end_minutes': 0,
        'mid_session_gap_minutes': 0,
        'confidence': 0.61,
        'has_pending_verification': False,
        'cumulative_percent': 78.0,
    },
    {
        'id': 'left_early',
        'label': 'Early departure',
        'description': 'Arrives 2 min after start, leaves 18 min before session end.',
        'arrive_after_minutes': 2,
        'leave_before_end_minutes': 18,
        'mid_session_gap_minutes': 0,
        'confidence': 0.65,
        'has_pending_verification': False,
        'cumulative_percent': 72.0,
    },
    {
        'id': 'insufficient_presence',
        'label': 'Low presence ratio',
        'description': 'Present for only 20 min of a 60-min lecture (long absence).',
        'arrive_after_minutes': 2,
        'leave_before_end_minutes': 40,
        'mid_session_gap_minutes': 0,
        'confidence': 0.58,
        'has_pending_verification': False,
        'cumulative_percent': 68.0,
    },
    {
        'id': 'low_confidence_review',
        'label': 'Low-confidence match',
        'description': 'Recognised within review band (needs lecturer verification).',
        'arrive_after_minutes': 5,
        'leave_before_end_minutes': 2,
        'mid_session_gap_minutes': 0,
        'confidence': 0.41,
        'has_pending_verification': True,
        'cumulative_percent': 81.0,
    },
    {
        'id': 'unknown_below_threshold',
        'label': 'Below unknown threshold',
        'description': 'Face similarity below low threshold — treated as unknown.',
        'arrive_after_minutes': 6,
        'leave_before_end_minutes': 0,
        'mid_session_gap_minutes': 0,
        'confidence': 0.22,
        'has_pending_verification': False,
        'cumulative_percent': 70.0,
    },
]


@dataclass
class _DuckPolicy:
    grace_period_minutes: int = 10
    late_threshold_minutes: int = 15
    early_departure_minutes: int = 10
    absence_gap_seconds: int = 120
    min_presence_ratio: float = 0.75
    min_eligibility_percent: float = 75.0
    high_confidence_threshold: float = 0.50
    low_confidence_threshold: float = 0.35


def _safe_float(val: Any, fallback: float) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return fallback


def _safe_int(val: Any, fallback: int) -> int:
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return fallback


def build_duck_policy(policy_data: Optional[Dict[str, Any]] = None, base_policy=None) -> _DuckPolicy:
    base = dict(DEFAULT_POLICY_VALUES)
    if base_policy is not None:
        for key in DEFAULT_POLICY_VALUES:
            val = getattr(base_policy, key, None)
            if val is not None:
                base[key] = val
    incoming = policy_data or {}
    return _DuckPolicy(
        grace_period_minutes=max(0, _safe_int(incoming.get('grace_period_minutes', base['grace_period_minutes']), 10)),
        late_threshold_minutes=max(0, _safe_int(incoming.get('late_threshold_minutes', base['late_threshold_minutes']), 15)),
        early_departure_minutes=max(0, _safe_int(incoming.get('early_departure_minutes', base['early_departure_minutes']), 10)),
        absence_gap_seconds=max(10, _safe_int(incoming.get('absence_gap_seconds', base['absence_gap_seconds']), 120)),
        min_presence_ratio=max(0.0, min(1.0, _safe_float(incoming.get('min_presence_ratio', base['min_presence_ratio']), 0.75))),
        min_eligibility_percent=max(0.0, min(100.0, _safe_float(incoming.get('min_eligibility_percent', base['min_eligibility_percent']), 75.0))),
        high_confidence_threshold=max(0.0, min(1.0, _safe_float(incoming.get('high_confidence_threshold', base['high_confidence_threshold']), 0.50))),
        low_confidence_threshold=max(0.0, min(1.0, _safe_float(incoming.get('low_confidence_threshold', base['low_confidence_threshold']), 0.35))),
    )


def _confidence_band(confidence: float, policy: _DuckPolicy) -> str:
    if confidence >= policy.high_confidence_threshold:
        return 'auto_accept'
    if confidence >= policy.low_confidence_threshold:
        return 'verification_queue'
    return 'unknown'


def _simulate_observations(
    session_start: datetime,
    session_end: datetime,
    arrive_after_minutes: float,
    leave_before_end_minutes: float,
    mid_session_gap_minutes: float,
    confidence: float,
    detected: bool,
) -> List[ObservationRecord]:
    if not detected:
        return []
    first_ts = session_start + timedelta(minutes=max(0.0, arrive_after_minutes))
    last_ts = session_end - timedelta(minutes=max(0.0, leave_before_end_minutes))
    if first_ts >= last_ts:
        return [ObservationRecord(observed_at=first_ts, confidence=confidence)]

    obs: List[ObservationRecord] = []
    gap_sec = mid_session_gap_minutes * 60.0
    cursor = first_ts
    step = timedelta(seconds=30)
    mid_point = first_ts + (last_ts - first_ts) / 2
    jumped = False
    while cursor <= last_ts:
        obs.append(ObservationRecord(observed_at=cursor, confidence=confidence))
        if gap_sec > 0 and not jumped and cursor >= mid_point:
            cursor = cursor + timedelta(seconds=gap_sec)
            jumped = True
        else:
            cursor = cursor + step
    if obs[-1].observed_at < last_ts:
        obs.append(ObservationRecord(observed_at=last_ts, confidence=confidence))
    return obs


def preview_policy_evaluation(
    policy_data: Optional[Dict[str, Any]] = None,
    session_duration_minutes: float = 60.0,
    samples: Optional[List[Dict[str, Any]]] = None,
    base_policy=None,
) -> Dict[str, Any]:
    """
    Evaluate a draft or saved policy against sample student timelines using
    the production IntervalEngine and evaluate_status functions.
    """
    policy = build_duck_policy(policy_data, base_policy=base_policy)
    duration_min = max(5.0, min(360.0, _safe_float(session_duration_minutes, 60.0)))
    session_start = datetime(2026, 9, 14, 9, 0, 0)
    session_end = session_start + timedelta(minutes=duration_min)

    scenario_list = samples if isinstance(samples, list) and len(samples) > 0 else DEFAULT_SAMPLE_SCENARIOS
    evaluated: List[Dict[str, Any]] = []

    for idx, scen in enumerate(scenario_list):
        sid = str(scen.get('id') or f'sample_{idx + 1}')
        label = str(scen.get('label') or f'Sample Student {idx + 1}')
        desc = str(scen.get('description') or '')
        arrive_after = max(0.0, _safe_float(scen.get('arrive_after_minutes'), 4.0))
        leave_before = max(0.0, _safe_float(scen.get('leave_before_end_minutes'), 0.0))
        mid_gap = max(0.0, _safe_float(scen.get('mid_session_gap_minutes'), 0.0))
        conf = max(0.0, min(1.0, _safe_float(scen.get('confidence'), 0.62)))
        explicit_pending = scen.get('has_pending_verification')
        cum_pct = max(0.0, min(100.0, _safe_float(scen.get('cumulative_percent'), 80.0)))

        band = _confidence_band(conf, policy)
        detected = band != 'unknown'
        pending = bool(explicit_pending) if explicit_pending is not None else (band == 'verification_queue')

        obs = _simulate_observations(
            session_start=session_start,
            session_end=session_end,
            arrive_after_minutes=arrive_after,
            leave_before_end_minutes=leave_before,
            mid_session_gap_minutes=mid_gap,
            confidence=conf,
            detected=detected,
        )
        result = IntervalEngine.compute(
            observations=obs,
            session_start=session_start,
            session_end=session_end,
            absence_gap_seconds=policy.absence_gap_seconds,
        )
        # Note: when confidence is below low_confidence_threshold, treated as unknown (not enrolled match).
        effective_result = result if detected else result.__class__(eligible_seconds=result.eligible_seconds)
        status = evaluate_status(
            result=effective_result,
            policy=policy,
            session_start=session_start,
            session_end=session_end,
            has_pending_verification=(pending and detected),
        )

        eligibility_status = 'eligible' if cum_pct >= policy.min_eligibility_percent else 'at_risk'
        reasons = []
        if band == 'unknown':
            reasons.append(
                f'Similarity {conf:.2f} < low threshold {policy.low_confidence_threshold:.2f} -> unknown face'
            )
        elif pending:
            reasons.append(
                f'Similarity {conf:.2f} in verification band [{policy.low_confidence_threshold:.2f}, {policy.high_confidence_threshold:.2f})'
            )
        else:
            reasons.append(f'Similarity {conf:.2f} >= {policy.high_confidence_threshold:.2f} -> auto-accepted')

        if effective_result.first_seen_at:
            arrived_min = round((effective_result.first_seen_at - session_start).total_seconds() / 60.0, 1)
            if arrived_min > policy.late_threshold_minutes:
                reasons.append(f'Arrived +{arrived_min}m (> late threshold {policy.late_threshold_minutes}m)')
            elif arrived_min > policy.grace_period_minutes:
                reasons.append(f'Arrived +{arrived_min}m (after grace {policy.grace_period_minutes}m, within late threshold {policy.late_threshold_minutes}m)')
            else:
                reasons.append(f'Arrived +{arrived_min}m (within {policy.grace_period_minutes}m grace)')

        attended_min = round(effective_result.attended_seconds / 60.0, 1)
        if effective_result.attendance_percentage < (policy.min_presence_ratio * 100.0):
            reasons.append(
                f'Presence {effective_result.attendance_percentage}% < required {round(policy.min_presence_ratio * 100, 1)}%'
            )
        elif effective_result.last_seen_at:
            actual_leave_before = round((session_end - effective_result.last_seen_at).total_seconds() / 60.0, 1)
            if actual_leave_before > policy.early_departure_minutes:
                reasons.append(
                    f'Last seen {actual_leave_before}m before end (> {policy.early_departure_minutes}m early-departure window)'
                )

        evaluated.append({
            'id': sid,
            'label': label,
            'description': desc,
            'attendance_status': status,
            'confidence': conf,
            'confidence_band': band,
            'attended_minutes': attended_min,
            'eligible_minutes': duration_min,
            'attendance_percentage': effective_result.attendance_percentage,
            'interval_count': len(effective_result.intervals),
            'cumulative_percent': cum_pct,
            'eligibility_status': eligibility_status,
            'reasons': reasons,
        })

    min_attended_minutes = round(duration_min * policy.min_presence_ratio, 1)
    summary_counts: Dict[str, int] = {}
    for item in evaluated:
        st = item['attendance_status']
        summary_counts[st] = summary_counts.get(st, 0) + 1

    return {
        'session_duration_minutes': duration_min,
        'policy': {
            'grace_period_minutes': policy.grace_period_minutes,
            'late_threshold_minutes': policy.late_threshold_minutes,
            'early_departure_minutes': policy.early_departure_minutes,
            'absence_gap_seconds': policy.absence_gap_seconds,
            'min_presence_ratio': policy.min_presence_ratio,
            'min_eligibility_percent': policy.min_eligibility_percent,
            'high_confidence_threshold': policy.high_confidence_threshold,
            'low_confidence_threshold': policy.low_confidence_threshold,
        },
        'boundaries': {
            'present_window': f'0–{policy.late_threshold_minutes} min after start (grace {policy.grace_period_minutes} min)',
            'late_after_minutes': policy.late_threshold_minutes,
            'grace_period_minutes': policy.grace_period_minutes,
            'left_early_if_leaves_before_minute': round(duration_min - policy.early_departure_minutes, 1),
            'min_attended_minutes_required': min_attended_minutes,
            'absence_gap_seconds': policy.absence_gap_seconds,
            'auto_accept_at': policy.high_confidence_threshold,
            'verification_band': [policy.low_confidence_threshold, policy.high_confidence_threshold],
            'unknown_below': policy.low_confidence_threshold,
            'exam_eligibility_min_percent': policy.min_eligibility_percent,
        },
        'samples': evaluated,
        'summary_counts': summary_counts,
    }
