import { API_BASE_URL } from "@/config/app";
import type { AuthSession } from "@/types";

export const SESSION_EVENT = "teavpn:session-change";

// This only checks local session shape and expiry. The server verifies the JWT signature on every request.
export function userTokenExpiresAt(token: string, userId: string, requireDevice = false): string | null {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const claims = JSON.parse(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")));
    if (claims.sub !== userId || claims.role !== "user" || claims.iss !== "teavpn" ||
        !(claims.aud === "teavpn-clients" || Array.isArray(claims.aud) && claims.aud.includes("teavpn-clients")) ||
        typeof claims.exp !== "number" || !Number.isFinite(claims.exp) || claims.exp * 1000 <= Date.now() ||
        (requireDevice && (typeof claims.mobile_sid !== "string" || !/^mbs_[A-Za-z0-9_-]{43}$/.test(claims.mobile_sid)))) return null;
    return new Date(claims.exp * 1000).toISOString();
  } catch { return null; }
}

export function apiOrigin(baseUrl = API_BASE_URL): string {
  const origin = typeof window === "undefined" ? "http://localhost" : window.location.origin;
  return new URL(baseUrl || origin, origin).origin;
}

export const sessionKey = (demo: boolean, baseUrl = API_BASE_URL) =>
  `teavpn:v2:session:${demo ? "preview" : `api:${apiOrigin(baseUrl)}`}`;

export function readSession(demo: boolean, baseUrl = API_BASE_URL): AuthSession | null {
  try {
    const raw = localStorage.getItem(sessionKey(demo, baseUrl));
    const session: AuthSession | null = raw ? JSON.parse(raw) : null;
    if (!session || session.isDemo !== demo || session.user?.isDemo !== demo || !session.user.id ||
      typeof session.token !== "string" || !session.token || (!demo && session.token.startsWith("demo-"))) return null;
    if (session.expiresAt && (!Number.isFinite(Date.parse(session.expiresAt)) || Date.parse(session.expiresAt) <= Date.now())) return null;
    if (!demo && !userTokenExpiresAt(session.token, session.user.id)) return null;
    return session;
  } catch { return null; }
}

export function persistSession(session: AuthSession | null, demo: boolean, baseUrl = API_BASE_URL) {
  if (session && (session.isDemo !== demo || session.user.isDemo !== demo)) throw new Error("Сессия относится к другому режиму сайта");
  const key = sessionKey(demo, baseUrl);
  if (session) localStorage.setItem(key, JSON.stringify(session));
  else localStorage.removeItem(key);
  if (typeof window !== "undefined") window.dispatchEvent(new Event(SESSION_EVENT));
}
