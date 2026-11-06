// PKCE handoff. Only the existing admin JWT is saved in the SPA's normal token slot.
export const ORIGIN = 'https://vpntea.store';
export const PENDING_KEY = 'teavpn_admin_telegram_pending_v1';
const API = ORIGIN + '/api/mobile/v1/auth/telegram/';
const REQUEST = /^mra_[A-Za-z0-9_-]{24}$/;
const PRIVATE_CODE = /^mdd_[A-Za-z0-9_-]{43}$/;
const VERIFIER = /^[A-Za-z0-9_-]{43}$/;
const USER_CODE = /^[A-F0-9]{4}-[A-F0-9]{4}$/;
const MAX_AGE = 600_000;

export function base64url(bytes) {
  return btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export async function proof(crypto) {
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(32)));
  return { verifier, challenge: base64url(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))) };
}

export function validatePending(value, now = Date.now()) {
  if (!value || value.purpose !== 'admin' || !REQUEST.test(value.request_id || '') || !PRIVATE_CODE.test(value.device_code || '') ||
      !VERIFIER.test(value.verifier || '') || !USER_CODE.test(value.user_code || '') || !Number.isFinite(value.deadline) ||
      value.deadline <= now || value.deadline > now + MAX_AGE || !Number.isFinite(value.interval)) return null;
  const expected = API + 'open/' + value.request_id;
  if (value.verification_url !== expected) return null;
  return { purpose: 'admin', request_id: value.request_id, device_code: value.device_code, verifier: value.verifier,
    user_code: value.user_code, verification_url: expected, deadline: value.deadline, interval: Math.min(10, Math.max(3, value.interval)) };
}

export function pendingFromResponse(value, verifier, now = Date.now()) {
  if (value?.auth_flow !== 'bot') throw new Error('unexpected_response');
  const deadline = Date.parse(value.expires_at);
  const pending = validatePending({ ...value, verifier, deadline: Math.min(deadline, now + MAX_AGE) }, now);
  if (!pending) throw new Error('unexpected_response');
  return pending;
}

export function adminResponse(value) {
  if (value?.status !== 'approved' || !/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(value.token || '') || value.token.length > 8192 ||
      !value.admin || typeof value.admin.id !== 'string' || !value.admin.id || typeof value.admin.username !== 'string' ||
      !['superadmin', 'support'].includes(value.admin.role) || !Number.isFinite(Date.parse(value.expires_at)) || Date.parse(value.expires_at) <= Date.now()) throw new Error('unexpected_response');
  return { token: value.token, admin: value.admin };
}

export class ApiFailure extends Error {
  constructor(status, retryAfter = 3) { super('api_failure'); this.status = status; this.retryAfter = retryAfter; }
}

export async function post(fetcher, endpoint, body, signal) {
  if (!['start', 'poll'].includes(endpoint)) throw new Error('invalid_endpoint');
  const response = await fetcher(API + endpoint, { method: 'POST', mode: 'same-origin', credentials: 'omit', redirect: 'error', cache: 'no-store',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body), signal });
  if (!response.ok) throw new ApiFailure(response.status, Math.min(30, Math.max(3, Number(response.headers.get('Retry-After')) || 3)));
  const text = await response.text();
  if (text.length > 65536) throw new Error('unexpected_response');
  return JSON.parse(text);
}

export function pollBody(pending) {
  return { request_id: pending.request_id, device_code: pending.device_code, code_verifier: pending.verifier };
}

export function failureMessage(error) {
  if ([401, 403].includes(error?.status)) return 'Этот Telegram не имеет доступа администратора или вход отклонён. Начните вход заново с нужного аккаунта.';
  if ([400, 404, 410, 422].includes(error?.status)) return 'Запрос входа завершён или истёк. Начните вход заново.';
  if (error?.status === 429) return 'Слишком много попыток. Подождите немного и повторите вход.';
  return 'Не удалось связаться с сервером. Проверьте интернет и повторите вход.';
}
