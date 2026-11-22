/**
 * In-memory access token storage.
 *
 * Security rule: Access tokens MUST stay strictly in memory (module closure).
 * Never persist access tokens in localStorage, sessionStorage, or cookies
 * readable by JavaScript. Refresh tokens remain HttpOnly cookies managed by
 * the FastAPI backend.
 */

let inMemoryAccessToken = null;

function decodeBase64Url(segment) {
  const normalized = segment.replace(/-/g, "+").replace(/_/g, "/");
  const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
  const binary = atob(padded);
  const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

export function getTokenExpiration(token) {
  if (typeof token !== "string") return null;

  const parts = token.split(".");
  if (parts.length !== 3 || parts.some((part) => !part)) return null;

  try {
    const claims = JSON.parse(decodeBase64Url(parts[1]));
    return Number.isFinite(claims?.exp) && claims.exp > 0
      ? claims.exp * 1000
      : null;
  } catch {
    return null;
  }
}

export function isTokenValid(token, nowMs = Date.now()) {
  const expiration = getTokenExpiration(token);
  return expiration !== null && expiration > nowMs;
}

export function getAccessToken() {
  return inMemoryAccessToken;
}

export function setAccessToken(token) {
  if (typeof token !== "string" || !token.trim()) {
    inMemoryAccessToken = null;
    return;
  }
  inMemoryAccessToken = token;
}

export function clearAccessToken() {
  inMemoryAccessToken = null;
}
