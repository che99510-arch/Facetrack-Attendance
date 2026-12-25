import React, { useState } from 'react';
import {
  PlayIcon, PauseIcon, StopIcon, ClockIcon, SpeakerWaveIcon, SpeakerXMarkIcon,
  CheckCircleIcon, ShieldCheckIcon,
} from '@heroicons/react/24/outline';
import { playAlertTone, setAlertMuted, unlockAlertAudio } from '../../utils/alertAudio';

const QUICK_EXTEND_MINUTES = [15, 30];

/**
 * Phase 4 — Authoritative server timer bar, session lifecycle controls
 * (Start / Extend +15m/+30m/custom / Stop / Stop & Finalize), Web Audio
 * alert mute toggle, and frozen roster badge for /sessions/:id.
 */
export default function SessionTimerBar({
  session,
  clockSnapshot,
  serverOffsetMs = 0,
  rosterSnapshot,
  canStart = false,
  audioMuted = false,
  onToggleMute,
  onStart,
  onExtend,
  onPause,
  onResume,
  onStop,
  onStopAndFinalize,
  onFinalize,
  busyAction = null,
}) {
  const [customMinutes, setCustomMinutes] = useState('');
  const [showCustom, setShowCustom] = useState(false);

  if (!session) return null;

  const status = session.status;
  const isActive = status === 'active';
  const isPaused = status === 'paused';
  const isClosed = status === 'closed';
  const isFinalized = status === 'finalized';
  const canExtend = canStart && (isActive || status === 'scheduled' || status === 'paused');

  const handleQuickExtend = async (mins) => {
    unlockAlertAudio();
    await onExtend?.(mins);
  };

  const handleCustomExtend = async (e) => {
    e.preventDefault();
    const mins = Number(customMinutes);
    if (!Number.isFinite(mins) || mins <= 0 || mins > 600) return;
    unlockAlertAudio();
    await onExtend?.(mins);
    setCustomMinutes('');
    setShowCustom(false);
  };

  const handleTestChime = () => {
    setAlertMuted(false);
    if (audioMuted) onToggleMute?.();
    playAlertTone('verify', { force: true });
  };

  const driftSec = Math.round((Number(serverOffsetMs) || 0) / 1000);

  return (
    <div className="card space-y-4" data-testid="session-timer-bar">
      {/* Top row: Authoritative Server Clock + Status + Audio Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-4">
          <div
            className="flex items-center gap-3 rounded-lg bg-slate-950/80 border border-slate-800 px-4 py-2.5"
            data-testid="authoritative-server-timer"
          >
            <ClockIcon className="w-5 h-5 text-primary-400" />
            <div>
              <div className="flex items-center gap-2">
                <span className="text-xs uppercase tracking-wider text-slate-400">Elapsed</span>
                <span className="font-mono text-lg font-bold text-white" data-testid="timer-elapsed">
                  {clockSnapshot?.formattedElapsed || '00:00'}
                </span>
              </div>
              <div className="flex items-center gap-2 text-xs">
                <span className="text-slate-400">Remaining</span>
                <span
                  className={`font-mono font-semibold ${
                    clockSnapshot?.isExpired ? 'text-red-400' : 'text-green-400'
                  }`}
                  data-testid="timer-remaining"
                >
                  {isActive ? (clockSnapshot?.formattedRemaining || '00:00') : (isFinalized ? 'Finalized' : '—')}
                </span>
              </div>
            </div>
            <span
              className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-slate-300"
              title={`Authoritative server clock drift offset: ${driftSec}s`}
            >
              Server-synced
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className={isActive ? 'badge-success' : isFinalized ? 'badge-info' : isClosed ? 'badge-warning' : 'badge-info'}>
              {isActive && <span className="w-2 h-2 bg-green-400 rounded-full inline-block mr-1.5 live-pulse" />}
              {String(status || '').toUpperCase()}
            </span>
            {rosterSnapshot?.frozen && (
              <span className="badge-info inline-flex items-center gap-1" data-testid="frozen-roster-badge">
                <ShieldCheckIcon className="w-3.5 h-3.5" />
                Frozen roster: {rosterSnapshot.count} students
              </span>
            )}
            {session.extension_count > 0 && (
              <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 text-xs font-medium">
                Extended ×{session.extension_count}
              </span>
            )}
            {clockSnapshot?.isExpired && (
              <span className="badge-danger">Timer elapsed — extend or stop &amp; finalize</span>
            )}
          </div>
        </div>

        {/* Audio alert toggle (Web Audio API — zero external file 404s) */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onToggleMute}
            className="btn-secondary text-xs flex items-center gap-1.5"
            data-testid="toggle-alert-audio-btn"
            aria-pressed={audioMuted}
          >
            {audioMuted ? <SpeakerXMarkIcon className="w-4 h-4 text-slate-400" /> : <SpeakerWaveIcon className="w-4 h-4 text-green-400" />}
            {audioMuted ? 'Alerts Muted' : 'Audio Alerts On'}
          </button>
          <button
            type="button"
            onClick={handleTestChime}
            className="text-xs text-slate-400 hover:text-slate-200 underline"
            data-testid="test-alert-chime-btn"
          >
            Test chime
          </button>
        </div>
      </div>

      {/* Controls row: Start / Extend (+15m / +30m / custom) / Stop / Stop & Finalize */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-slate-800">
        <div className="flex flex-wrap items-center gap-2">
          {canStart && !isActive && !isClosed && !isFinalized && (
            <button
              type="button"
              onClick={() => { unlockAlertAudio(); onStart?.(); }}
              disabled={!!busyAction}
              className="btn-primary text-sm flex items-center gap-1.5 disabled:opacity-50"
              data-testid="start-session-btn"
            >
              <PlayIcon className="w-4 h-4" />
              {busyAction === 'start' ? 'Starting...' : 'Start Session'}
            </button>
          )}

          {canStart && isActive && (
            <>
              <button
                type="button"
                onClick={onPause}
                disabled={!!busyAction}
                className="btn-secondary text-sm flex items-center gap-1.5 disabled:opacity-50"
                data-testid="pause-session-btn"
              >
                <PauseIcon className="w-4 h-4" />
                {busyAction === 'pause' ? 'Pausing...' : 'Pause'}
              </button>
              <button
                type="button"
                onClick={onStop}
                disabled={!!busyAction}
                className="btn-danger text-sm flex items-center gap-1.5 disabled:opacity-50"
                data-testid="stop-session-btn"
              >
                <StopIcon className="w-4 h-4" />
                {busyAction === 'stop' ? 'Stopping...' : 'Stop Session'}
              </button>
              <button
                type="button"
                onClick={onStopAndFinalize}
                disabled={!!busyAction}
                className="btn-primary text-sm flex items-center gap-1.5 disabled:opacity-50"
                data-testid="stop-finalize-session-btn"
              >
                <CheckCircleIcon className="w-4 h-4" />
                {busyAction === 'stop_finalize' ? 'Stopping & Finalizing...' : 'Stop & Finalize'}
              </button>
            </>
          )}

          {canStart && isPaused && (
            <>
              <span className="inline-flex items-center gap-1.5 text-xs text-amber-400 mr-1">
                <PauseIcon className="w-4 h-4" />
                Session paused — recognition halted.
              </span>
              <button
                type="button"
                onClick={onResume}
                disabled={!!busyAction}
                className="btn-primary text-sm flex items-center gap-1.5 disabled:opacity-50"
                data-testid="resume-session-btn"
              >
                <PlayIcon className="w-4 h-4" />
                {busyAction === 'resume' ? 'Resuming...' : 'Resume Session'}
              </button>
            </>
          )}

          {canStart && isClosed && (
            <button
              type="button"
              onClick={onFinalize}
              disabled={!!busyAction}
              className="btn-primary text-sm flex items-center gap-1.5 disabled:opacity-50"
              data-testid="finalize-session-btn"
            >
              <CheckCircleIcon className="w-4 h-4" />
              {busyAction === 'finalize' ? 'Finalizing...' : 'Finalize Attendance & Issue Receipt'}
            </button>
          )}

          {isFinalized && (
            <span className="inline-flex items-center gap-1.5 text-xs text-green-400">
              <CheckCircleIcon className="w-4 h-4" />
              Session finalized — manual overrides remain audited &amp; re-version receipts automatically.
            </span>
          )}

          {!canStart && (
            <span className="text-xs text-slate-400">
              Read-only session monitor (session lifecycle controls require <code>can_start_sessions</code>).
            </span>
          )}
        </div>

        {/* Extend controls (+15m / +30m / Custom) — server-authoritative POST /sessions/<id>/extend/ */}
        {canExtend && (
          <div className="flex flex-wrap items-center gap-2" data-testid="extend-controls">
            <span className="text-xs text-slate-400">Extend:</span>
            {QUICK_EXTEND_MINUTES.map((mins) => (
              <button
                key={mins}
                type="button"
                onClick={() => handleQuickExtend(mins)}
                disabled={!!busyAction}
                className="btn-secondary text-xs px-3 py-1.5 disabled:opacity-50"
                data-testid={`extend-${mins}m-btn`}
              >
                +{mins}m
              </button>
            ))}
            {!showCustom ? (
              <button
                type="button"
                onClick={() => setShowCustom(true)}
                disabled={!!busyAction}
                className="text-xs text-primary-400 hover:text-primary-300 px-2 disabled:opacity-50"
                data-testid="extend-custom-open-btn"
              >
                Custom…
              </button>
            ) : (
              <form onSubmit={handleCustomExtend} className="inline-flex items-center gap-1.5">
                <input
                  type="number"
                  min="1"
                  max="600"
                  value={customMinutes}
                  onChange={(e) => setCustomMinutes(e.target.value)}
                  placeholder="mins"
                  aria-label="Custom extension minutes"
                  className="input text-xs w-20 py-1"
                  data-testid="extend-custom-input"
                />
                <button
                  type="submit"
                  disabled={!!busyAction || !customMinutes}
                  className="btn-primary text-xs px-2.5 py-1 disabled:opacity-50"
                  data-testid="extend-custom-apply-btn"
                >
                  Apply
                </button>
                <button
                  type="button"
                  onClick={() => { setShowCustom(false); setCustomMinutes(''); }}
                  className="text-xs text-slate-400 hover:text-white px-1"
                >
                  Cancel
                </button>
              </form>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
