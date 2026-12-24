"""
IntervalEngine — pure, side-effect-free attendance interval logic (spec §11).

No database I/O here; callers pass in data, receive back computed results.
This keeps the logic fully unit-testable without Django test infrastructure.

Formula:
    attendance_percentage = (total_valid_attended / eligible_session_duration) * 100

Where:
    total_valid_attended  = sum of interval durations clipped to [session_start, session_end]
    eligible_session_duration = max(0, session_end - session_start) in seconds
"""
from __future__ import annotations
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class ObservationRecord:
    """Value object: one recognition event."""
    observed_at: datetime
    confidence: float
    source: str = 'auto_high'


@dataclass
class IntervalResult:
    """Value object: one continuous presence window."""
    arrived_at: datetime
    last_seen_at: datetime
    closed_at: Optional[datetime] = None

    def effective_end(self) -> datetime:
        return self.closed_at or self.last_seen_at

    def duration_seconds(self, session_start: datetime, session_end: datetime) -> float:
        """Clip the interval to session bounds and return seconds."""
        start = max(self.arrived_at, session_start)
        end = min(self.effective_end(), session_end)
        return max(0.0, (end - start).total_seconds())


@dataclass
class PresenceResult:
    """Final computed result for one student in one session."""
    intervals: List[IntervalResult] = field(default_factory=list)
    attended_seconds: float = 0.0
    eligible_seconds: float = 0.0
    attendance_percentage: float = 0.0
    first_seen_at: Optional[datetime] = None
    last_seen_at: Optional[datetime] = None


class IntervalEngine:
    """
    Computes presence intervals and attendance totals from a list of
    observation timestamps for one (student, session) pair.

    Usage:
        result = IntervalEngine.compute(
            observations=[...],
            session_start=dt,
            session_end=dt,
            absence_gap_seconds=120,
        )
    """

    @staticmethod
    def compute(
        observations: List[ObservationRecord],
        session_start: datetime,
        session_end: datetime,
        absence_gap_seconds: int = 120,
    ) -> PresenceResult:
        """
        Build intervals from sorted observations, compute totals.

        Rules:
        - Observations outside [session_start, session_end] are discarded.
        - Within a window, if the gap to the next observation exceeds
          absence_gap_seconds, the current interval is closed and a new
          one starts (re-entry, spec §11).
        - Intervals are clipped to session bounds for the duration calc.
        """
        if not observations or session_start >= session_end:
            return PresenceResult(
                eligible_seconds=max(0.0, (session_end - session_start).total_seconds()))

        # Filter and sort within session bounds
        valid = sorted(
            [o for o in observations
             if session_start <= o.observed_at <= session_end],
            key=lambda o: o.observed_at,
        )

        if not valid:
            return PresenceResult(
                eligible_seconds=(session_end - session_start).total_seconds())

        gap = timedelta(seconds=absence_gap_seconds)
        intervals: List[IntervalResult] = []
        current = IntervalResult(arrived_at=valid[0].observed_at,
                                 last_seen_at=valid[0].observed_at)

        for obs in valid[1:]:
            if obs.observed_at - current.last_seen_at > gap:
                # Gap exceeded → close interval, start a new one
                current.closed_at = current.last_seen_at + gap
                intervals.append(current)
                current = IntervalResult(arrived_at=obs.observed_at,
                                         last_seen_at=obs.observed_at)
            else:
                current.last_seen_at = obs.observed_at

        # Close the final interval at session end
        current.closed_at = min(current.last_seen_at + gap, session_end)
        intervals.append(current)

        eligible = (session_end - session_start).total_seconds()
        attended = sum(iv.duration_seconds(session_start, session_end)
                       for iv in intervals)
        pct = round((attended / eligible * 100), 2) if eligible > 0 else 0.0

        return PresenceResult(
            intervals=intervals,
            attended_seconds=attended,
            eligible_seconds=eligible,
            attendance_percentage=pct,
            first_seen_at=valid[0].observed_at,
            last_seen_at=valid[-1].observed_at,
        )
