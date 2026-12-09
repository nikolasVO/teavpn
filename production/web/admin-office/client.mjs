const ROOT = '/api/admin/console';
let token = sessionStorage.getItem('teavpn_office_token');
// Reuse a signed-in legacy administrator, including Telegram sign-in. /me
// validates the live account and session version before rendering any data.
if (!token && !sessionStorage.getItem('teavpn_office_logged_out')) {
  try {
    token = globalThis.localStorage?.getItem('vpn_admin_token') || null;
    if (token) sessionStorage.setItem('teavpn_office_token', token);
  } catch { /* A separate login remains available. */ }
}
let generation = 0;
const requests = new Map();
const PENDING = 'teavpn_office_pending';
function pending() {
  try { return JSON.parse(sessionStorage.getItem(PENDING) || '{}'); } catch { return {}; }
}
function remember(digest, value) {
  try {
    const saved = pending();
    if (value) saved[digest] = { key: value, at: Date.now() }; else delete saved[digest];
    const entries = Object.entries(saved).filter(([, entry]) => entry && Date.now() - entry.at < 86400000).slice(-200);
    sessionStorage.setItem(PENDING, JSON.stringify(Object.fromEntries(entries)));
  } catch { /* Session storage can be disabled; in-memory retries still work. */ }
}
export const getToken = () => token;
export function setToken(value) {
  generation++;
  token = value;
  requests.clear();
  sessionStorage.removeItem(PENDING);
  if (value) {
    sessionStorage.setItem('teavpn_office_token', value);
    sessionStorage.removeItem('teavpn_office_logged_out');
  } else {
    sessionStorage.removeItem('teavpn_office_token');
    sessionStorage.setItem('teavpn_office_logged_out', '1');
    try { globalThis.localStorage?.removeItem('vpn_admin_token'); } catch { /* Storage may be disabled. */ }
  }
}
export function query(values = {}) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) if (value !== '' && value != null) params.set(key, String(value));
  return params.size ? '?' + params : '';
}
export async function api(path, options = {}) {
  const epoch = generation;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 30000);
  try {
    const response = await fetch(options.absolute ? path : ROOT + path, { ...options, signal: controller.signal,
      cache: 'no-store', credentials: 'omit', headers: { 'Content-Type': 'application/json',
        ...(token ? { Authorization: 'Bearer ' + token } : {}), ...options.headers } });
    const value = options.blob ? await response.blob() : await response.json().catch(() => ({}));
    if (epoch !== generation) throw new Error('Сессия изменилась. Повторите запрос.');
    if (!response.ok) {
      if (response.status === 401 && !options.absolute) {
        setToken(null);
        window.dispatchEvent(new Event('office-logout'));
      }
      const details = value.detail;
      const message = typeof details === 'string' ? details : Array.isArray(details)
        ? details.map(e => (e.loc || []).slice(1).join('.') + ': ' + e.msg).join('; ') : 'Сервер не выполнил запрос';
      const error = new Error(message); error.status = response.status; throw error;
    }
    return value;
  } catch (error) {
    if (error.name === 'AbortError' || error instanceof TypeError) {
      throw new Error('Ответ сервера не получен. Повторите отправку: идентификатор операции сохранён до закрытия страницы.');
    }
    throw error;
  } finally { clearTimeout(timer); }
}
export async function write(path, body, method = 'POST') {
  // Keep uncertain writes in memory, including password forms; never persist
  // their contents in browser storage. Exact retries reuse the same UUID.
  const normalized = { ...body };
  for (const field of ['job', 'campaign']) if (body[field]) {
    normalized[field] = { ...body[field] }; delete normalized[field].idempotency_key;
  }
  const signature = method + ':' + path + ':' + JSON.stringify(normalized);
  // Persist only a request digest and UUID for non-password operations. A
  // reload can retry issuance without persisting notes, PII or credentials.
  const digest = 'password' in body ? null : Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(signature))))
    .map(value => value.toString(16).padStart(2, '0')).join('');
  const saved = digest ? pending()[digest] : null;
  const key = requests.get(signature) || (saved && Date.now() - saved.at < 86400000 ? saved.key : null) || crypto.randomUUID();
  requests.set(signature, key);
  if (digest) remember(digest, key);
  const payload = { ...body };
  for (const field of ['job', 'campaign']) if (body[field]) payload[field] = { ...body[field], idempotency_key: key };
  try {
    const value = await api(path, { method, body: JSON.stringify(payload), headers: { 'Idempotency-Key': key } });
    requests.delete(signature);
    if (digest) remember(digest, null);
    return value;
  } catch (error) {
    if (error.status && error.status < 500 && error.status !== 408 && error.status !== 429) {
      requests.delete(signature);
      if (digest) remember(digest, null);
    }
    throw error;
  }
}
export async function login(username, password) {
  const value = await api('/api/auth/admin/login', { absolute: true, method: 'POST', body: JSON.stringify({ username, password }) });
  setToken(value.token);
  return value.admin;
}
export async function download(path) {
  const blob = await api(path, { blob: true });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a'); link.href = url; link.download = 'teavpn-finance.csv'; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export const money = (value, currency = 'RUB') => currency === 'XTR'
  ? new Intl.NumberFormat('ru-RU').format(value || 0) + ' Stars'
  : new Intl.NumberFormat('ru-RU', { style: 'currency', currency }).format((value || 0) / 100);
export const date = value => value && Number.isFinite(new Date(value).getTime())
  ? new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Europe/Moscow' }).format(new Date(value)) : '—';
export const bytes = value => value == null ? '—' : new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 }).format(value / 1073741824) + ' ГБ';
export const labels = {
  active: 'Активна', provisioning: 'Настраивается', expired: 'Истекла', disabled: 'Отключена', mixed: 'Частично активна',
  refunded: 'Возвращено', deleting: 'Отзывается', quota_exceeded: 'Лимит исчерпан', pending: 'Ожидает',
  paid: 'Оплачено', fulfilled: 'Выдано', delivered: 'Выдано', awaiting_payment: 'Ожидает оплаты',
  pending_activation: 'Ожидает активации', failed: 'Ошибка', succeeded: 'Успешно', queued: 'В очереди',
  running: 'Выполняется', done: 'Применено', confirmed: 'Подтверждено', free: 'Бесплатно', unknown: 'Нет данных',
  test: 'Тест', gift: 'Подарок', compensation: 'Компенсация', external_payment: 'Внешняя оплата',
  purchase: 'Покупка', manual: 'Ручная выдача', legacy_manual: 'Прежняя ручная выдача',
  sale: 'Продажа', expense: 'Расход', refund: 'Возврат', topup: 'Пополнение', subscription: 'Подписка',
  router: 'Роутер', server: 'Серверы', procurement: 'Закупка', shipping: 'Доставка', commission: 'Комиссия',
  partner: 'Партнёр', other: 'Другое', combined: 'Комплект',
  purchased: 'Закуплен', prepared: 'Подготовлен', sold: 'Продан', returned: 'Возврат', repair: 'Ремонт', retired: 'Списан',
  open: 'Открыто', in_progress: 'В работе', waiting: 'Ожидаем клиента', resolved: 'Решено',
  low: 'Низкий', normal: 'Обычный', high: 'Высокий', urgent: 'Срочно',
  superadmin: 'Владелец', support: 'Поддержка', sales: 'Продажи', finance: 'Финансы', viewer: 'Наблюдатель',
  healthy: 'Обновлено', paused: 'Приостановлено', pilot: 'Пилот', stable: 'Стабильный',
};
export const label = value => labels[value] || value || '—';
