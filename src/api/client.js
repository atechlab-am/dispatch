import axios from "axios";
import { normalizeError } from "../apiError.js";
import { openHtmlWindow } from "../printWindow.js";

const STORAGE_KEY = "dispatch_rt";

// Access token: memory only. Refresh token: localStorage so page reloads survive.
let _accessToken = null;
let _refreshToken = localStorage.getItem(STORAGE_KEY) || null;
let _onLogout = null;

export function setTokens(access, refresh) {
  _accessToken = access;
  _refreshToken = refresh;
  if (refresh) localStorage.setItem(STORAGE_KEY, refresh);
}

export function clearTokens() {
  _accessToken = null;
  _refreshToken = null;
  localStorage.removeItem(STORAGE_KEY);
}

export function hasStoredSession() {
  return !!localStorage.getItem(STORAGE_KEY);
}

// Proactively exchange the stored refresh token for a fresh access token.
// Used on app boot: the access token is memory-only and is always empty
// after a full page load, so calling an authed endpoint first would send a
// guaranteed-401 request that the response interceptor then has to recover
// from reactively. Refreshing up front avoids that doomed round-trip.
export async function refreshAccessToken() {
  if (!_refreshToken) throw new Error("No stored session");
  const data = await exchangeRefreshToken();
  setTokens(data.access_token, data.refresh_token);
  return data;
}

// Exchange the stored refresh token. The server rotates tokens atomically (single-use), and the
// token lives in localStorage shared by every tab — so if another tab rotated it while this
// request was in flight we get a 401 for the *old* token. In that case retry once with the token
// now in storage instead of treating it as a logout.
async function exchangeRefreshToken() {
  const used = _refreshToken;
  try {
    return (await axios.post("/api/auth/refresh", { refresh_token: used })).data;
  } catch (e) {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (e.response?.status === 401 && stored && stored !== used) {
      _refreshToken = stored;
      return (await axios.post("/api/auth/refresh", { refresh_token: stored })).data;
    }
    throw e;
  }
}

// The current session's refresh token — sent with a password change so the server keeps this
// session and signs out the account's other sessions.
export function getRefreshToken() {
  return _refreshToken;
}

// Did the server refuse the session, or could it just not answer (network, 429, 502)? Only a refusal
// means the user has to sign in again.
export const isSessionRefused = (e) => [401, 403].includes(e?.response?.status);

export function registerLogoutHandler(fn) {
  _onLogout = fn;
}

const client = axios.create({
  baseURL: "/api",
  headers: { "Content-Type": "application/json" },
});

// Inject access token on every request; let browser set Content-Type for multipart
client.interceptors.request.use((config) => {
  if (_accessToken) config.headers.Authorization = `Bearer ${_accessToken}`;
  // Filled in here so that a request sent again after a token refresh carries the new token, not the used one.
  if (config.withRefreshToken) config.data = { refresh_token: _refreshToken };
  if (config.data instanceof FormData) {
    delete config.headers["Content-Type"];
    delete config.headers["content-type"];
  }
  return config;
});

// On 401, try a token refresh once, then logout
let _refreshing = false;
let _refreshQueue = [];

client.interceptors.response.use(
  (res) => res,
  async (err) => {
    normalizeError(err);
    const original = err.config;
    if (err.response?.status !== 401 || original._retry || !_refreshToken) {
      return Promise.reject(err);
    }
    if (_refreshing) {
      return new Promise((resolve, reject) =>
        _refreshQueue.push({ resolve, reject, config: original })
      );
    }
    original._retry = true;
    _refreshing = true;
    try {
      const data = await exchangeRefreshToken();
      setTokens(data.access_token, data.refresh_token);
      _refreshQueue.forEach(({ resolve, config }) => {
        config.headers.Authorization = `Bearer ${data.access_token}`;
        resolve(client(config));
      });
      _refreshQueue = [];
      original.headers.Authorization = `Bearer ${data.access_token}`;
      return client(original);
    } catch (refreshErr) {
      if (!isSessionRefused(refreshErr)) {
        // The session may still be fine: report the real reason and keep the tokens for the next try.
        normalizeError(refreshErr);
        _refreshQueue.forEach(({ reject }) => reject(refreshErr));
        _refreshQueue = [];
        return Promise.reject(refreshErr);
      }
      clearTokens();
      _refreshQueue.forEach(({ reject }) => reject(err));
      _refreshQueue = [];
      if (_onLogout) _onLogout();
      return Promise.reject(err);
    } finally {
      _refreshing = false;
    }
  }
);

// Download a protected endpoint and trigger a browser file save
export async function downloadWithAuth(url, filename) {
  const res = await client.get(url, { responseType: "blob" });
  const href = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = href;
  a.download = filename || "download";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(href);
}

// Fetch an HTML page with auth and open it in a new window for printing
export async function openPdfWithAuth(url) {
  const res = await client.get(url, { responseType: "text" });
  // Server-rendered documents ask the browser to print; do that here instead of via inline script.
  openHtmlWindow(res.data, { print: true });
}

export default client;
