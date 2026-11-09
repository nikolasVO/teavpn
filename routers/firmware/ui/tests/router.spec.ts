import { test, expect, type Page, type Route } from '@playwright/test';
import type { RouterStatus } from '../src/api';

function fixture() {
  return {
    bootstrap: { authenticated: true, setupRequired: false, csrfToken: 'test-csrf' },
    status: {
      router: { model: 'Xiaomi Router AX3000T RD23', firmware: 'TeaVPN 0.1.0', uptime: 94000, wanIp: '192.0.2.1', online: true },
      wifi: { ssid2g: 'TeaHome', ssid5g: 'TeaHome_5G' } as RouterStatus['wifi'],
      devices: [{ name: 'Телефон', ip: '192.168.1.10', mac: '02:00:00:00:00:01', connection: 'Wi-Fi 5 ГГц' }],
    },
    vpn: {
      enabled: false, connected: false, selectedCountry: 'NL',
      countries: [{ id: 'NL', name: 'Нидерланды' }, { id: 'DE', name: 'Германия' }],
      subscription: { status: 'annual' as string, expiresAt: '2027-11-05T00:00:00Z', paymentUrl: 'https://vpntea.store/account' },
      pairing: { paired: true } as Record<string, unknown>, bypassDomains: ['gosuslugi.ru'],
    },
  };
}
type State = ReturnType<typeof fixture>;
async function mock(page: Page, state: State, extra?: (route: Route, endpoint: string) => Promise<boolean>) {
  const writes: { endpoint: string; method: string; body: Record<string, unknown> }[] = [];
  await page.route('**/cgi-bin/teavpn/**', async route => {
    const endpoint = new URL(route.request().url()).pathname.split('/').at(-1)!;
    if (extra && await extra(route, endpoint)) return;
    const method = route.request().method();
    const body = method === 'GET' ? {} : route.request().postDataJSON() as Record<string, unknown>;
    if (method !== 'GET') {
      expect(route.request().headers()['x-csrf-token']).toBe('test-csrf');
      expect(body._csrf).toBe('test-csrf');
      const { _csrf, ...businessBody } = body;
      writes.push({ endpoint, method, body: businessBody });
    }
    if (endpoint === 'vpn' && method === 'POST') {
      if (typeof body.enabled === 'boolean') { state.vpn.enabled = body.enabled; state.vpn.connected = false; }
      if (typeof body.country === 'string') state.vpn.selectedCountry = body.country;
    }
    if (endpoint === 'bypass') state.vpn.bypassDomains = method === 'DELETE' ? state.vpn.bypassDomains.filter(value => value !== body.domain) : [...state.vpn.bypassDomains, String(body.domain)];
    if (endpoint === 'pair') state.vpn.pairing = { paired: false, userCode: 'TEA-1234', verificationUri: 'https://vpntea.store/router/activate', expiresAt: new Date(Date.now() + 600_000).toISOString() };
    if (endpoint === 'login' || endpoint === 'setup') state.bootstrap.authenticated = true;
    const result = endpoint === 'wifi' || endpoint === 'wan' ? { ok: true } : endpoint === 'bootstrap' || endpoint === 'login' || endpoint === 'setup' ? state.bootstrap : endpoint === 'status' ? state.status : endpoint === 'pair' ? state.vpn.pairing : state.vpn;
    await route.fulfill({ json: result });
  });
  return writes;
}
async function openVpn(page: Page) {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Состояние сети' })).toBeVisible();
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'VPN для всех устройств' })).toBeVisible();
}
async function openSettings(page: Page) {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Состояние сети' })).toBeVisible();
  await expect(page.getByText('TeaHome', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Настройки', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Настройки сети' })).toBeVisible();
}

test('Wi-Fi defaults to protected for older status APIs and an unchanged password is omitted', async ({ page }) => {
  const state = fixture(), writes = await mock(page, state);
  await openSettings(page);
  await expect(page.getByLabel('Защита Wi-Fi')).toHaveValue('protected');
  await expect(page.getByLabel('Новый пароль Wi-Fi')).toHaveValue('');
  await page.getByLabel('Имя сети 2,4 ГГц').fill('Renamed Home');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Настройки Wi-Fi применены');
  expect(writes).toEqual([{ endpoint: 'wifi', method: 'POST', body: { ssid2g: 'Renamed Home', ssid5g: 'TeaHome_5G' } }]);
});

test('explicit open Wi-Fi sends no password and clears a previously typed draft', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.wifi, { security2g: 'protected', security5g: 'protected', hasPassword2g: true, hasPassword5g: true });
  const writes = await mock(page, state);
  await openSettings(page);
  await page.getByLabel('Новый пароль Wi-Fi').fill('Private-Draft-Password');
  await page.getByLabel('Защита Wi-Fi').selectOption('open');
  await expect(page.getByLabel('Новый пароль Wi-Fi')).toHaveCount(0);
  await expect(page.getByText('Подключение к этой сети будет без пароля.')).toBeVisible();
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Настройки Wi-Fi применены');
  expect(writes).toEqual([{ endpoint: 'wifi', method: 'POST', body: { ssid2g: 'TeaHome', ssid5g: 'TeaHome_5G', security: 'open' } }]);
  await page.getByLabel('Защита Wi-Fi').selectOption('protected');
  await expect(page.getByLabel('Новый пароль Wi-Fi')).toHaveValue('');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('8–63');
  expect(writes).toHaveLength(1);
  expect(await page.evaluate(() => ({ local: { ...localStorage }, session: { ...sessionStorage } }))).toEqual({ local: {}, session: {} });
});

test('protected Wi-Fi accepts eight characters and rejects short or edge-spaced passwords', async ({ page }) => {
  const state = fixture(), writes = await mock(page, state);
  await openSettings(page);
  const password = page.getByLabel('Новый пароль Wi-Fi');
  await expect(password).toHaveAttribute('maxlength', '63');
  for (const invalid of ['1234567', ' abcdefg', 'abcdefg ']) {
    await password.fill(invalid);
    await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
    await expect(page.getByRole('alert')).toContainText('8–63');
    expect(writes).toHaveLength(0);
  }
  await password.fill('abc defg');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Настройки Wi-Fi применены');
  expect(writes).toEqual([{ endpoint: 'wifi', method: 'POST', body: { ssid2g: 'TeaHome', ssid5g: 'TeaHome_5G', password: 'abc defg' } }]);
  await expect(password).toHaveValue('');
});

test('an existing open network stays open until protected mode receives a new password', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.wifi, { security2g: 'open', security5g: 'open', hasPassword2g: false, hasPassword5g: false });
  const writes = await mock(page, state);
  await openSettings(page);
  await expect(page.getByLabel('Защита Wi-Fi')).toHaveValue('open');
  await expect(page.getByLabel('Новый пароль Wi-Fi')).toHaveCount(0);
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Настройки Wi-Fi применены');
  expect(writes[0].body).toEqual({ ssid2g: 'TeaHome', ssid5g: 'TeaHome_5G', security: 'open' });
  await page.getByLabel('Защита Wi-Fi').selectOption('protected');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('8–63');
  expect(writes).toHaveLength(1);
  await page.getByLabel('Новый пароль Wi-Fi').fill('12345678');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect.poll(() => writes.length).toBe(2);
  expect(writes[1].body).toEqual({ ssid2g: 'TeaHome', ssid5g: 'TeaHome_5G', security: 'protected', password: '12345678' });
});

test('mixed Wi-Fi bands preserve their modes until the owner explicitly selects a shared mode', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.wifi, { security2g: 'open', security5g: 'protected', hasPassword2g: false, hasPassword5g: true });
  const writes = await mock(page, state);
  await openSettings(page);
  await expect(page.getByLabel('Защита Wi-Fi')).toHaveValue('preserve');
  await expect(page.getByLabel('Новый пароль Wi-Fi')).toHaveCount(0);
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Настройки Wi-Fi применены');
  expect(writes[0].body).toEqual({ ssid2g: 'TeaHome', ssid5g: 'TeaHome_5G' });
  await page.getByLabel('Защита Wi-Fi').selectOption('protected');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('8–63');
  expect(writes).toHaveLength(1);
});

test('stored Wi-Fi keys are never populated or shown and failed saves keep only the new local draft', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.wifi, { security2g: 'protected', security5g: 'protected', hasPassword2g: true, hasPassword5g: true, password: 'Server-Key-Must-Not-Be-Shown' });
  const writes = await mock(page, state, async (route, endpoint) => {
    if (endpoint === 'wifi') { await route.fulfill({ status: 503, json: { error: 'Wi-Fi не сохранён' } }); return true; }
    return false;
  });
  await openSettings(page);
  await expect(page.getByLabel('Новый пароль Wi-Fi')).toHaveValue('');
  await expect(page.getByText('Server-Key-Must-Not-Be-Shown')).toHaveCount(0);
  await page.getByLabel('Новый пароль Wi-Fi').fill('Local-New-Draft-Password');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Wi-Fi не сохранён');
  await expect(page.getByLabel('Новый пароль Wi-Fi')).toHaveValue('Local-New-Draft-Password');
  expect(writes).toHaveLength(0);
});

test('settings opened during initial loading adopt the reported open mode without a write', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.wifi, { security2g: 'open', security5g: 'open', hasPassword2g: false, hasPassword5g: false });
  let held: Route | undefined;
  const writes = await mock(page, state, async (route, endpoint) => {
    if (endpoint === 'status') { held = route; return true; }
    return false;
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Настройки', exact: true }).click();
  await expect(page.getByLabel('Защита Wi-Fi')).toBeDisabled();
  await expect.poll(() => Boolean(held)).toBe(true);
  await held!.fulfill({ json: state.status });
  await expect(page.getByLabel('Защита Wi-Fi')).toHaveValue('open');
  await expect(page.getByLabel('Имя сети 2,4 ГГц')).toHaveValue('TeaHome');
  await expect(page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true })).toBeEnabled();
  expect(writes).toHaveLength(0);
});

for (const invalid of [{ security2g: 'unexpected-encryption' }, { hasPassword5g: 'yes' }]) {
  test(`invalid Wi-Fi security metadata disables network changes: ${Object.keys(invalid)[0]}`, async ({ page }) => {
    const state = fixture(); Object.assign(state.status.wifi, invalid);
    const writes = await mock(page, state);
    await page.goto('/');
    await expect(page.getByRole('alert')).toContainText('некорректный ответ');
    await page.getByRole('button', { name: 'Настройки', exact: true }).click();
    await expect(page.getByLabel('Защита Wi-Fi')).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true })).toBeDisabled();
    expect(writes).toHaveLength(0);
  });
}

test('VPN uses backend enabled state and does not claim a confirmed connection', async ({ page }) => {
  const state = fixture(), writes = await mock(page, state);
  await openVpn(page);
  const toggle = page.getByRole('switch', { name: 'Включить VPN' });
  await expect(toggle).not.toBeChecked();
  await toggle.click();
  await expect(toggle).toBeChecked();
  await expect(page.getByTestId('vpn-connection')).toHaveText('Включён · ожидаем подтверждения подключения');
  await expect(page.getByTestId('vpn-connection')).not.toHaveText(/^Подключён/);
  await toggle.click();
  await expect(toggle).not.toBeChecked();
  expect(writes).toEqual([
    { endpoint: 'vpn', method: 'POST', body: { enabled: true } },
    { endpoint: 'vpn', method: 'POST', body: { enabled: false } },
  ]);
});

test('writes include a JSON CSRF token when native uhttpd omits custom CGI headers', async ({ page }) => {
  const state = fixture();
  const requests: { url: string; body: Record<string, unknown>; header: string | undefined }[] = [];
  await mock(page, state, async (route, endpoint) => {
    if (endpoint === 'vpn' && route.request().method() === 'POST') requests.push({
      url: route.request().url(), body: route.request().postDataJSON(), header: route.request().headers()['x-csrf-token'],
    });
    return false;
  });
  await openVpn(page);
  await page.getByRole('switch').click();
  await expect(page.getByRole('switch')).toBeChecked();
  expect(requests).toHaveLength(1);
  expect(requests[0].body).toEqual({ enabled: true, _csrf: 'test-csrf' });
  expect(requests[0].header).toBe('test-csrf');
  expect(new URL(requests[0].url).search).toBe('');
});

test('failed VPN and country mutations preserve the last confirmed values', async ({ page }) => {
  const state = fixture();
  await mock(page, state, async (route, endpoint) => {
    if (endpoint === 'vpn' && route.request().method() === 'POST') { await route.fulfill({ status: 503, json: { error: 'Сервер недоступен' } }); return true; }
    return false;
  });
  await openVpn(page);
  await page.getByRole('switch').click();
  await expect(page.getByRole('alert')).toContainText('Сервер недоступен');
  await expect(page.getByRole('switch')).not.toBeChecked();
  await page.getByLabel('Страна VPN').selectOption('DE');
  await expect(page.getByLabel('Страна VPN')).toHaveValue('NL');
  await expect(page.getByTestId('vpn-connection')).toHaveText('VPN выключен');
});

test('unpaid subscription links to TeaVPN and unknown subscriptions cannot enable VPN', async ({ page }) => {
  const state = fixture(); state.vpn.subscription.status = 'unpaid'; state.vpn.subscription.paymentUrl = 'https://malicious.example/';
  await mock(page, state);
  await openVpn(page);
  await expect(page.getByText('MAX не оплачен', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Оплатить на сайте TeaVPN' })).toHaveAttribute('href', 'https://vpntea.store');
  await expect(page.getByRole('switch')).toBeDisabled();
  state.vpn.subscription.status = 'unknown';
  await page.reload();
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByText('Подписка не определена', { exact: true })).toBeVisible();
  await expect(page.getByRole('switch')).toBeDisabled();
});

test('bypass validates DNS names and changes only direct-routing rules', async ({ page }) => {
  const state = fixture(); state.vpn.enabled = true; state.vpn.connected = true;
  const writes = await mock(page, state);
  await openVpn(page);
  const input = page.getByLabel('Домен без VPN');
  await input.fill('https://example.com/path');
  await page.getByRole('button', { name: 'Добавить сайт' }).click();
  await expect(page.getByRole('alert')).toContainText('без https://');
  expect(writes).toHaveLength(0);
  await input.fill('EXAMPLE.com.');
  await page.getByRole('button', { name: 'Добавить сайт' }).click();
  await expect(page.getByText('example.com', { exact: true })).toBeVisible();
  await expect(page.getByRole('switch')).toBeChecked();
  await page.getByRole('button', { name: 'Удалить example.com', exact: true }).click();
  await expect(page.getByText('example.com', { exact: true })).not.toBeVisible();
  expect(writes).toEqual([
    { endpoint: 'bypass', method: 'POST', body: { domain: 'example.com' } },
    { endpoint: 'bypass', method: 'DELETE', body: { domain: 'example.com' } },
  ]);
});

test('failed bypass save keeps typed domain and does not fabricate a rule', async ({ page }) => {
  const state = fixture();
  await mock(page, state, async (route, endpoint) => {
    if (endpoint === 'bypass') { await route.fulfill({ status: 500, json: { error: 'Правило не сохранено' } }); return true; }
    return false;
  });
  await openVpn(page);
  await page.getByLabel('Домен без VPN').fill('example.com');
  await page.getByRole('button', { name: 'Добавить сайт' }).click();
  await expect(page.getByRole('alert')).toContainText('Правило не сохранено');
  await expect(page.getByLabel('Домен без VPN')).toHaveValue('example.com');
  await expect(page.getByRole('button', { name: 'Удалить example.com' })).toHaveCount(0);
});

test('device pairing presents a user code and polls for account confirmation', async ({ page }) => {
  await page.clock.install();
  const state = fixture(); state.vpn.pairing = { paired: false }; state.vpn.subscription.status = 'unknown';
  const writes = await mock(page, state);
  await openVpn(page);
  await page.getByRole('button', { name: 'Привязать аккаунт' }).click();
  await expect(page.getByText('TEA-1234')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Подтвердить на сайте' })).toHaveAttribute('href', 'https://vpntea.store/router/activate');
  expect(writes).toEqual([{ endpoint: 'pair', method: 'POST', body: {} }]);
  state.vpn.pairing = { paired: true }; state.vpn.subscription.status = 'lifetime';
  await page.clock.runFor(5100);
  await expect(page.getByText('Роутер привязан к вашему аккаунту.')).toBeVisible();
  await expect(page.getByText('MAX навсегда', { exact: true })).toBeVisible();
});

test('offline API shows unknown connection and does not invent a subscription', async ({ page }) => {
  const state = fixture();
  await mock(page, state, async (route, endpoint) => {
    if (endpoint !== 'bootstrap') { await route.abort('failed'); return true; }
    return false;
  });
  await openVpn(page);
  await expect(page.getByRole('alert')).toContainText('Нет связи с роутером');
  await expect(page.getByTestId('vpn-connection')).toHaveText('Состояние неизвестно');
  await expect(page.getByText('Состояние неизвестно', { exact: true })).toHaveCount(2);
  await expect(page.getByText('MAX не оплачен', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('switch')).toBeDisabled();
});

test('malformed API JSON becomes an explicit error instead of a fabricated status', async ({ page }) => {
  const state = fixture();
  await mock(page, state, async (route, endpoint) => {
    if (endpoint === 'vpn') { await route.fulfill({ json: { connected: true } }); return true; }
    return false;
  });
  await openVpn(page);
  await expect(page.getByRole('alert')).toContainText('некорректный ответ');
  await expect(page.getByTestId('vpn-connection')).toHaveText('Состояние неизвестно');
  await expect(page.getByRole('switch')).toBeDisabled();
});

test('an old poll cannot overwrite a completed VPN mutation', async ({ page }) => {
  await page.clock.install();
  const state = fixture();
  let held: Route | undefined, hold = false;
  await mock(page, state, async (route, endpoint) => {
    if (hold && endpoint === 'vpn' && route.request().method() === 'GET') { held = route; return true; }
    return false;
  });
  await openVpn(page);
  hold = true;
  await page.clock.runFor(10_100);
  await expect.poll(() => Boolean(held)).toBe(true);
  await page.getByRole('switch').click();
  await expect(page.getByRole('switch')).toBeChecked();
  await held!.fulfill({ json: { ...state.vpn, enabled: false } });
  await page.waitForTimeout(50);
  await expect(page.getByRole('switch')).toBeChecked();
});

test('first boot creates an admin password and no credentials enter browser storage', async ({ page }) => {
  const state = fixture(); state.bootstrap.authenticated = false; state.bootstrap.setupRequired = true;
  const writes = await mock(page, state);
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Настройка роутера' })).toBeVisible();
  await page.getByLabel('Пароль администратора', { exact: true }).fill('A-strong-test-password');
  await page.getByLabel('Повторите пароль').fill('A-strong-test-password');
  await page.getByRole('button', { name: 'Сохранить пароль' }).click();
  await expect(page.getByRole('heading', { name: 'Состояние сети' })).toBeVisible();
  expect(writes[0]).toEqual({ endpoint: 'setup', method: 'POST', body: { password: 'A-strong-test-password' } });
  expect(await page.evaluate(() => ({ local: { ...localStorage }, session: { ...sessionStorage } }))).toEqual({ local: {}, session: {} });
});

test('preview is explicit and mobile navigation remains usable', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/?demo=1');
  await expect(page.getByText(/Демонстрация интерфейса/)).toBeVisible();
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'VPN для всех устройств' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('mobile uses the TeaVPN terminal palette and offers a light theme', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto('/?demo=1');
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'VPN для всех устройств' })).toBeVisible();
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    for (const name of ['Статус', 'Устройства', 'Настройки', 'Дополнительно', 'TeaVPN']) {
      await page.getByRole('button', { name, exact: true }).click();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${name} overflows at ${width}px`).toBe(true);
    }
  }
  await page.screenshot({ path: 'screenshots/teavpn-desktop.png', fullPage: true });
  await page.getByRole('button', { name: 'Статус', exact: true }).click();
  await page.screenshot({ path: 'screenshots/status-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor)).toBe('rgb(5, 8, 7)');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: 'screenshots/teavpn-mobile-dark.png', fullPage: true });
  await page.getByRole('button', { name: 'Включить светлую тему' }).click();
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor)).toBe('rgb(243, 245, 239)');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: 'screenshots/teavpn-mobile-light.png', fullPage: true });
});
