/**
 * WebSocket service for real-time updates.
 *
 * Local dev (Daphne):  python manage.py runserver is WSGI only — no WS.
 *                      Start Daphne for WebSocket support:
 *                        daphne -b 127.0.0.1 -p 8000 facetrack.asgi:application
 *                      or use the backend via the CRA proxy (see package.json).
 *
 * When WebSocket is unavailable the app degrades gracefully:
 *   - Notifications simply won't update in real-time (polling falls back).
 *   - Live session frames still work via the same WS path once Daphne is up.
 *
 * Production / Docker: set REACT_APP_WS_URL=ws://your-host in .env, or just
 * set REACT_APP_API_URL — the WS base is derived from its origin (daphne
 * serves HTTP + WebSocket on the same host). Never derive from
 * window.location: on split hosting (static site + API service) that points
 * at the static host, whose 200 responses fail the WS handshake.
 */

export function resolveWsBase({ wsUrl, apiUrl, loc } = {}) {
  const configured = (wsUrl ?? process.env.REACT_APP_WS_URL ?? '').trim();
  if (configured) return configured.replace(/\/+$/, '');
  const api = (apiUrl ?? process.env.REACT_APP_API_URL ?? '').trim();
  if (api) {
    try {
      const parsed = new URL(api);
      parsed.protocol = parsed.protocol === 'https:' ? 'wss:' : 'ws:';
      parsed.pathname = '/';
      parsed.search = '';
      parsed.hash = '';
      return parsed.toString().replace(/\/+$/, '');
    } catch (_) {
      // Invalid API URL — fall through to location-based resolution.
    }
  }
  const locationLike = loc ?? (typeof window !== 'undefined' ? window.location : null);
  if (locationLike) {
    const host = locationLike.hostname;
    if (host && host !== 'localhost' && host !== '127.0.0.1') {
      const proto = locationLike.protocol === 'https:' ? 'wss:' : 'ws:';
      return `${proto}//${locationLike.host}`;
    }
  }
  return 'ws://localhost:8000';
}

const WS_BASE = resolveWsBase();

class WebSocketManager {
  constructor() {
    this.connections = new Map();   // path → WebSocket
    this.retryCount  = new Map();   // path → number
    this.timers      = new Map();   // path → timeout id
  }

  connect(path, handlers = {}) {
    const token = localStorage.getItem('access_token');
    if (!token) return null;

    // Cancel any pending reconnect for this path
    clearTimeout(this.timers.get(path));
    this.timers.delete(path);

    // Close existing connection
    const existing = this.connections.get(path);
    if (existing) {
      existing.onclose = null;   // prevent the old onclose from triggering reconnect
      existing.close(1000, 'Replacing');
      this.connections.delete(path);
    }

    const url = `${WS_BASE}${path}?token=${encodeURIComponent(token)}`;
    const ws  = new WebSocket(url);
    let ping  = null;

    ws.onopen = () => {
      this.retryCount.set(path, 0);   // reset backoff on successful connect
      handlers.onOpen?.();
      ping = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: 'ping' }));
        }
      }, 30_000);
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.type !== 'pong') handlers.onMessage?.(data);
      } catch (_) {}
    };

    ws.onerror = () => {
      // Intentionally silent — onerror always fires before onclose;
      // onclose handles reconnect logic. Logging here would double-spam.
      handlers.onError?.();
    };

    ws.onclose = (event) => {
      clearInterval(ping);
      this.connections.delete(path);
      handlers.onClose?.(event);

      // Don't reconnect if:
      //   1. Caller said autoReconnect: false
      //   2. We got a 404 (Daphne not running / route missing) — stop immediately
      //      404 arrives as code 1006 (abnormal close) with no clean close frame,
      //      or as code 3000+. We detect "not running" by counting quick failures.
      if (handlers.autoReconnect === false) return;

      const retries = (this.retryCount.get(path) || 0) + 1;
      this.retryCount.set(path, retries);

      // After 3 consecutive failures, back off heavily (every 60 s max).
      // This prevents the console flood when Daphne isn't running.
      const MAX_FAST_RETRIES = 2;
      const MAX_RETRIES = handlers.maxRetries ?? 20;
      if (retries > MAX_RETRIES) return;   // give up entirely

      const delay = retries <= MAX_FAST_RETRIES
        ? 3_000
        : Math.min(10_000 * (retries - MAX_FAST_RETRIES), 60_000);

      this.timers.set(path, setTimeout(() => {
        this.connect(path, handlers);
      }, delay));
    };

    this.connections.set(path, ws);
    return ws;
  }

  send(path, data) {
    const ws = this.connections.get(path);
    if (ws?.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(data));
    }
  }

  disconnect(path) {
    clearTimeout(this.timers.get(path));
    this.timers.delete(path);
    this.retryCount.delete(path);
    const ws = this.connections.get(path);
    if (ws) {
      ws.onclose = null;
      ws.close(1000, 'Intentional disconnect');
      this.connections.delete(path);
    }
  }

  disconnectAll() {
    [...this.connections.keys()].forEach(p => this.disconnect(p));
  }
}

export const wsManager = new WebSocketManager();

export const connectSessionWS       = (sessionId, handlers) =>
  wsManager.connect(`/ws/session/${sessionId}/`, handlers);

export const connectNotificationsWS = (handlers) =>
  wsManager.connect('/ws/notifications/', { maxRetries: 10, ...handlers });

export const connectAdminMonitorWS  = (handlers) =>
  wsManager.connect('/ws/admin/monitor/', { maxRetries: 10, ...handlers });

export const connectBulkEnrollWS = (handlers) =>
  wsManager.connect('/ws/bulk-enroll/', { maxRetries: 10, ...handlers });

export const sendFrame = (sessionId, b64) =>
  wsManager.send(`/ws/session/${sessionId}/`, {
    type: 'submit_frame',
    frame: b64,
    timestamp: new Date().toISOString(),
  });
