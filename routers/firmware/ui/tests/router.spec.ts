import { test, expect, type Page, type Route } from '@playwright/test';
import type { Device, DeviceWifi, RouterStatus, RouterUpdates } from '../src/api';

function fixture() {
  return {
    bootstrap: { authenticated: true, setupRequired: false, csrfToken: 'test-csrf' },
    status: {
      router: { model: 'Xiaomi Router AX3000T RD23', firmware: 'TeaVPN 0.1.0', uptime: 94000, wanIp: '192.0.2.1', online: true, internetVerified: false } as RouterStatus['router'],
      wifi: { ssid2g: 'TeaHome', ssid5g: 'TeaHome_5G', ssidVpn5g: 'TeaVPN_5', splitConfigured: true, security2g: 'protected', security5g: 'protected', securityVpn5g: 'protected', hasPassword2g: true, hasPassword5g: true, hasPasswordVpn5g: true } as RouterStatus['wifi'],
      devices: [{ name: 'Телефон', ip: '192.168.1.10', mac: '02:00:00:00:00:01', connection: 'Wi-Fi 5 ГГц' }] as Device[],
    },
    vpn: {
      enabled: false, connected: false, directAllowed: false, selectedCountry: 'NL',
      countries: [{ id: 'NL', name: 'Нидерланды' }, { id: 'DE', name: 'Германия' }],
      subscription: { status: 'annual' as string, expired: false, expiresAt: '2027-11-05T00:00:00Z', paymentUrl: 'https://vpntea.store/account' },
      pairing: { paired: true } as Record<string, unknown>, bypassDomains: ['gosuslugi.ru'],
    },
    updates: { policy: { mode: 'automatic', channel: 'stable', window_start: 3, window_end: 5 },
      status: { state: 'healthy', release_id: 'runtime-fixture-01', installed_sequence: 1 }, enrolled: true, updaterAvailable: true } as RouterUpdates,
  };
}
type State = ReturnType<typeof fixture>;

test('reserve exit is shown while the selected country remains the user preference', async ({ page }) => {
  const state = fixture();
  Object.assign(state.vpn, { enabled: true, connected: true, selectedCountry: 'DE', effectiveCountry: 'NL', failoverActive: true });
  const writes = await mock(page, state);
  await openVpn(page);
  await expect(page.getByLabel('Страна VPN')).toHaveValue('DE');
  await expect(page.getByTestId('vpn-connection')).toHaveText('Подключён · Нидерланды');
  await expect(page.getByText(/Сейчас используется резерв: Нидерланды/)).toBeVisible();
  expect(writes).toEqual([]);
});

test('RU outage warning clears after recovery without changing the selected country', async ({ page }) => {
  const state = fixture();
  Object.assign(state.vpn, { enabled: true, connected: true, selectedCountry: 'DE', directFallbackActive: true, russianServicesAvailable: false });
  const writes = await mock(page, state);
  await openVpn(page);
  await expect(page.getByRole('alert').filter({ hasText: 'Резервный VPN' })).toBeVisible();
  await expect(page.getByLabel('Страна VPN')).toHaveValue('DE');
  Object.assign(state.vpn, { directFallbackActive: false, russianServicesAvailable: true });
  await page.reload();
  await expect(page.getByText(/Резервный VPN: российские серверы недоступны/)).toHaveCount(0);
  expect(writes).toEqual([]);
});

async function mock(page: Page, state: State, extra?: (route: Route, endpoint: string) => Promise<boolean>) {
  const writes: { endpoint: string; method: string; body: Record<string, unknown> }[] = [];
  await page.route('**/cgi-bin/teavpn/**', async route => {
    const endpoint = new URL(route.request().url()).pathname.split('/cgi-bin/teavpn/')[1];
    if (extra && await extra(route, endpoint)) return;
    const method = route.request().method();
    const body = method === 'GET' ? {} : route.request().postDataJSON() as Record<string, unknown>;
    if (method !== 'GET') {
      expect(route.request().headers()['x-csrf-token']).toBe('test-csrf');
      expect(body._csrf).toBe('test-csrf');
      const { _csrf, ...businessBody } = body;
      writes.push({ endpoint, method, body: businessBody });
    }
    if (endpoint === 'wifi/ensure') Object.assign(state.status.wifi, { ssid2g: 'tea_2.4', ssid5g: 'tea_5', ssidVpn5g: 'teavpn_5', splitConfigured: true });
    if (endpoint === 'vpn' && method === 'POST') {
      if (typeof body.enabled === 'boolean') { state.vpn.enabled = body.enabled; state.vpn.connected = false; }
      if (typeof body.country === 'string') state.vpn.selectedCountry = body.country;
    }
    if (endpoint === 'bypass') state.vpn.bypassDomains = method === 'DELETE' ? state.vpn.bypassDomains.filter(value => value !== body.domain) : [...state.vpn.bypassDomains, String(body.domain)];
    if (endpoint === 'pair') state.vpn.pairing = { paired: false, userCode: 'TEA-1234', verificationUri: 'https://vpntea.store/router/activate', expiresAt: new Date(Date.now() + 600_000).toISOString() };
    if (endpoint === 'login' || endpoint === 'setup') state.bootstrap.authenticated = true;
    if (endpoint === 'devices' && method === 'POST') state.status.devices = state.status.devices.map(device => device.mac === body.mac ? { ...device, name: String(body.name), internetBlocked: body.internetBlocked === true, allowedWifi: body.allowedWifi as DeviceWifi[] } : device);
    if (endpoint === 'updates' && method === 'POST') { const { _csrf, ...policy } = body; state.updates.policy = policy as unknown as RouterUpdates['policy']; }
    const result = endpoint === 'updates/install' ? { ok: true, scheduled: true, release_id: body.release_id } : endpoint === 'updates' ? state.updates : endpoint === 'devices' ? { ok: true, devices: state.status.devices } : endpoint === 'wifi' || endpoint === 'wifi/ensure' || endpoint === 'wan' ? { ok: true } : endpoint === 'bootstrap' || endpoint === 'login' || endpoint === 'setup' ? state.bootstrap : endpoint === 'status' ? state.status : endpoint === 'pair' ? state.vpn.pairing : state.vpn;
    await route.fulfill({ json: result });
  });
  return writes;
}
async function openVpn(page: Page) {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Состояние сети' })).toBeVisible();
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'VPN для сети 5 ГГц' })).toBeVisible();
}
async function openSettings(page: Page) {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Состояние сети' })).toBeVisible();
  await expect(page.getByText('TeaHome', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Настройки', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Настройки сети' })).toBeVisible();
}
async function openDevices(page: Page) {
  await page.goto('/');
  await expect(page.getByText('TeaHome', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Устройства', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Подключённые устройства' })).toBeVisible();
}

test('update preferences save exact authenticated policy without starting an installation', async ({ page }) => {
  const state = fixture(), writes = await mock(page, state);
  await openSettings(page);
  const card = page.getByRole('region', { name: 'Обновления TeaVPN', exact: true });
  await expect(card.getByText('Обновление установлено', { exact: true })).toBeVisible();
  await card.getByLabel('Режим обновлений', { exact: true }).selectOption('notify');
  await card.getByLabel('Канал обновлений', { exact: true }).selectOption('pilot');
  await card.getByLabel('Начало окна установки', { exact: true }).selectOption('23');
  await card.getByLabel('Конец окна установки', { exact: true }).selectOption('2');
  await expect(card.getByText(/Автоматическая установка выключена/)).toBeVisible();
  await card.getByRole('button', { name: 'Сохранить обновления', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Настройки обновлений сохранены' })).toBeVisible();
  expect(writes).toEqual([{ endpoint: 'updates', method: 'POST', body: { mode: 'notify', channel: 'pilot', window_start: 23, window_end: 2 } }]);
});

test('older firmware missing update endpoint leaves Wi-Fi and WAN settings usable', async ({ page }) => {
  await mock(page, fixture(), async (route, endpoint) => {
    if (endpoint !== 'updates') return false;
    await route.fulfill({ status: 404, json: { error: 'Страница не найдена' } }); return true;
  });
  await openSettings(page);
  const card = page.getByRole('region', { name: 'Обновления TeaVPN', exact: true });
  await expect(card.getByRole('status')).toContainText('нужна первая установка');
  await expect(page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true })).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Сохранить интернет', exact: true })).toBeEnabled();
  await expect(card.getByRole('button', { name: 'Сохранить обновления', exact: true })).toHaveCount(0);
});

test('failed update policy save retains user draft and does not announce success', async ({ page }) => {
  const state = fixture();
  await mock(page, state, async (route, endpoint) => {
    if (endpoint !== 'updates' || route.request().method() !== 'POST') return false;
    await route.fulfill({ status: 400, json: { error: { message: 'Проверьте часы обновления' } } }); return true;
  });
  await openSettings(page);
  const card = page.getByRole('region', { name: 'Обновления TeaVPN', exact: true });
  await card.getByLabel('Режим обновлений', { exact: true }).selectOption('manual');
  await card.getByRole('button', { name: 'Сохранить обновления', exact: true }).click();
  await expect(card.getByRole('alert')).toHaveText('Проверьте часы обновления');
  await expect(card.getByLabel('Режим обновлений', { exact: true })).toHaveValue('manual');
  await expect(page.getByText('Настройки обновлений сохранены.', { exact: true })).toHaveCount(0);
});

test('invalid update reply is isolated to its card and cannot enable its controls', async ({ page }) => {
  const state = fixture();
  await mock(page, state, async (route, endpoint) => {
    if (endpoint !== 'updates') return false;
    await route.fulfill({ json: { ...state.updates, policy: { ...state.updates.policy, window_start: true } } }); return true;
  });
  await openSettings(page);
  const card = page.getByRole('region', { name: 'Обновления TeaVPN', exact: true });
  await expect(card.getByRole('alert')).toHaveText('Роутер вернул некорректный ответ.');
  await expect(card.getByLabel('Режим обновлений', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true })).toBeEnabled();
});

test('notification mode shows an offered package without changing policy or starting installation', async ({ page }) => {
  const state = fixture(); state.updates.policy.mode = 'notify';
  state.updates.offer = { release_id: 'runtime-new-02', campaign_id: 'campaign-2', channel: 'stable' };
  const writes = await mock(page, state);
  await openSettings(page);
  const card = page.getByRole('region', { name: 'Обновления TeaVPN', exact: true });
  await expect(card.getByText('runtime-new-02 · Стабильный')).toBeVisible();
  await expect(card.getByRole('status')).toContainText('Автоматическая установка выключена');
  expect(writes).toEqual([]);
});

test('manual update button submits only the offered release with CSRF and keeps update policy', async ({ page }) => {
  const state = fixture(); state.updates.policy.mode = 'manual';
  state.updates.offer = { release_id: 'runtime-new-02', campaign_id: 'campaign-2', channel: 'stable' };
  const before = structuredClone(state.updates.policy), writes = await mock(page, state);
  await openSettings(page);
  const card = page.getByRole('region', { name: 'Обновления TeaVPN', exact: true });
  await card.getByRole('button', { name: 'Установить сейчас', exact: true }).click();
  await expect(card.getByRole('status').filter({ hasText: 'Установка запущена.' })).toBeVisible();
  await expect(card.getByRole('button', { name: 'Установка запущена', exact: true })).toBeDisabled();
  expect(writes).toEqual([{ endpoint: 'updates/install', method: 'POST', body: { release_id: 'runtime-new-02' } }]);
  expect(state.updates.policy).toEqual(before);
});

test('manual installation remains unavailable for a package from a different saved channel', async ({ page }) => {
  const state = fixture(); state.updates.policy.mode = 'manual';
  state.updates.offer = { release_id: 'runtime-pilot-02', campaign_id: 'campaign-2', channel: 'pilot' };
  const writes = await mock(page, state);
  await openSettings(page);
  const card = page.getByRole('region', { name: 'Обновления TeaVPN', exact: true });
  await expect(card.getByText('runtime-pilot-02 · Пилотный')).toBeVisible();
  await expect(card.getByRole('button', { name: 'Установить сейчас', exact: true })).toHaveCount(0);
  expect(writes).toEqual([]);
});

test('device card renames one IPv4/IPv6 device and saves Internet and SSID restrictions', async ({ page }) => {
  const state = fixture();
  state.status.devices[0].ips = ['192.168.1.10', 'fe80::1234:5678'];
  const writes = await mock(page, state);
  await openDevices(page);
  await expect(page.locator('tbody tr')).toHaveCount(1);
  await expect(page.locator('tbody tr')).toContainText('fe80::1234:5678');
  await page.getByRole('button', { name: 'Управлять устройством Телефон', exact: true }).click();
  const card = page.getByRole('dialog', { name: 'Управление устройством' });
  await expect(card).toBeVisible();
  await expect(card.getByRole('checkbox')).toHaveCount(3);
  await expect(card.getByRole('switch', { name: 'Доступ в интернет' })).toBeChecked();
  await card.getByLabel('Имя устройства', { exact: true }).fill('  Телефон ребёнка  ');
  await card.getByRole('switch', { name: 'Доступ в интернет' }).click();
  await card.getByRole('checkbox', { name: 'TeaHome 2,4 ГГц без VPN', exact: true }).uncheck();
  await card.getByRole('button', { name: 'Сохранить устройство' }).click();
  await expect(card).toHaveCount(0);
  await expect(page.getByRole('status')).toContainText('Настройки устройства сохранены');
  await expect(page.locator('tbody tr')).toContainText('Телефон ребёнка');
  await expect(page.locator('tbody tr')).toContainText('Интернет запрещён');
  await expect(page.locator('tbody tr')).toContainText('Wi-Fi: 2 из 3 сетей');
  expect(writes).toEqual([{ endpoint: 'devices', method: 'POST', body: { mac: '02:00:00:00:00:01', name: 'Телефон ребёнка', internetBlocked: true, allowedWifi: ['5g', 'Vpn5g'] } }]);
});

test('failed device save retains the draft, shows the server error inside the card and never announces success', async ({ page }) => {
  const state = fixture();
  await mock(page, state, async (route, endpoint) => {
    if (endpoint === 'devices') { await route.fulfill({ status: 409, json: { error: 'Нельзя запретить текущее подключение' } }); return true; }
    return false;
  });
  await openDevices(page);
  await page.getByRole('button', { name: 'Управлять устройством Телефон' }).click();
  const card = page.getByRole('dialog');
  await card.getByLabel('Имя устройства', { exact: true }).fill('Новое имя');
  await card.getByRole('switch').click();
  await card.getByRole('checkbox', { name: 'TeaVPN_5 5 ГГц с VPN', exact: true }).uncheck();
  await card.getByRole('button', { name: 'Сохранить устройство' }).click();
  await expect(card.getByRole('alert')).toHaveText('Нельзя запретить текущее подключение');
  await expect(card.getByLabel('Имя устройства', { exact: true })).toHaveValue('Новое имя');
  await expect(card.getByRole('switch')).not.toBeChecked();
  await expect(card.getByRole('checkbox', { name: 'TeaVPN_5 5 ГГц с VPN', exact: true })).not.toBeChecked();
  await expect(page.getByText('Настройки устройства сохранены.')).toHaveCount(0);
  await card.getByRole('button', { name: 'Отмена', exact: true }).click();
  await expect(page.locator('tbody tr')).toContainText('Телефон');
  await expect(page.locator('tbody tr')).not.toContainText('Новое имя');
  expect(await page.evaluate(() => ({ local: { ...localStorage }, session: { ...sessionStorage } }))).toEqual({ local: {}, session: {} });
});

test('current device can block Internet while its current Wi-Fi stays protected', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.devices[0], { isCurrent: true, currentWifi: 'Vpn5g', allowedWifi: ['2g', '5g', 'Vpn5g'] });
  const writes = await mock(page, state);
  await openDevices(page);
  await expect(page.getByText('Это устройство', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Управлять устройством Телефон' }).click();
  const card = page.getByRole('dialog');
  await expect(card.getByRole('checkbox', { name: /TeaVPN_5/ })).toBeDisabled();
  await expect(card.getByRole('checkbox', { name: /TeaVPN_5/ })).toBeChecked();
  await expect(card.getByRole('switch')).toBeEnabled();
  await card.getByRole('switch').click();
  await card.getByRole('button', { name: 'Сохранить устройство' }).click();
  await expect(page.getByRole('status')).toContainText('Настройки устройства сохранены');
  expect(writes[0].body.internetBlocked).toBe(true);
  expect(writes[0].body.allowedWifi).toContain('Vpn5g');
});

test('offline saved devices can be administered and all their Wi-Fi access can be denied', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.devices[0], { online: false, ip: '', ips: [], allowedWifi: [] });
  const writes = await mock(page, state);
  await openDevices(page);
  await expect(page.locator('tbody tr')).toContainText('Не в сети');
  await expect(page.locator('tbody tr')).toContainText('Wi-Fi запрещён');
  await page.getByRole('button', { name: 'Управлять устройством Телефон' }).click();
  const card = page.getByRole('dialog');
  for (const checkbox of await card.getByRole('checkbox').all()) await expect(checkbox).not.toBeChecked();
  await card.getByLabel('Имя устройства', { exact: true }).fill('');
  await card.getByRole('button', { name: 'Сохранить устройство' }).click();
  await expect(page.getByRole('status')).toContainText('Настройки устройства сохранены');
  expect(writes[0].body).toEqual({ mac: '02:00:00:00:00:01', name: '', internetBlocked: false, allowedWifi: [] });
});

test('device editing stops on stale status and retains the draft through recovery', async ({ page }) => {
  await page.clock.install();
  const state = fixture(); let failing = false;
  const writes = await mock(page, state, async (route, endpoint) => {
    if (failing && endpoint === 'status') { await route.fulfill({ status: 503, json: { error: 'Состояние временно недоступно' } }); return true; }
    return false;
  });
  await openDevices(page);
  await page.getByRole('button', { name: 'Управлять устройством Телефон' }).click();
  const card = page.getByRole('dialog');
  await card.getByLabel('Имя устройства', { exact: true }).fill('Несохранённое имя');
  failing = true;
  await page.clock.runFor(10_100);
  await expect(card.getByRole('button', { name: 'Сохранить устройство' })).toBeDisabled();
  await expect(card.getByRole('alert')).toContainText('Состояние временно недоступно');
  await expect(card.getByRole('switch')).toBeDisabled();
  failing = false;
  await page.clock.runFor(10_100);
  await expect(card.getByRole('button', { name: 'Сохранить устройство' })).toBeEnabled();
  await expect(card.getByLabel('Имя устройства', { exact: true })).toHaveValue('Несохранённое имя');
  expect(writes).toHaveLength(0);
});

test('an old status poll cannot overwrite a completed device rename', async ({ page }) => {
  await page.clock.install();
  const state = fixture(); const oldStatus = structuredClone(state.status);
  let held: Route | undefined, hold = false;
  await mock(page, state, async (route, endpoint) => {
    if (hold && endpoint === 'status') { held = route; return true; }
    return false;
  });
  await openDevices(page);
  await page.getByRole('button', { name: 'Управлять устройством Телефон' }).click();
  hold = true;
  await page.clock.runFor(10_100);
  await expect.poll(() => Boolean(held)).toBe(true);
  await page.getByRole('dialog').getByLabel('Имя устройства', { exact: true }).fill('Сохранённое имя');
  await page.getByRole('button', { name: 'Сохранить устройство' }).click();
  await expect(page.getByRole('status')).toContainText('Настройки устройства сохранены');
  await held!.fulfill({ json: oldStatus });
  await expect(page.locator('tbody tr')).toContainText('Сохранённое имя');
});

test('device controls fit narrow screens and the dialog supports keyboard cancellation', async ({ page }) => {
  const state = fixture(); const writes = await mock(page, state);
  await openDevices(page);
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 844 });
    await page.getByRole('button', { name: 'Управлять устройством Телефон' }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `device card overflows at ${width}px`).toBe(true);
    const card = await page.getByRole('dialog').boundingBox();
    expect(card?.width).toBeLessThanOrEqual(width);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
  }
  await page.getByRole('button', { name: 'Включить светлую тему' }).click();
  await page.getByRole('button', { name: 'Управлять устройством Телефон' }).click();
  await expect(page.getByRole('dialog')).toHaveCSS('background-color', 'rgb(250, 252, 246)');
  expect(writes).toHaveLength(0);
});

test('three SSIDs can be renamed without sending unchanged passwords or security', async ({ page }) => {
  const state = fixture(), writes = await mock(page, state);
  await openSettings(page);
  await expect(page.getByLabel('Имя сети 5 ГГц с VPN', { exact: true })).toHaveValue('TeaVPN_5');
  await page.getByLabel('Имя сети 2,4 ГГц без VPN', { exact: true }).fill('tea_2.4');
  await page.getByLabel('Имя сети 5 ГГц без VPN', { exact: true }).fill('tea_5');
  await page.getByLabel('Имя сети 5 ГГц с VPN', { exact: true }).fill('teavpn_5');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Настройки Wi-Fi применены');
  expect(writes).toEqual([{ endpoint: 'wifi', method: 'POST', body: { ssid2g: 'tea_2.4', ssid5g: 'tea_5', ssidVpn5g: 'teavpn_5' } }]);
});

test('each network has independent protection and switching to open clears only its draft', async ({ page }) => {
  const state = fixture(), writes = await mock(page, state);
  await openSettings(page);
  await page.getByLabel('Новый пароль сети 5 ГГц с VPN', { exact: true }).fill('VPN-only-password');
  await page.getByLabel('Новый пароль сети 5 ГГц без VPN', { exact: true }).fill('Draft-to-discard');
  await page.getByRole('combobox', { name: 'Защита сети 5 ГГц без VPN', exact: true }).selectOption('open');
  await expect(page.getByLabel('Новый пароль сети 5 ГГц без VPN', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('combobox', { name: 'Защита сети 2,4 ГГц без VPN', exact: true })).toHaveValue('protected');
  await page.getByLabel('Новый пароль сети 2,4 ГГц без VPN', { exact: true }).fill('Direct-2g-password');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Настройки Wi-Fi применены');
  expect(writes[0].body).toEqual({ ssid2g: 'TeaHome', ssid5g: 'TeaHome_5G', ssidVpn5g: 'TeaVPN_5', security5g: 'open', passwordVpn5g: 'VPN-only-password', password2g: 'Direct-2g-password' });
  await expect(page.getByLabel('Новый пароль сети 5 ГГц с VPN', { exact: true })).toHaveValue('');
  await expect(page.getByLabel('Новый пароль сети 2,4 ГГц без VPN', { exact: true })).toHaveValue('');
  await page.getByRole('combobox', { name: 'Защита сети 5 ГГц без VPN', exact: true }).selectOption('protected');
  await expect(page.getByLabel('Новый пароль сети 5 ГГц без VPN', { exact: true })).toHaveValue('');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('8–63');
  expect(writes).toHaveLength(1);
});

test('Wi-Fi passwords accept eight characters and reject short or edge-spaced values', async ({ page }) => {
  const state = fixture(), writes = await mock(page, state);
  await openSettings(page);
  const password = page.getByLabel('Новый пароль сети 5 ГГц с VPN', { exact: true });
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
  expect(writes[0].body.passwordVpn5g).toBe('abc defg');
  await expect(password).toHaveValue('');
});

test('an open network needs a new password to become protected', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.wifi, { security2g: 'open', hasPassword2g: false });
  const writes = await mock(page, state);
  await openSettings(page);
  await expect(page.getByRole('combobox', { name: 'Защита сети 2,4 ГГц без VPN', exact: true })).toHaveValue('open');
  await page.getByRole('combobox', { name: 'Защита сети 2,4 ГГц без VPN', exact: true }).selectOption('protected');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('8–63');
  expect(writes).toHaveLength(0);
  await page.getByLabel('Новый пароль сети 2,4 ГГц без VPN', { exact: true }).fill('12345678');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect.poll(() => writes.length).toBe(1);
  expect(writes[0].body).toEqual({ ssid2g: 'TeaHome', ssid5g: 'TeaHome_5G', ssidVpn5g: 'TeaVPN_5', security2g: 'protected', password2g: '12345678' });
});

test('VPN and direct network names must be distinguishable', async ({ page }) => {
  const state = fixture(), writes = await mock(page, state);
  await openSettings(page);
  await page.getByLabel('Имя сети 5 ГГц с VPN', { exact: true }).fill('TeaHome_5G');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('отдельное имя для сети с VPN');
  expect(writes).toHaveLength(0);
});

test('stored keys never populate the editor and failed saves keep only local drafts', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.wifi, { passwordVpn5g: 'Server-Key-Must-Not-Be-Shown' });
  const writes = await mock(page, state, async (route, endpoint) => {
    if (endpoint === 'wifi') { await route.fulfill({ status: 503, json: { error: 'Wi-Fi не сохранён' } }); return true; }
    return false;
  });
  await openSettings(page);
  const password = page.getByLabel('Новый пароль сети 5 ГГц с VPN', { exact: true });
  await expect(password).toHaveValue('');
  await expect(page.getByText('Server-Key-Must-Not-Be-Shown')).toHaveCount(0);
  await password.fill('Local-New-Draft-Password');
  await page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Wi-Fi не сохранён');
  await expect(password).toHaveValue('Local-New-Draft-Password');
  expect(writes).toHaveLength(0);
  expect(await page.evaluate(() => ({ local: { ...localStorage }, session: { ...sessionStorage } }))).toEqual({ local: {}, session: {} });
});

test('migration into three networks is explicit and refreshes returned names', async ({ page }) => {
  const state = fixture(); state.status.wifi.splitConfigured = false; delete state.status.wifi.ssidVpn5g;
  const writes = await mock(page, state);
  await openSettings(page);
  await expect(page.getByLabel('Имя сети 5 ГГц с VPN', { exact: true })).toHaveCount(0);
  expect(writes).toHaveLength(0);
  await page.getByRole('button', { name: 'Настроить три сети', exact: true }).click();
  await expect(page.getByLabel('Имя сети 5 ГГц с VPN', { exact: true })).toHaveValue('teavpn_5');
  await expect(page.getByLabel('Имя сети 5 ГГц без VPN', { exact: true })).toHaveValue('tea_5');
  await expect(page.getByLabel('Имя сети 2,4 ГГц без VPN', { exact: true })).toHaveValue('tea_2.4');
  expect(writes).toEqual([{ endpoint: 'wifi/ensure', method: 'POST', body: {} }]);
});

test('settings opened during loading adopt reported network security', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.wifi, { securityVpn5g: 'open', hasPasswordVpn5g: false });
  let held: Route | undefined;
  const writes = await mock(page, state, async (route, endpoint) => {
    if (endpoint === 'status') { held = route; return true; }
    return false;
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Настройки', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true })).toBeDisabled();
  await expect.poll(() => Boolean(held)).toBe(true);
  await held!.fulfill({ json: state.status });
  await expect(page.getByRole('combobox', { name: 'Защита сети 5 ГГц с VPN', exact: true })).toHaveValue('open');
  await expect(page.getByLabel('Имя сети 2,4 ГГц без VPN', { exact: true })).toHaveValue('TeaHome');
  await expect(page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true })).toBeEnabled();
  expect(writes).toHaveLength(0);
});

for (const invalid of [{ securityVpn5g: 'unexpected-encryption' }, { hasPasswordVpn5g: 'yes' }, { splitConfigured: 'yes' }]) {
  test(`invalid Wi-Fi metadata disables changes: ${Object.keys(invalid)[0]}`, async ({ page }) => {
    const state = fixture(); Object.assign(state.status.wifi, invalid);
    const writes = await mock(page, state);
    await page.goto('/');
    await expect(page.getByRole('alert')).toContainText('некорректный ответ');
    await page.getByRole('button', { name: 'Настройки', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Сохранить Wi-Fi', exact: true })).toBeDisabled();
    expect(writes).toHaveLength(0);
  });
}

test('direct network settings stay available when the subscription is unpaid', async ({ page }) => {
  const state = fixture(); state.vpn.subscription.status = 'unpaid';
  const writes = await mock(page, state);
  await page.goto('/');
  await expect(page.getByLabel('Сети Wi-Fi')).toContainText('TeaVPN_5');
  await expect(page.getByLabel('Сети Wi-Fi')).toContainText('2,4 ГГц · без VPN');
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByRole('switch')).toBeDisabled();
  await expect(page.getByText(/Их работа не зависит от VPN и подписки/)).toBeVisible();
  await page.getByRole('button', { name: 'Настройки', exact: true }).click();
  await expect(page.getByLabel('Имя сети 2,4 ГГц без VPN', { exact: true })).toBeEnabled();
  expect(writes).toHaveLength(0);
});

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

test('expired access is distinct from unpaid access and retains the paired account', async ({ page }) => {
  const state = fixture(); Object.assign(state.vpn.subscription, { status: 'unpaid', expired: true, expiresAt: '2026-11-07T00:00:00Z', label: 'Тестовый доступ' });
  await mock(page, state);
  await openVpn(page);
  await expect(page.getByText('Срок доступа истёк', { exact: true })).toBeVisible();
  await expect(page.getByText(/Срок доступа завершился 7 ноября 2026/)).toBeVisible();
  await expect(page.getByText('Роутер привязан к вашему аккаунту.', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Продлить подписку TeaVPN' })).toHaveAttribute('href', 'https://vpntea.store/account');
  await expect(page.getByRole('switch')).toBeDisabled();
  await expect(page.getByText('MAX не оплачен', { exact: true })).toHaveCount(0);
});

test('WAN address is not presented as a verified internet connection', async ({ page }) => {
  const state = fixture(); Object.assign(state.status.router, { wanProtocol: 'dhcp', wanGateway: '192.0.2.254', wanDns: ['192.0.2.254'], internetVerified: false });
  await mock(page, state);
  await page.goto('/');
  await expect(page.getByText('WAN подключён', { exact: true })).toBeVisible();
  await expect(page.getByText('Интернет подключён', { exact: true })).toHaveCount(0);
  await expect(page.getByText('192.0.2.254', { exact: true })).toBeVisible();
});

test('unreadable WAN state is distinct from a confirmed disconnected WAN', async ({ page }) => {
  const state = fixture();
  Object.assign(state.status.router, { online: false, wanKnown: false, wanIp: null, wanError: 'Не удалось получить состояние WAN. Повторяем проверку.' });
  state.status.router.traffic = { downloadMbps: 18, uploadMbps: 2, sampleSeconds: 60, windowSeconds: 60, available: true };
  await mock(page, state);
  await page.goto('/');
  await expect(page.getByText('Статус WAN недоступен', { exact: true })).toBeVisible();
  await expect(page.getByText('Нет данных об адресе', { exact: true })).toBeVisible();
  await expect(page.getByText('Нет подключения WAN', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('alert')).toHaveText('Не удалось получить состояние WAN. Повторяем проверку.');
  await expect(page.getByTestId('traffic-download')).toHaveText('— Мбит/с');

  Object.assign(state.status.router, { wanKnown: true, wanError: null, traffic: undefined });
  await page.reload();
  await expect(page.getByText('Нет подключения WAN', { exact: true })).toBeVisible();
  await expect(page.getByText('Нет IP-адреса', { exact: true })).toBeVisible();
  await expect(page.getByText('Статус WAN недоступен', { exact: true })).toHaveCount(0);
});

test('dashboard shows measured WAN traffic in Mbps with its averaging interval', async ({ page }) => {
  const state = fixture();
  state.status.router.traffic = { downloadMbps: 42.75, uploadMbps: 3.2, sampleSeconds: 60, windowSeconds: 60, available: true };
  const writes = await mock(page, state);
  await page.goto('/');
  const traffic = page.getByRole('region', { name: 'Средняя скорость соединения' });
  await expect(traffic).toContainText('Средняя за 60 с · весь трафик роутера');
  await expect(traffic.getByText('↓ Загрузка', { exact: true })).toBeVisible();
  await expect(traffic.getByText('↑ Отдача', { exact: true })).toBeVisible();
  await expect(page.getByTestId('traffic-download')).toHaveText('42,75 Мбит/с');
  await expect(page.getByTestId('traffic-upload')).toHaveText('3,2 Мбит/с');
  expect(writes).toHaveLength(0);
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `traffic overflows at ${width}px`).toBe(true);
  }
});

test('traffic warmup is unknown while a measured idle connection is zero', async ({ page }) => {
  const state = fixture();
  state.status.router.traffic = { downloadMbps: null, uploadMbps: null, sampleSeconds: 0, windowSeconds: 60, available: false };
  await mock(page, state);
  await page.goto('/');
  await expect(page.getByText('Собираем данные · средняя за 60 с', { exact: true })).toBeVisible();
  await expect(page.getByTestId('traffic-download')).toHaveText('— Мбит/с');
  state.status.router.traffic = { downloadMbps: 0, uploadMbps: 0, sampleSeconds: 10.2, windowSeconds: 60, available: true };
  await page.reload();
  await expect(page.getByText('Средняя за 10 с · весь трафик роутера', { exact: true })).toBeVisible();
  await expect(page.getByTestId('traffic-download')).toHaveText('0,0 Мбит/с');
  await expect(page.getByTestId('traffic-upload')).toHaveText('0,0 Мбит/с');
});

test('a lost router connection hides previous traffic measurements', async ({ page }) => {
  await page.clock.install();
  const state = fixture();
  state.status.router.traffic = { downloadMbps: 18, uploadMbps: 2, sampleSeconds: 60, windowSeconds: 60, available: true };
  let failed = false;
  await mock(page, state, async (route, endpoint) => {
    if (failed && endpoint === 'status') { await route.fulfill({ status: 503, json: { error: 'Состояние временно недоступно' } }); return true; }
    return false;
  });
  await page.goto('/');
  await expect(page.getByTestId('traffic-download')).toHaveText('18,0 Мбит/с');
  failed = true;
  await page.clock.runFor(10_100);
  await expect(page.getByRole('alert')).toContainText('Состояние временно недоступно');
  await expect(page.getByTestId('traffic-download')).toHaveText('— Мбит/с');
  await expect(page.getByText('Данные скорости недоступны', { exact: true })).toBeVisible();
});

test('missing traffic metadata keeps legacy WAN status usable without a fabricated speed', async ({ page }) => {
  const state = fixture();
  await mock(page, state);
  await page.goto('/');
  await expect(page.getByText('WAN подключён', { exact: true })).toBeVisible();
  await expect(page.getByText('Данные скорости недоступны', { exact: true })).toBeVisible();
  await expect(page.getByTestId('traffic-download')).toHaveText('— Мбит/с');
});

test('invalid traffic measurements cannot be shown as live router data', async ({ page }) => {
  const state = fixture();
  state.status.router.traffic = { downloadMbps: -1, uploadMbps: 0, sampleSeconds: 60, windowSeconds: 60, available: true };
  await mock(page, state);
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('некорректный ответ');
  await expect(page.getByTestId('traffic-download')).toHaveText('— Мбит/с');
});

test('VPN network reports direct access only after the backend permits it', async ({ page }) => {
  const state = fixture();
  await mock(page, state);
  await openVpn(page);
  await expect(page.getByText(/Для доступа в интернет через сеть TeaVPN_5/)).toBeVisible();
  state.vpn.directAllowed = true;
  await page.reload();
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByText('VPN выключен вручную: сеть TeaVPN_5 использует обычный интернет.')).toBeVisible();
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

for (const pairing of [false, true]) {
  test(`slow ${pairing ? 'pairing' : 'status'} polls finish before another read group starts`, async ({ page }) => {
    await page.clock.install();
    const state = fixture();
    if (pairing) state.vpn.pairing = { paired: false, userCode: 'TEA-1234' };
    const reads = { status: 0, vpn: 0 }, held: { route: Route; endpoint: 'status' | 'vpn' }[] = [];
    let hold = false;
    await mock(page, state, async (route, endpoint) => {
      if ((endpoint === 'status' || endpoint === 'vpn') && route.request().method() === 'GET') {
        reads[endpoint]++;
        if (hold) { held.push({ route, endpoint }); return true; }
      }
      return false;
    });
    await openVpn(page);
    await expect(page.getByTestId('vpn-connection')).toHaveText('VPN выключен');
    const before = { ...reads }, interval = pairing ? 5000 : 10_000;
    hold = true;
    await page.clock.runFor(interval + 100);
    await expect.poll(() => held.length).toBe(2);
    await page.clock.runFor(interval + 100);
    expect(reads).toEqual({ status: before.status + 1, vpn: before.vpn + 1 });

    state.status.wifi.ssid5g = 'FreshDirect_5';
    state.vpn.selectedCountry = 'DE';
    hold = false;
    for (const { route, endpoint } of held) await route.fulfill({ json: state[endpoint] });
    await expect(page.getByText(/Сети FreshDirect_5/)).toBeVisible();
    await expect(page.getByLabel('Страна VPN')).toHaveValue('DE');
    await page.clock.runFor(interval + 100);
    await expect.poll(() => reads).toEqual({ status: before.status + 2, vpn: before.vpn + 2 });
  });
}

test('a failed read waits for its sibling before another poll and recovers afterwards', async ({ page }) => {
  await page.clock.install();
  const state = fixture(), reads = { status: 0, vpn: 0 };
  let failing = false, held: Route | undefined;
  await mock(page, state, async (route, endpoint) => {
    if ((endpoint === 'status' || endpoint === 'vpn') && route.request().method() === 'GET') {
      reads[endpoint]++;
      if (failing && endpoint === 'status') { await route.fulfill({ status: 503, json: { error: 'Состояние временно недоступно' } }); return true; }
      if (failing && endpoint === 'vpn') { held = route; return true; }
    }
    return false;
  });
  await openVpn(page);
  await expect(page.getByTestId('vpn-connection')).toHaveText('VPN выключен');
  const before = { ...reads };
  failing = true;
  await page.clock.runFor(10_100);
  await expect.poll(() => Boolean(held)).toBe(true);
  await page.clock.runFor(10_100);
  expect(reads).toEqual({ status: before.status + 1, vpn: before.vpn + 1 });
  failing = false;
  await held!.fulfill({ json: state.vpn });
  await expect(page.getByRole('alert')).toContainText('Состояние временно недоступно');
  await expect(page.getByRole('switch')).toBeDisabled();
  await page.clock.runFor(10_100);
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(page.getByRole('switch')).toBeEnabled();
  expect(reads).toEqual({ status: before.status + 2, vpn: before.vpn + 2 });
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
  await expect(page.getByRole('heading', { name: 'VPN для сети 5 ГГц' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('mobile uses the TeaVPN terminal palette and offers a light theme', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto('/?demo=1');
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'VPN для сети 5 ГГц' })).toBeVisible();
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

test('LAN mode waits for the authenticated router reply and keeps direct SSIDs', async ({ page }) => {
  const state = fixture();
  let lanVpn = false;
  const writes: unknown[] = [];
  await mock(page, state, async (route, endpoint) => {
    if (endpoint !== 'lan') return false;
    if (route.request().method() === 'POST') {
      const body = route.request().postDataJSON();
      expect(body._csrf).toBe('test-csrf');
      expect(route.request().headers()['x-csrf-token']).toBe('test-csrf');
      writes.push(body); lanVpn = body.vpn;
    }
    await route.fulfill({ json: { networks: { split_configured: true, ssid_2g: 'TeaHome', ssid_5g: 'TeaHome_5G', ssid_vpn: 'TeaVPN_5', lan_vpn: lanVpn } } });
    return true;
  });
  await openSettings(page);
  await expect(page.getByLabel('Маршрут LAN', { exact: true })).toHaveValue('direct');
  await page.getByLabel('Маршрут LAN', { exact: true }).selectOption('vpn');
  await expect(page.getByRole('status').filter({ hasText: 'Режим LAN сохранён' })).toBeVisible();
  expect(writes).toEqual([{ vpn: true, _csrf: 'test-csrf' }]);
  await expect(page.getByLabel('Имя сети 5 ГГц без VPN', { exact: true })).toHaveValue('TeaHome_5G');
  await expect(page.getByLabel('Имя сети 2,4 ГГц без VPN', { exact: true })).toHaveValue('TeaHome');
});
