/**
 * Authoritative server-clock synchronization utilities for Live Session Studio.
 *
 * Client countdowns are anchored to `server_time` returned by the backend
 * (`GET /api/v1/sessions/:id/`, `GET /api/v1/sessions/:id/clock/`, and
 * WebSocket `session_status_update` events) so local browser clock skew
 * never causes timer drift.
 */

export function computeServerOffsetMs(serverTimeIso, clientNowMs = Date.now()) {
  if (!serverTimeIso) return 0;
  const serverMs = Date.parse(serverTimeIso);
  if (Number.isNaN(serverMs)) return 0;
  return serverMs - clientNowMs;
}

export function formatDurationHMS(totalSeconds) {
  const sec = Math.max(0, Math.floor(Number(totalSeconds) || 0));
  const hrs = Math.floor(sec / 3600);
  const mins = Math.floor((sec % 3600) / 60);
  const secs = sec % 60;
  const pad = (n) => String(n).padStart(2, '0');
  return hrs > 0 ? `${pad(hrs)}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`;
}

export function computeTimerSnapshot(session, clockMeta = null, serverOffsetMs = 0, clientNowMs = Date.now()) {
  if (!session) {
    return {
      status: 'unknown',
      elapsedSeconds: 0,
      remainingSeconds: 0,
      effectiveEndIso: null,
      isExpired: false,
      formattedElapsed: '00:00',
      formattedRemaining: '00:00',
    };
  }

  const status = session.status || clockMeta?.status || 'scheduled';
  const serverNowMs = clientNowMs + (Number(serverOffsetMs) || 0);
  const startIso = clockMeta?.start_time || session.start_time || null;
  const effectiveEndIso =
    clockMeta?.effective_end_time ||
    session.effective_end_time ||
    session.end_time ||
    session.scheduled_end_time ||
    null;

  let elapsedSeconds = Number(clockMeta?.elapsed_seconds ?? session.elapsed_seconds ?? 0);
  let remainingSeconds = Number(clockMeta?.remaining_seconds ?? session.remaining_seconds ?? 0);

  if (status === 'active') {
    if (startIso) {
      const startMs = Date.parse(startIso);
      if (!Number.isNaN(startMs)) {
        elapsedSeconds = Math.max(0, Math.floor((serverNowMs - startMs) / 1000));
      }
    }
    if (effectiveEndIso) {
      const endMs = Date.parse(effectiveEndIso);
      if (!Number.isNaN(endMs)) {
        remainingSeconds = Math.max(0, Math.floor((endMs - serverNowMs) / 1000));
      }
    }
  } else if (status === 'closed' || status === 'finalized') {
    remainingSeconds = 0;
    if (startIso && (session.end_time || effectiveEndIso)) {
      const startMs = Date.parse(startIso);
      const endMs = Date.parse(session.end_time || effectiveEndIso);
      if (!Number.isNaN(startMs) && !Number.isNaN(endMs)) {
        elapsedSeconds = Math.max(0, Math.floor((endMs - startMs) / 1000));
      }
    }
  } else if (status === 'scheduled') {
    remainingSeconds = 0;
    elapsedSeconds = 0;
  }

  const isExpired = Boolean(status === 'active' && effectiveEndIso && remainingSeconds === 0);

  return {
    status,
    elapsedSeconds,
    remainingSeconds,
    effectiveEndIso,
    isExpired,
    formattedElapsed: formatDurationHMS(elapsedSeconds),
    formattedRemaining: formatDurationHMS(remainingSeconds),
  };
}
