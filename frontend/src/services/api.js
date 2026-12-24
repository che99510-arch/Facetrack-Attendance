import axios from 'axios';

const BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000/api/v1';

const api = axios.create({
  baseURL: BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 30000,
});

// Attach access token to every request
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token');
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
    const originalRequest = error.config;

    if (error.response?.status === 401 && !originalRequest._retry) {
      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        }).then(token => {
          originalRequest.headers.Authorization = `Bearer ${token}`;
          return api(originalRequest);
        });
      }

      originalRequest._retry = true;
      isRefreshing = true;

      const refresh = localStorage.getItem('refresh_token');
      if (!refresh) {
        localStorage.clear();
        window.location.href = '/login';
        return Promise.reject(error);
      }

      try {
        const { data } = await axios.post(`${BASE_URL}/auth/refresh/`, { refresh });
        const newAccess = data.access;
        localStorage.setItem('access_token', newAccess);
        // SIMPLE_JWT has ROTATE_REFRESH_TOKENS + BLACKLIST_AFTER_ROTATION:
        // the server issues a NEW refresh token and blacklists the old one.
        // Not persisting it would leave the client holding a revoked token,
        // so the next refresh (e.g. right after a password change) would 401
        // and force a logout.
        if (data.refresh) localStorage.setItem('refresh_token', data.refresh);
        api.defaults.headers.common.Authorization = `Bearer ${newAccess}`;
        processQueue(null, newAccess);
        originalRequest.headers.Authorization = `Bearer ${newAccess}`;
        return api(originalRequest);
      } catch (refreshError) {
        processQueue(refreshError, null);
        localStorage.clear();
        window.location.href = '/login';
        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }

    return Promise.reject(error);
  }
);

/**
 * Download a file from an authenticated API endpoint.
 *
 * `window.open('/api/v1/...')` cannot send the Bearer token, so any
 * protected export (CSV, PDF, ZIP…) would answer 401. This goes through the
 * same axios instance (so the token is attached and 401-refresh works),
 * then hands the bytes to the browser via a temporary object URL.
 *
 * @param {string} url            path relative to BASE_URL, e.g. '/reporting/courses/<id>/export/'
 * @param {string} [fallbackName] filename to use if the server sends none
 * @returns {Promise<string>}     the filename actually used
 */
export async function downloadFile(url, fallbackName = 'download') {
  const response = await api.get(url, { responseType: 'blob' });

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

export default api;
