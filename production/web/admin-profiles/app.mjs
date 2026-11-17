const $ = id => document.getElementById(id);
let token = sessionStorage.getItem('teavpn_profile_token');
let pending = JSON.parse(sessionStorage.getItem('teavpn_profile_request') || 'null');
let watchedId = sessionStorage.getItem('teavpn_profile_watch');
let submitting = false;
let refreshing = false;
let pollTimer;
const deletingIds = new Set();
let inspectedId = null;
let inspectionGeneration = 0;
let domainOffset = 0;
const status = (message, error = false) => {
  $('status').textContent = message;
  $('status').classList.toggle('error', error);
};
function pendingRequest(value) {
  pending = value;
  if (value) sessionStorage.setItem('teavpn_profile_request', JSON.stringify(value));
  else sessionStorage.removeItem('teavpn_profile_request');
  for (const id of ['client-name', 'client-email', 'days']) $(id).disabled = Boolean(value);
  $('create-form').querySelector('button').textContent = value ? 'Повторить отправку' : 'Создать VPN-профиль';
}
function watch(profile) {
  watchedId = profile.id;
  sessionStorage.setItem('teavpn_profile_watch', watchedId);
  showResult(profile);
}
function signedIn(value) {
  $('login-panel').hidden = value;
  $('workspace').hidden = !value;
  $('logout').hidden = !value;
}
function logout() {
  $('inspector').close();
  inspectedId = null;
  inspectionGeneration++;
  $('inspector-content').replaceChildren();
  token = null;
  sessionStorage.removeItem('teavpn_profile_token');
  sessionStorage.removeItem('teavpn_profile_watch');
  watchedId = null;
  pendingRequest(null);
  clearTimeout(pollTimer);
  $('profiles').replaceChildren();
  $('result').hidden = true;
  $('subscription').value = '';
  signedIn(false);
}
async function request(path, options = {}) {
  const requestedToken = token;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch('/api' + path, { ...options, signal: controller.signal, cache: 'no-store', credentials: 'omit',
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: 'Bearer ' + token } : {}), ...options.headers } });
    const value = await response.json().catch(() => ({}));
    if (token !== requestedToken) throw new Error('Сессия изменилась. Повторите запрос.');
    if (!response.ok) {
      if (response.status === 401) logout();
      const message = response.status === 401 ? 'Проверьте логин и пароль или войдите заново.'
        : response.status === 403 ? 'У аккаунта нет прав на выдачу VPN.'
          : typeof value.detail === 'string' ? value.detail : 'Не удалось выполнить запрос.';
      const error = new Error(message); error.status = response.status; throw error;
    }
    return value;
  } finally { clearTimeout(timeout); }
}
const date = value => value ? new Date(value).toLocaleDateString('ru-RU') : 'без ограничения';
function subscription(profile) {
  const validUntil = !profile.expires_at || new Date(profile.expires_at).getTime() > Date.now();
  return validUntil && !deletingIds.has(profile.id) && ['active', 'provisioning'].includes(profile.status) && /^[a-f0-9]{64}$/.test(profile.sub_token || '')
    ? `${location.origin}/api/sub/${profile.sub_token}` : '';
}
function showResult(profile) {
  const link = subscription(profile);
  const ready = profile.status === 'active' && Boolean(link);
  $('result').hidden = false;
  $('result').dataset.ready = String(ready);
  $('result-title').textContent = ready ? 'Доступ готов' : profile.status === 'provisioning' ? 'Профиль настраивается' : 'Профиль недоступен';
  $('result-description').textContent = `${profile.name} · доступ до ${date(profile.expires_at)}`;
  $('result-link').hidden = !link;
  $('subscription').value = link;
  $('link-status').textContent = ready ? 'Подписка готова к добавлению в Happ.'
    : 'Ссылка создана. Добавьте её в Happ после завершения настройки — статус сменится на «Активен».';
  if (ready) status('VPN-профиль готов. Ссылку можно передать клиенту.');
  else if (profile.status === 'provisioning') status(profile.provisioning_state === 'retrying'
    ? 'Сервер временно недоступен. Повторим настройку автоматически; создавать профиль заново не нужно.'
    : 'Заявка принята. Настраиваем доступ — это может занять несколько минут. Статус обновится автоматически.');
}
async function copy(value, ready = true) {
  if (!value) return;
  try { await navigator.clipboard.writeText(value); status(ready ? 'Ссылка скопирована.' : 'Ссылка скопирована. Настройка ещё идёт; подключение будет доступно после статуса «Активен».'); }
  catch { $('subscription').value = value; $('result-link').hidden = false; $('result').hidden = false; $('subscription').focus(); $('subscription').select(); status('Выделенная ссылка готова для копирования.'); }
}
function acknowledged(profile) {
  if (pending && profile.request_id === pending.key) {
    pendingRequest(null);
    $('client-name').value = ''; $('client-email').value = '';
  }
  watch(profile);
}
async function removeProfile(profile, row) {
  if (!confirm(`Удалить профиль «${profile.name}»? Ссылка подписки перестанет работать, а VPN-доступ будет отозван.`)) return;
  deletingIds.add(profile.id);
  for (const button of row.querySelectorAll('button')) button.disabled = true;
  if (watchedId === profile.id) {
    watchedId = null;
    sessionStorage.removeItem('teavpn_profile_watch');
    $('result').hidden = true;
    $('subscription').value = '';
  }
  try {
    await request('/admin/xray/clients/' + encodeURIComponent(profile.id), { method: 'DELETE' });
    status('Удаление принято. Отзываем доступ на серверах; список обновится автоматически.');
  } catch (error) {
    status('Не удалось подтвердить удаление. Обновляем список: ' + error.message, true);
  } finally {
    deletingIds.delete(profile.id);
    // A list read may already be in flight; schedule another after it finishes.
    if (refreshing) pollTimer = setTimeout(refresh, 1000);
    else await refresh();
  }
}
async function refresh() {
  if (refreshing || !token) return;
  refreshing = true;
  $('refresh').disabled = true;
  clearTimeout(pollTimer);
  let needsPoll = Boolean(pending || watchedId);
  try {
    const { clients } = await request('/admin/xray/clients');
    const recovered = pending && clients.find(profile => profile.request_id === pending.key);
    if (recovered) acknowledged(recovered);
    const watched = clients.find(profile => profile.id === watchedId);
    if (watched && !deletingIds.has(watched.id)) showResult(watched);
    if (watchedId && !watched && !pending) {
      watchedId = null; sessionStorage.removeItem('teavpn_profile_watch');
      $('result').hidden = true; $('subscription').value = '';
    }
    needsPoll = Boolean(pending) || Boolean(watchedId && !watched) || deletingIds.size > 0
      || clients.some(profile => ['provisioning', 'deleting'].includes(profile.status));
    $('profiles').replaceChildren();
    $('list-status').textContent = clients.length ? '' : 'Пока нет выпущенных профилей.';
    for (const profile of clients) {
      const row = document.createElement('article'); row.className = 'profile';
      const details = document.createElement('div'); details.className = 'profile-details';
      const title = document.createElement('strong'); title.textContent = profile.name;
      const description = document.createElement('p');
      const state = { active: 'Активен', provisioning: profile.provisioning_state === 'retrying' ? 'Повторяем настройку автоматически' : 'Настраивается', deleting: profile.deletion_state === 'retrying' ? 'Повторяем отзыв доступа автоматически' : 'Отзываем доступ…', expired: 'Истёк', disabled: 'Отключён' }[profile.status] || profile.status;
      description.textContent = `${state} · до ${date(profile.expires_at)}`;
      details.append(title, description); row.append(details);
      const actions = document.createElement('div'); actions.className = 'profile-actions';
      const view = document.createElement('button'); view.type = 'button'; view.className = 'secondary'; view.textContent = 'Смотреть';
      view.addEventListener('click', () => openInspection(profile)); actions.append(view);
      const link = subscription(profile);
      if (link) {
        const field = document.createElement('input'); field.readOnly = true; field.value = link; field.className = 'profile-link';
        field.setAttribute('aria-label', 'Ссылка подписки для ' + profile.name);
        field.addEventListener('focus', () => field.select()); details.append(field);
        if (profile.status === 'provisioning') {
          const hint = document.createElement('p'); hint.className = 'hint';
          hint.textContent = 'Ссылка создана. Подключение станет доступно после настройки.'; details.append(hint);
        }
        const button = document.createElement('button'); button.type = 'button'; button.className = 'secondary';
        button.textContent = 'Скопировать ссылку'; button.addEventListener('click', () => { watch(profile); copy(subscription(profile), profile.status === 'active'); }); actions.append(button);
      }
      const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'danger';
      remove.textContent = 'Удалить'; remove.disabled = profile.status === 'deleting' || deletingIds.has(profile.id);
      remove.addEventListener('click', () => removeProfile(profile, row)); actions.append(remove);
      row.append(actions);
      $('profiles').append(row);
    }
    return true;
  } catch (error) {
    $('list-status').textContent = 'Не удалось обновить список. Попробуем ещё раз автоматически.';
    needsPoll = true;
    if (token) status(error.message, true);
    return false;
  } finally {
    refreshing = false;
    $('refresh').disabled = false;
    if (token && needsPoll) pollTimer = setTimeout(refresh, 4000);
  }
}
const bytes = value => {
  const size = Math.max(0, Number(value) || 0);
  const power = size ? Math.min(4, Math.floor(Math.log(size) / Math.log(1024))) : 0;
  return `${(size / 1024 ** power).toLocaleString('ru-RU', { maximumFractionDigits: 2 })} ${['Б', 'КиБ', 'МиБ', 'ГиБ', 'ТиБ'][power]}`;
};
const timestamp = value => value ? new Date(value.includes('T') ? value : value.replace(' ', 'T') + 'Z').toLocaleString('ru-RU') : 'Нет данных';
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function section(title) {
  const node = element('section'); node.append(element('h3', title)); $('inspector-content').append(node); return node;
}
function table(target, headings, rows, empty) {
  if (!rows.length) { target.append(element('p', empty)); return; }
  const wrap = element('div', undefined, 'table-wrap');
  const grid = element('table'); const head = element('thead'); const tr = element('tr');
  for (const title of headings) { const th = element('th', title); th.scope = 'col'; tr.append(th); }
  head.append(tr); grid.append(head); const body = element('tbody');
  for (const values of rows) { const row = element('tr'); for (const value of values) row.append(element('td', String(value ?? '—'))); body.append(row); }
  grid.append(body); wrap.append(grid); target.append(wrap);
}
function openInspection(profile) {
  inspectedId = profile.id; domainOffset = 0; $('inspector-period').value = '0';
  $('inspector-title').textContent = 'Профиль: ' + profile.name;
  if (!$('inspector').open) $('inspector').showModal();
  loadInspection();
}
async function loadInspection() {
  const id = inspectedId; if (!id || !token) return;
  const generation = ++inspectionGeneration;
  $('inspector-content').replaceChildren();
  $('inspector-state').textContent = 'Загружаем трафик и диагностику…';
  $('inspector-refresh').disabled = true;
  try {
    const data = await request(`/admin/xray/clients/${encodeURIComponent(id)}/diagnostics?days=${$('inspector-period').value}&domain_offset=${domainOffset}`);
    if (generation !== inspectionGeneration || !$('inspector').open) return;
    renderInspection(data);
    $('inspector-state').textContent = 'Обновлено: ' + timestamp(data.generated_at);
  } catch (error) {
    if (generation === inspectionGeneration && $('inspector').open) $('inspector-state').textContent = 'Не удалось загрузить данные: ' + error.message;
  } finally {
    if (generation === inspectionGeneration) $('inspector-refresh').disabled = false;
  }
}
function renderInspection(data) {
  const traffic = data.traffic;
  const summary = section('Трафик');
  const totals = element('dl', undefined, 'traffic-summary');
  for (const [label, value] of [['За всё время', traffic.total_bytes], ['Получено', traffic.down_bytes], ['Отправлено', traffic.up_bytes], ['За выбранный период', traffic.period.total_bytes]]) {
    const item = element('div'); item.append(element('dt', label), element('dd', bytes(value))); totals.append(item);
  }
  summary.append(totals, element('p', `Последний учтённый трафик: ${timestamp(traffic.last_seen)}${traffic.last_node ? ' · ' + traffic.last_node : ''}`, 'hint'));
  summary.append(element('p', `Последний сбор счётчиков: ${timestamp(traffic.sampled_at)}. Обновляются примерно раз в минуту.`, 'hint'));
  if (traffic.stale) summary.append(element('p', 'Свежих показаний нет. Показаны сохранённые данные; нулевой счётчик не подтверждает отсутствие подключений.', 'observation-note'));
  if (traffic.limit_gb) summary.append(element('p', `Лимит: ${traffic.limit_gb} ГиБ`, 'hint'));
  table(section('По дням'), ['Дата (UTC)', 'Отправлено', 'Получено', 'Всего'], traffic.days.map(row => [row.date, bytes(row.up_bytes), bytes(row.down_bytes), bytes(row.total_bytes)]), 'За выбранный период учтённого трафика нет.');
  table(section('По серверам'), ['Сервер', 'Отправлено', 'Получено', 'Всего'], traffic.nodes.map(row => [row.node, bytes(row.up_bytes), bytes(row.down_bytes), bytes(row.total_bytes)]), 'Показаний по серверам пока нет.');
  if (traffic.history_truncated) $('inspector-content').append(element('p', 'Таблицы показывают последние 4000 дней и до 200 серверов. Общие суммы включают весь выбранный период.', 'hint'));
  const activity = data.activity; const domains = section('Домены соединений');
  domains.append(element('p', `Наблюдения из журналов за последние ${activity.retention_days} дней. Это адреса соединений, без содержимого страниц. Последний сбор: ${timestamp(activity.updated_at)}.`, 'hint'));
  if (activity.ambiguous) domains.append(element('p', 'Нельзя однозначно сопоставить записи этому профилю. Список доменов недоступен.', 'observation-note'));
  else {
    table(domains, ['Домен', 'Соединений', 'Серверы', 'Последнее наблюдение'], activity.domains.map(row => [row.domain, row.hits, (row.nodes || []).join(', '), timestamp(row.last_seen)]), 'Зарегистрированных доменов пока нет. Журналы не охватывают весь трафик и обновляются примерно раз в 10 минут.');
    const pager = element('div', undefined, 'inspector-pagination');
    pager.append(element('p', activity.total ? `${activity.offset + 1}–${Math.min(activity.offset + activity.limit, activity.total)} из ${activity.total}` : '0 записей', 'hint'));
    for (const [label, offset, disabled] of [['Назад', Math.max(0, activity.offset - activity.limit), activity.offset === 0], ['Далее', activity.offset + activity.limit, activity.offset + activity.limit >= activity.total]]) {
      const button = element('button', label, 'secondary'); button.disabled = disabled;
      button.addEventListener('click', () => { domainOffset = offset; loadInspection(); }); pager.append(button);
    }
    domains.append(pager);
  }
  const failures = section('Зафиксированные сбои');
  failures.append(element('p', 'Здесь сохраняются ошибки настройки и отзыва доступа. Сбои приложения Happ на устройстве не передаются серверу; история до включения журнала могла не сохраниться.', 'hint'));
  failures.append(element('p', `Попыток настройки: ${data.failures.installation_attempts}. Попыток отзыва: ${data.failures.deletion_attempts}.`, 'hint'));
  if (!data.failures.events.length) failures.append(element('p', 'Зафиксированных ошибок настройки и отзыва доступа нет.'));
  for (const event of [...data.failures.events].reverse()) {
    const node = element('div', undefined, 'failure');
    const phase = event.phase === 'deletion' ? 'Отзыв доступа' : 'Настройка доступа';
    const message = { TimeoutError: 'Сервер не ответил вовремя', RuntimeError: 'Сервер не подтвердил выполнение операции', MissingIngressAcknowledgement: 'Не все серверы подтвердили отзыв доступа' }[event.code] || 'Операция временно не выполнена';
    node.append(element('strong', `${phase}: ${message}`), element('p', `${timestamp(event.at)} · ${event.code}`, 'hint'));
    if (event.phase === 'provisioning' && data.profile.ready_at && (!event.at || event.at <= data.profile.ready_at)) node.append(element('p', 'Доступ восстановлен: ' + timestamp(data.profile.ready_at)));
    failures.append(node);
  }
  if (data.failures.history_truncated) failures.append(element('p', `Показаны последние 200 событий; всего записано: ${data.failures.total_recorded}.`, 'hint'));
  const routes = section('Состояние маршрутов');
  routes.append(element('p', 'Общие проверки доступности маршрутов профиля. Они не подтверждают сбой у конкретного пользователя.', 'hint'));
  table(routes, ['Маршрут', 'Состояние', 'Задержка', 'Проверено'], data.routes.map(row => [row.name, { up: 'Доступен', down: 'Недоступен', degraded: 'Нестабилен', unknown: 'Нет свежей проверки' }[row.status] || 'Нет данных', row.latency_ms == null ? '—' : row.latency_ms + ' мс', timestamp(row.checked_at)]), 'Данные о маршрутах ещё не получены.');
}
$('inspector-close').addEventListener('click', () => $('inspector').close());
$('inspector').addEventListener('close', () => { inspectionGeneration++; inspectedId = null; $('inspector-content').replaceChildren(); });
$('inspector-refresh').addEventListener('click', loadInspection);
$('inspector-period').addEventListener('change', loadInspection);
$('login-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.submitter; button.disabled = true;
  try {
    const result = await request('/auth/admin/login', { method: 'POST', body: JSON.stringify({ username: $('username').value.trim(), password: $('password').value }) });
    token = result.token; sessionStorage.setItem('teavpn_profile_token', token);
    $('password').value = ''; signedIn(true); status(''); await refresh();
  } catch (error) { status(error.message, true); }
  finally { button.disabled = false; }
});
$('create-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (submitting || !token) return;
  if (!pending) {
    const name = $('client-name').value.trim();
    const days = Number($('days').value);
    if (!name || !Number.isInteger(days) || days < 1 || days > 366) { status('Укажите имя и срок от 1 до 366 дней.', true); return; }
    pendingRequest({ key: crypto.randomUUID(), body: { name, email: $('client-email').value.trim() || null, expires_days: days } });
  }
  const operation = pending;
  submitting = true;
  const button = event.submitter; button.disabled = true;
  status('Отправляем заявку на выдачу VPN…');
  try {
    const profile = await request('/admin/xray/clients', { method: 'POST',
      headers: { 'Idempotency-Key': operation.key }, body: JSON.stringify(operation.body) });
    acknowledged(profile);
    await refresh();
  } catch (error) {
    if ([400, 401, 403, 409, 410, 422].includes(error.status)) {
      pendingRequest(null); status(error.message, true);
    } else {
      await refresh();
      if (pending && token) status('Ответ сервера не получен. Проверяем выдачу автоматически. «Повторить отправку» продолжит тот же запрос без создания дубля.', true);
    }
  } finally { submitting = false; button.disabled = false; }
});
$('copy-result').addEventListener('click', () => copy($('subscription').value, $('result').dataset.ready === 'true'));
$('refresh').addEventListener('click', () => { status(''); refresh(); });
$('logout').addEventListener('click', () => { logout(); status('Вы вышли из аккаунта.'); });
pendingRequest(pending);
if (pending) {
  $('client-name').value = pending.body.name; $('client-email').value = pending.body.email || ''; $('days').value = pending.body.expires_days;
}
signedIn(Boolean(token));
if (token) refresh();
