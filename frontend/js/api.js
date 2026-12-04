// Fetch wrapper + token handling.
//
// The JSON endpoints (/api/library, /api/status, /api/go-live) get the
// token via an Authorization header. /api/audio and /api/subtitles are also
// reached directly by <audio src> and plain `fetch`/caching paths that the
// browser issues itself, which can't carry a custom header — those get the
// token appended as `?token=` instead (the backend accepts either, see
// DESIGN.md §3/§5).

const TOKEN_KEY = "audible_token";

function readStoredToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

function storeToken(token) {
  try {
    localStorage.setItem(TOKEN_KEY, token);
  } catch {
    /* ignore (e.g. private browsing) */
  }
}

let currentToken = readStoredToken();

/** Capture ?token=... from the URL on first load (e.g. a one-time link the
 * start script printed), persist it, then scrub it from the visible URL. */
export function captureTokenFromLocation() {
  const url = new URL(window.location.href);
  const fromUrl = url.searchParams.get("token");
  if (fromUrl) {
    currentToken = fromUrl;
    storeToken(fromUrl);
    url.searchParams.delete("token");
    window.history.replaceState({}, "", url.pathname + url.search + url.hash);
  }
}

export function getToken() {
  return currentToken;
}

export function setToken(token) {
  currentToken = token;
  storeToken(token);
}

export class AuthError extends Error {}

async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (currentToken) {
    headers.set("Authorization", `Bearer ${currentToken}`);
  }
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401) {
    throw new AuthError("unauthorized");
  }
  return response;
}

export async function getLibrary() {
  const response = await apiFetch("/api/library");
  if (!response.ok) throw new Error(`library fetch failed: ${response.status}`);
  return response.json();
}

export async function getStatus() {
  const response = await apiFetch("/api/status");
  if (!response.ok) throw new Error(`status fetch failed: ${response.status}`);
  return response.json();
}

export async function goLive() {
  const response = await apiFetch("/api/go-live", { method: "POST" });
  if (!response.ok) throw new Error(`go-live failed: ${response.status}`);
  return response.json();
}

export async function getSubtitles(relativePath) {
  const url = `/api/subtitles/${encodeRelativePath(relativePath)}`;
  const response = await apiFetch(url);
  const body = await response.json().catch(() => ({ segments: [], status: "unknown" }));
  return { ok: response.ok, ...body };
}

function encodeRelativePath(relativePath) {
  return relativePath.split("/").map(encodeURIComponent).join("/");
}

export function audioUrl(relativePath) {
  const base = `/api/audio/${encodeRelativePath(relativePath)}`;
  return currentToken ? `${base}?token=${encodeURIComponent(currentToken)}` : base;
}
