import { ORIGIN, PENDING_KEY, proof, validatePending, pendingFromResponse, adminResponse, post, pollBody, failureMessage } from './client.mjs';

const status = document.getElementById('status');
const start = document.getElementById('start');
const pendingView = document.getElementById('pending');
const code = document.getElementById('code');
const open = document.getElementById('open-bot');
const cancel = document.getElementById('cancel');
let pending = null;
let epoch = 0;
let timer;
let controller;
let leaving = false;

function readPending() {
  try { return validatePending(JSON.parse(sessionStorage.getItem(PENDING_KEY))); } catch { return null; }
}
function clear() {
  epoch += 1; clearTimeout(timer); controller?.abort(); controller = null; pending = null;
  sessionStorage.removeItem(PENDING_KEY); code.textContent = ''; open.removeAttribute('href');
  pendingView.hidden = true; start.hidden = false; start.disabled = false;
}
function finish(message) { clear(); status.textContent = message; start.textContent = 'Начать вход заново'; }
function render() {
  pendingView.hidden = false; start.hidden = true; code.textContent = pending.user_code;
  open.href = pending.verification_url; open.hidden = false;
  status.textContent = 'Откройте Telegram и подтвердите этот код в боте. Затем вернитесь сюда — вход завершится автоматически.';
}
async function request(endpoint, body) {
  const localController = new AbortController(); controller = localController;
  const timeout = setTimeout(() => localController.abort(), 15_000);
  try { return await post(fetch, endpoint, body, localController.signal); }
  finally { clearTimeout(timeout); if (controller === localController) controller = null; }
}
function schedule(seconds, id = epoch) {
  clearTimeout(timer);
  timer = setTimeout(() => { if (id === epoch && !leaving) poll(id); }, Math.min(seconds * 1000, Math.max(0, pending.deadline - Date.now())));
}
async function poll(id) {
  if (!pending || id !== epoch || leaving) return;
  if (!validatePending(pending)) { finish('Время подтверждения истекло. Начните вход заново.'); return; }
  try {
    const value = await request('poll', pollBody(pending));
    if (id !== epoch || leaving) return;
    if (value?.status === 'pending') { schedule(pending.interval, id); return; }
    const account = adminResponse(value);
    // Reload initializes the existing SPA auth provider without touching customer login.
    localStorage.setItem('vpn_admin_token', account.token);
    clear(); status.textContent = 'Вход подтверждён. Открываем панель администратора…';
    location.replace('/admin');
  } catch (error) {
    if (id !== epoch || leaving) return;
    if (error?.status === 429) { status.textContent = 'Ожидаем подтверждения. Следующая проверка через несколько секунд.'; schedule(error.retryAfter, id); return; }
    if (error?.status >= 400 && error?.status < 500) { finish(failureMessage(error)); return; }
    if (error?.message === 'unexpected_response') { finish('Сервер вернул неожиданный ответ. Начните вход заново.'); return; }
    status.textContent = 'Соединение прервалось. Проверяем снова; код пока остаётся действительным.';
    schedule(8, id);
  }
}
start.addEventListener('click', async () => {
  clear(); const id = epoch; start.disabled = true; status.textContent = 'Готовим защищённый вход…';
  try {
    const pkce = await proof(crypto);
    if (id !== epoch || leaving) return;
    const value = await request('start', { purpose: 'admin', platform: 'web', installation_id: crypto.randomUUID(),
      device_name: 'TeaVPN · панель администратора в браузере', code_challenge: pkce.challenge });
    if (id !== epoch || leaving) return;
    pending = pendingFromResponse(value, pkce.verifier);
    sessionStorage.setItem(PENDING_KEY, JSON.stringify(pending));
    render(); schedule(pending.interval, id);
  } catch (error) { if (id === epoch && !leaving) finish(failureMessage(error)); }
});
cancel.addEventListener('click', () => finish('Вход отменён. Вы можете начать заново.'));
addEventListener('pagehide', () => { leaving = true; epoch += 1; clearTimeout(timer); controller?.abort(); });
addEventListener('pageshow', event => {
  if (event.persisted) { leaving = false; pending = readPending(); if (pending) { render(); schedule(pending.interval); } else clear(); }
});

if (location.origin !== ORIGIN || !crypto?.subtle || !crypto?.randomUUID) {
  start.disabled = true; status.textContent = 'Откройте эту страницу по защищённому адресу https://vpntea.store/admin/telegram/ в современном браузере.';
} else {
  pending = readPending();
  if (pending) { render(); schedule(pending.interval); } else clear();
}
