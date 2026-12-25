/**
 * Web Audio API synthesised alert tones for Live Session Studio.
 *
 * Synthesises short, distinct tones for unknown faces, Tier-2 unenrolled
 * flags, pending verification items, and session transitions without loading
 * any external audio file (eliminates 404 console/network errors).
 */

const MUTE_KEY = 'facetrack_alert_muted';

let audioCtx = null;

export function isAlertMuted() {
  try {
    return localStorage.getItem(MUTE_KEY) === 'true';
  } catch (_) {
    return false;
  }
}

export function setAlertMuted(muted) {
  try {
    localStorage.setItem(MUTE_KEY, muted ? 'true' : 'false');
  } catch (_) {
    // ignore storage restrictions
  }
}

export function getOrCreateAudioContext() {
  try {
    if (typeof window === 'undefined') return null;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!audioCtx) audioCtx = new Ctx();
    return audioCtx;
  } catch (_) {
    return null;
  }
}

export function unlockAlertAudio() {
  try {
    const ctx = getOrCreateAudioContext();
    if (ctx && ctx.state === 'suspended' && typeof ctx.resume === 'function') {
      const p = ctx.resume();
      if (p && typeof p.catch === 'function') p.catch(() => {});
    }
  } catch (_) {
    // non-fatal
  }
}

const TONE_PATTERNS = {
  unknown: [880, 660, 880],
  unenrolled: [720, 520],
  verify: [587.33, 783.99],
  warning: [660, 520],
  success: [523.25, 659.25, 783.99],
};

/**
 * Play a short synthesised Web Audio chime.
 * Returns true if scheduled, false if muted or Web Audio unavailable.
 */
export function playAlertTone(kind = 'unknown', { force = false } = {}) {
  if (!force && isAlertMuted()) return false;
  try {
    const ctx = getOrCreateAudioContext();
    if (!ctx) return false;
    if (ctx.state === 'suspended' && typeof ctx.resume === 'function') {
      const p = ctx.resume();
      if (p && typeof p.catch === 'function') p.catch(() => {});
    }
    const freqs = TONE_PATTERNS[kind] || TONE_PATTERNS.unknown;
    const now = ctx.currentTime || 0;

    freqs.forEach((freq, idx) => {
      if (typeof ctx.createOscillator !== 'function' || typeof ctx.createGain !== 'function') return;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const start = now + idx * 0.16;
      const end = start + 0.14;
      osc.type = kind === 'unknown' ? 'triangle' : 'sine';
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(0.22, start + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, end);
      osc.connect(gain);
      if (ctx.destination) gain.connect(ctx.destination);
      if (typeof osc.start === 'function') osc.start(start);
      if (typeof osc.stop === 'function') osc.stop(end + 0.01);
    });
    return true;
  } catch (_) {
    return false;
  }
}

export function playAlertSound(kind = 'unknown', opts = {}) {
  return playAlertTone(kind, opts);
}
