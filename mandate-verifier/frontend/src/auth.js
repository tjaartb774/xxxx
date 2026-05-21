// Auth helpers — token storage + axios interceptor + authenticated downloads
import axios from 'axios';

const API = process.env.REACT_APP_API_URL || '';
const TOKEN_KEY = 'mv_token';
const USER_KEY  = 'mv_user';

export const api = axios.create({ baseURL: API });

api.interceptors.request.use(config => {
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  r => r,
  err => {
    if (err.response?.status === 401) {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(USER_KEY);
      if (!window.location.pathname.startsWith('/invite/')) window.location.reload();
    }
    return Promise.reject(err);
  }
);

export const auth = {
  getToken: () => localStorage.getItem(TOKEN_KEY),
  getUser: () => { try { return JSON.parse(localStorage.getItem(USER_KEY) || 'null'); } catch { return null; } },
  setSession: (token, user) => {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  logout: () => {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },

  async login(email, password) {
    const form = new URLSearchParams();
    form.append('username', email);
    form.append('password', password);
    const r = await api.post('/auth/login', form, { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } });
    if (r.data.mfa_required) {
      // Caller must continue with auth.completeMFA(...)
      return { mfa_required: true, mfa_pending_token: r.data.mfa_pending_token };
    }
    auth.setSession(r.data.access_token, r.data.user);
    return r.data.user;
  },

  async completeMFA(mfaPendingToken, code, isBackupCode = false) {
    const r = await api.post('/mfa/verify', { code, is_backup_code: isBackupCode },
      { headers: { Authorization: `Bearer ${mfaPendingToken}` } });
    const access = r.data.access_token;
    // Fetch user profile with the new token
    const userR = await api.get('/auth/me', { headers: { Authorization: `Bearer ${access}` } });
    auth.setSession(access, userR.data);
    return { user: userR.data, backup_codes_remaining: r.data.backup_codes_remaining };
  },

  /** Authenticated download — fetches with bearer token, opens save dialog. */
  async downloadAuthenticated(url, filename) {
    const r = await api.get(url, { responseType: 'blob' });
    const blobUrl = URL.createObjectURL(r.data);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = filename || url.split('/').pop();
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
  },
};
