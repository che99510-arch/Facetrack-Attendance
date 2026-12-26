import axios from 'axios';

/**
 * Resolve the API base URL, always respecting REACT_APP_API_URL when set.
 *
 * - Explicit REACT_APP_API_URL (e.g. https://api.school.edu/api/v1) always wins.
 * - When unset on a remote/preview host, use relative '/api/v1' so the dev
 *   server proxy (package.json) or reverse proxy forwards it to the backend.
 * - When unset on localhost/127.0.0.1, keep the local dev backend default.
 */
function resolveApiBaseUrl() {
  const configured = (process.env.REACT_APP_API_URL || '').trim();
  if (configured) return configured.replace(/\/+$/, '');
  if (typeof window !== 'undefined') {
    const host = window.location.hostname;
    if (host && host !== 'localhost' && host !== '127.0.0.1') {
      return '/api/v1';
    }
  }
  return 'http://localhost:8000/api/v1';
}

export const API_BASE_URL = resolveApiBaseUrl();

export function resolveApiUrl(path) {
  if (!path) return API_BASE_URL;
  if (/^https?:\/\//i.test(path)) return path;
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${cleanPath}`;
}

export function getStoredToken(key) {
  if (typeof window === 'undefined') return null;
  return localStorage.getItem(key) || sessionStorage.getItem(key);
}

export function storeAuthTokens(access, refresh, remember = false, email = null) {
  if (typeof window === 'undefined') return;
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
  sessionStorage.removeItem('access_token');
  sessionStorage.removeItem('refresh_token');
  const target = remember ? localStorage : sessionStorage;
  if (access) target.setItem('access_token', access);
  if (refresh) target.setItem('refresh_token', refresh);
  if (remember) {
    localStorage.setItem('facetrack_remember_device', 'true');
    if (email) localStorage.setItem('facetrack_remembered_email', email);
  } else {
    localStorage.removeItem('facetrack_remember_device');
    localStorage.removeItem('facetrack_remembered_email');
  }
}

export function clearAuthTokens() {
  if (typeof window === 'undefined') return;
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
  localStorage.removeItem('facetrack_remember_device');
  sessionStorage.removeItem('access_token');
  sessionStorage.removeItem('refresh_token');
}

export function isRememberDeviceEnabled() {
  if (typeof window === 'undefined') return false;
  return localStorage.getItem('facetrack_remember_device') === 'true';
}

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 30000,
});

// Attach access token to every request
api.interceptors.request.use((config) => {
  const token = getStoredToken('access_token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Auto-refresh on 401
let isRefreshing = false;
let failedQueue = [];

const processQueue = (error, token = null) => {
  failedQueue.forEach(prom => error ? prom.reject(error) : prom.resolve(token));
  failedQueue = [];
};

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config || {};
    const reqUrl = originalRequest.url || '';
    const isPublicAuthRequest =
      reqUrl.includes('/auth/login/') ||
      reqUrl.includes('/auth/mfa/challenge/') ||
      reqUrl.includes('/auth/password-reset/') ||
      reqUrl.includes('/auth/refresh/');

    if (error.response?.status === 401 && !originalRequest._retry && !isPublicAuthRequest) {
      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        }).then(token => {
          originalRequest.headers = originalRequest.headers || {};
          originalRequest.headers.Authorization = `Bearer ${token}`;
          return api(originalRequest);
        });
      }

      originalRequest._retry = true;
      isRefreshing = true;

      const refresh = getStoredToken('refresh_token');
      if (!refresh) {
        clearAuthTokens();
        if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
          window.location.href = '/login';
        }
        return Promise.reject(error);
      }

      try {
        const { data } = await axios.post(resolveApiUrl('/auth/refresh/'), { refresh });
        // Refresh responses use the standard envelope: {status, data: {access, refresh}}.
        // Reading data.access directly yields undefined, which silently kills the
        // session ~60 minutes after login (and drops the rotated refresh token).
        const payload = data?.data || data;
        const newAccess = payload.access;
        const newRefresh = payload.refresh;
        if (!newAccess) throw new Error('Token refresh returned no access token');
        const remember = isRememberDeviceEnabled() && !!localStorage.getItem('refresh_token');
        // SIMPLE_JWT has ROTATE_REFRESH_TOKENS + BLACKLIST_AFTER_ROTATION:
        // persist both new tokens in the same storage (localStorage vs sessionStorage)
        // so the session survives rotation without leaving a revoked refresh token.
        const target = remember ? localStorage : sessionStorage;
        const other = remember ? sessionStorage : localStorage;
        other.removeItem('access_token');
        other.removeItem('refresh_token');
        target.setItem('access_token', newAccess);
        if (newRefresh) target.setItem('refresh_token', newRefresh);
        api.defaults.headers.common.Authorization = `Bearer ${newAccess}`;
        processQueue(null, newAccess);
        originalRequest.headers = originalRequest.headers || {};
        originalRequest.headers.Authorization = `Bearer ${newAccess}`;
        return api(originalRequest);
      } catch (refreshError) {
        processQueue(refreshError, null);
        clearAuthTokens();
        if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
          window.location.href = '/login';
        }
        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }

    return Promise.reject(error);
  }
);

/**
 * Extract a readable message from a parsed API error body.
 */
export function parseApiErrorBody(body, fallback = 'Request failed') {
  if (!body) return fallback;
  if (typeof body === 'string') return body.trim() || fallback;
  if (body.error && typeof body.error === 'object') {
    const { message, details } = body.error;
    if (details && typeof details === 'object') {
      if (typeof details.detail === 'string' && details.detail) return details.detail;
      for (const v of Object.values(details)) {
        if (Array.isArray(v) && v.length) return String(v[0]);
        if (typeof v === 'string' && v) return v;
      }
    }
    if (message && message !== 'Validation failed') return message;
  }
  if (typeof body.detail === 'string' && body.detail) return body.detail;
  for (const v of Object.values(body)) {
    if (Array.isArray(v) && v.length) return String(v[0]);
    if (typeof v === 'string' && v) return v;
  }
  return fallback;
}

/**
 * Synchronous error message extraction for standard JSON responses.
 */
export function extractApiErrorSync(err, fallback = 'Something went wrong') {
  if (!err) return fallback;
  if (err.response?.data && !(typeof Blob !== 'undefined' && err.response.data instanceof Blob)) {
    return parseApiErrorBody(err.response.data, fallback);
  }
  return err.message || fallback;
}

function readBlobText(blob) {
  if (typeof blob.text === 'function') {
    return blob.text();
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(blob);
  });
}

/**
 * Async error message extraction — decodes Blob error bodies returned when
 * axios is called with `{ responseType: 'blob' }`.
 */
export async function extractApiError(err, fallback = 'Something went wrong') {
  if (!err) return fallback;
  const raw = err.response?.data;
  if (typeof Blob !== 'undefined' && raw instanceof Blob) {
    try {
      const text = await readBlobText(raw);
      const parsed = JSON.parse(text);
      return parseApiErrorBody(parsed, fallback);
    } catch (_) {
      return fallback;
    }
  }
  return extractApiErrorSync(err, fallback);
}

/**
 * Download a file from an authenticated API endpoint via axios blob.
 *
 * Never uses raw browser window navigation, which omits the Authorization
 * Bearer header. Respects REACT_APP_API_URL via API_BASE_URL and decodes Blob
 * JSON errors.
 *
 * @param {string} url            path relative to API_BASE_URL, e.g. '/reporting/courses/<id>/export/'
 * @param {string} [fallbackName] filename to use if the server sends none
 * @returns {Promise<string>}     the filename actually used
 */
export async function downloadFile(url, fallbackName = 'download') {
  const requestUrl = resolveApiUrl(url);
  const response = await api.get(requestUrl, { responseType: 'blob' });

  const contentType = String(response.headers?.['content-type'] || '').toLowerCase();
  if (contentType.includes('application/json')) {
    let parsed = null;
    try {
      const text = await response.data.text();
      parsed = JSON.parse(text);
    } catch (_) { /* ignore parse failure */ }
    throw new Error(parseApiErrorBody(parsed, 'Export failed'));
  }

  // If the server sent a filename in Content-Disposition, prefer it.
  let filename = fallbackName;
  const disposition = response.headers?.['content-disposition'] || '';
  const match = /filename\*?=(?:UTF-8''|")?([^";]+)/i.exec(disposition);
  if (match && match[1]) {
    try { filename = decodeURIComponent(match[1].replace(/"/g, '')); } catch (_) { /* keep fallback */ }
  }

  const blobUrl = window.URL.createObjectURL(new Blob([response.data]));
  const link = document.createElement('a');
  link.href = blobUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Give the browser a tick to start the download before revoking.
  setTimeout(() => window.URL.revokeObjectURL(blobUrl), 1000);
  return filename;
}

/**
 * Download a file from an authenticated API endpoint via axios blob with query params.
 */
export async function downloadFileWithParams(url, params = {}, fallbackName = 'download') {
  const requestUrl = resolveApiUrl(url);
  const response = await api.get(requestUrl, { params, responseType: 'blob' });

  const contentType = String(response.headers?.['content-type'] || '').toLowerCase();
  if (contentType.includes('application/json')) {
    let parsed = null;
    try {
      const text = await response.data.text();
      parsed = JSON.parse(text);
    } catch (_) { /* ignore parse failure */ }
    throw new Error(parseApiErrorBody(parsed, 'Export failed'));
  }

  let filename = fallbackName;
  const disposition = response.headers?.['content-disposition'] || '';
  const match = /filename\*?=(?:UTF-8''|")?([^";]+)/i.exec(disposition);
  if (match && match[1]) {
    try { filename = decodeURIComponent(match[1].replace(/"/g, '')); } catch (_) { /* keep fallback */ }
  }

  const blobUrl = window.URL.createObjectURL(new Blob([response.data]));
  const link = document.createElement('a');
  link.href = blobUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => window.URL.revokeObjectURL(blobUrl), 1000);
  return filename;
}

export default api;
