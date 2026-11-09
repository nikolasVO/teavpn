import { test, expect, type Page, type Route } from '@playwright/test';

const overview = '/cgi-bin/luci/admin/status/overview';
const frame = (page: Page) => page.frameLocator('[data-testid="luci-frame"]');

// These HTML fixtures exercise the real browser boundary (cookies, navigation,
// forms and overlays). Native LuCI itself is verified separately on OpenWrt.
function nativePage(path: string) {
  const title = path.includes('/network/') ? 'Сеть и VLAN / IPv6'
    : path.includes('/system/package-manager') ? 'Установка пакетов'
    : path.includes('/system/') ? 'Система и резервная копия' : 'Обзор состояния';
  return `<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>${title}</title>
    <style>body{margin:0;font:16px sans-serif}header{display:flex;gap:24px;padding:16px}#topmenu{display:flex;gap:16px;list-style:none}
    #maincontent{padding:20px}label{display:block;margin:12px 0}input,button{font:inherit;padding:8px}#modal_overlay{display:none;position:fixed;inset:0;background:#0008;z-index:1000;align-items:center;justify-content:center}
    #modal_overlay.show{display:flex}#modal_overlay .modal{background:white;color:black;padding:24px;min-width:200px}</style>
    <script>window.L={env:{sessionid:'test-native-session',token:'test-native-csrf'}};</script></head><body>
    <header><a class="brand" href="/">OpenWrt</a><ul class="nav" id="topmenu">
      <li><a href="${overview}">Статус</a></li><li><a href="/cgi-bin/luci/admin/network/network">Сеть / VLAN / IPv6</a></li>
      <li><a href="/cgi-bin/luci/admin/system/system">Система</a></li><li><a href="/cgi-bin/luci/admin/system/package-manager">Пакеты</a></li>
    </ul><div id="indicators">Все изменения сохранены</div></header>
    <main id="maincontent" class="container"><div id="tabmenu"></div><h2>${title}</h2>
    <form id="fixture-settings"><input type="hidden" name="token" value="test-native-csrf">
      <label for="fixture-name">Имя интерфейса<input id="fixture-name" name="interface" value="lan" required></label>
      <button type="submit">Сохранить настройки</button><output id="saved" role="status"></output>
    </form><button id="show-modal" type="button">Открыть подтверждение</button>
    <div id="modal_overlay"><div class="modal" role="dialog" aria-label="Подтверждение изменений"><p>Изменения готовы к применению.</p><button id="close-modal" type="button">Вернуться к настройкам</button></div></div>
    <a href="https://openwrt.org/docs/" target="_blank" rel="noopener">Документация OpenWrt</a></main>
    <script>document.getElementById('fixture-settings').addEventListener('submit',function(event){event.preventDefault();document.getElementById('saved').textContent='Сохранено: '+new FormData(this).get('interface');});
      document.getElementById('show-modal').onclick=()=>document.getElementById('modal_overlay').classList.add('show');
      document.getElementById('close-modal').onclick=()=>document.getElementById('modal_overlay').classList.remove('show');</script></body></html>`;
}

type Options = {
  session?: (route: Route, attempt: number) => Promise<void>;
  document?: (path: string) => string;
};
async function mockRouter(page: Page, options: Options = {}) {
  let authenticated = true;
  const sessions: { method: string; body: Record<string, unknown>; csrf?: string; url: string }[] = [];
  const nativeRequests: { path: string; cookie: string }[] = [];
  await page.route('**/cgi-bin/teavpn/**', async route => {
    const request = route.request(), endpoint = new URL(request.url()).pathname.split('/').at(-1)!;
    if (endpoint === 'luci-session') {
      sessions.push({ method: request.method(), body: request.postDataJSON(), csrf: request.headers()['x-csrf-token'], url: request.url() });
      if (options.session) return options.session(route, sessions.length);
      return route.fulfill({ json: { authenticated: true, url: overview }, headers: { 'Set-Cookie': 'sysauth_http=test-native-session; Path=/cgi-bin/luci; HttpOnly; SameSite=Strict' } });
    }
    if (endpoint === 'logout') authenticated = false;
    const json = ['bootstrap', 'login', 'logout'].includes(endpoint)
      ? { authenticated, setupRequired: false, csrfToken: 'test-csrf' }
      : endpoint === 'status' ? {
        router: { model: 'Xiaomi AX3000T RD23', firmware: 'TeaVPN test', uptime: 30, wanIp: '192.0.2.2', online: true },
        wifi: { ssid2g: 'Test AP', ssid5g: 'Test AP 5GHz' }, devices: [],
      } : {
        enabled: false, connected: false, selectedCountry: 'NL', countries: [{ id: 'NL', name: 'Нидерланды' }],
        subscription: { status: 'annual', expiresAt: '2027-11-06T00:00:00Z' }, pairing: { paired: true }, bypassDomains: [],
      };
    return route.fulfill({ json });
  });
  await page.route('**/cgi-bin/luci/**', async route => {
    const path = new URL(route.request().url()).pathname;
    nativeRequests.push({ path, cookie: route.request().headers().cookie ?? '' });
    await route.fulfill({ contentType: 'text/html; charset=utf-8', body: options.document?.(path) ?? nativePage(path) });
  });
  return { sessions, nativeRequests };
}

async function openAdvanced(page: Page) {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Состояние сети' })).toBeVisible();
  await page.getByRole('button', { name: 'Дополнительно', exact: true }).click();
}

test('native LuCI is entered through CSRF protected SSO and remains inside TeaVPN', async ({ page }) => {
  const { sessions, nativeRequests } = await mockRouter(page);
  await openAdvanced(page);
  await expect(page.getByRole('heading', { name: 'Все настройки роутера' })).toBeVisible();
  await expect(frame(page).getByRole('heading', { name: 'Обзор состояния' })).toBeVisible();
  expect(sessions).toHaveLength(1);
  expect(sessions[0]).toMatchObject({ method: 'POST', body: { _csrf: 'test-csrf' }, csrf: 'test-csrf' });
  expect(new URL(sessions[0].url).search).toBe('');
  expect(sessions[0].body).not.toHaveProperty('password');
  expect(nativeRequests[0]).toEqual({ path: overview, cookie: 'sysauth_http=test-native-session' });
  expect(await page.evaluate(() => ({ local: { ...localStorage }, session: { ...sessionStorage } }))).toEqual({ local: {}, session: {} });

  for (const [link, heading, path] of [
    ['Сеть / VLAN / IPv6', 'Сеть и VLAN / IPv6', '/cgi-bin/luci/admin/network/network'],
    ['Система', 'Система и резервная копия', '/cgi-bin/luci/admin/system/system'],
    ['Пакеты', 'Установка пакетов', '/cgi-bin/luci/admin/system/package-manager'],
    ['Статус', 'Обзор состояния', overview],
  ]) {
    await frame(page).getByRole('link', { name: link, exact: true }).click();
    await expect(frame(page).getByRole('heading', { name: heading, exact: true })).toBeVisible();
    expect(nativeRequests.at(-1)?.path).toBe(path);
    expect(new URL(page.url()).pathname).toBe('/');
    await expect(page.getByRole('button', { name: 'TeaVPN', exact: true })).toBeVisible();
  }
});

test('embedded styling preserves native forms, CSRF inputs, menu and modal interaction', async ({ page }) => {
  const { sessions } = await mockRouter(page);
  await openAdvanced(page);
  const embedded = frame(page);
  await expect(embedded.getByRole('heading', { name: 'Обзор состояния' })).toBeVisible();
  await expect(embedded.locator('input[name="token"]')).toHaveValue('test-native-csrf');
  await embedded.getByLabel('Имя интерфейса').fill('guest_vlan');
  await expect(embedded.locator('body')).toHaveCSS('background-color', 'rgb(11, 16, 13)');
  await page.getByRole('button', { name: 'Включить светлую тему' }).click();
  await expect(embedded.locator('body')).toHaveCSS('background-color', 'rgb(250, 252, 246)');
  await expect(embedded.getByLabel('Имя интерфейса')).toHaveValue('guest_vlan');
  expect(sessions).toHaveLength(1);
  await embedded.getByRole('button', { name: 'Сохранить настройки' }).click();
  await expect(embedded.getByRole('status')).toHaveText('Сохранено: guest_vlan');
  await embedded.getByRole('button', { name: 'Открыть подтверждение' }).click();
  await expect(embedded.getByRole('dialog', { name: 'Подтверждение изменений' })).toBeVisible();
  await embedded.getByRole('button', { name: 'Вернуться к настройкам' }).click();
  await expect(embedded.getByRole('dialog')).not.toBeVisible();
  await expect(embedded.getByRole('link', { name: 'Сеть / VLAN / IPv6' })).toBeVisible();
  await expect(embedded.getByRole('link', { name: 'Документация OpenWrt' })).toHaveAttribute('target', '_blank');
  await expect(page.getByTestId('luci-frame')).toHaveAttribute('title', 'Расширенные настройки роутера');
  await page.screenshot({ path: 'screenshots/luci-terminal-light.png', fullPage: true });
});

test('unavailable session is shown honestly and can be retried without leaving TeaVPN', async ({ page }) => {
  const { sessions } = await mockRouter(page, { session: async (route, attempt) => {
    if (attempt === 1) return route.fulfill({ status: 503, json: { error: 'Расширенная панель временно недоступна' } });
    await route.fulfill({ json: { authenticated: true, url: overview } });
  } });
  await openAdvanced(page);
  await expect(page.getByRole('alert').filter({ hasText: 'Расширенная панель временно недоступна' })).toBeVisible();
  await expect(page.getByTestId('luci-frame')).toHaveCount(0);
  await page.getByRole('button', { name: 'Подключить панель заново' }).click();
  await expect(frame(page).getByRole('heading', { name: 'Обзор состояния' })).toBeVisible();
  expect(sessions).toHaveLength(2);
});

test('expired TeaVPN authentication removes advanced access and asks for login', async ({ page }) => {
  await mockRouter(page, { session: async route => { await route.fulfill({ status: 401, json: { error: 'Войдите в панель снова' } }); } });
  await openAdvanced(page);
  await expect(page.getByRole('heading', { name: 'Добро пожаловать' })).toBeVisible();
  await expect(page.getByTestId('luci-frame')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Дополнительно', exact: true })).toHaveCount(0);
});

test('a native LuCI login response offers renewed SSO instead of a second password form', async ({ page }) => {
  let expired = true;
  const { sessions } = await mockRouter(page, { document: path => expired
    ? '<!doctype html><html><body><form><label>Password<input name="luci_password" type="password"></label></form></body></html>'
    : nativePage(path),
  });
  await openAdvanced(page);
  await expect(page.getByRole('button', { name: 'Подключить панель заново' })).toBeVisible();
  expired = false;
  await page.getByRole('button', { name: 'Подключить панель заново' }).click();
  await expect(frame(page).getByRole('heading', { name: 'Обзор состояния' })).toBeVisible();
  expect(sessions).toHaveLength(2);
});

test('a session endpoint cannot navigate the admin frame to an external URL', async ({ page }) => {
  let externalRequests = 0;
  await page.route('https://outside.invalid/**', async route => { externalRequests++; await route.abort(); });
  await mockRouter(page, { session: async route => { await route.fulfill({ json: { authenticated: true, url: 'https://outside.invalid/cgi-bin/luci/admin/status/overview' } }); } });
  await openAdvanced(page);
  await expect(page.getByRole('alert').first()).toBeVisible();
  await expect(page.getByTestId('luci-frame')).toHaveCount(0);
  expect(externalRequests).toBe(0);
});

test('leaving advanced settings and logout remove its live native frame', async ({ page }) => {
  await mockRouter(page);
  await openAdvanced(page);
  await expect(frame(page).getByRole('heading', { name: 'Обзор состояния' })).toBeVisible();
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByTestId('luci-frame')).toHaveCount(0);
  await page.getByRole('button', { name: 'Дополнительно', exact: true }).click();
  await expect(frame(page).getByRole('heading', { name: 'Обзор состояния' })).toBeVisible();
  await page.getByRole('button', { name: 'Выйти', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Добро пожаловать' })).toBeVisible();
  await expect(page.getByTestId('luci-frame')).toHaveCount(0);
});

test('advanced settings show progress until the protected session is ready', async ({ page }) => {
  let held: Route | undefined;
  await mockRouter(page, { session: async route => { held = route; } });
  await openAdvanced(page);
  await expect.poll(() => Boolean(held)).toBe(true);
  await expect(page.getByRole('status')).toContainText('Открываем защищённый сеанс роутера');
  await expect(page.getByTestId('luci-frame')).toHaveCount(0);
  await held!.fulfill({ json: { authenticated: true, url: overview } });
  await expect(frame(page).getByRole('heading', { name: 'Обзор состояния' })).toBeVisible();
  await expect(page.getByText('Открываем защищённый сеанс роутера…', { exact: true })).toHaveCount(0);
});

test('late session responses cannot reopen settings after the user leaves the tab', async ({ page }) => {
  let held: Route | undefined;
  await mockRouter(page, { session: async route => { held = route; } });
  await openAdvanced(page);
  await expect.poll(() => Boolean(held)).toBe(true);
  await page.getByRole('button', { name: 'TeaVPN', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'VPN для всех устройств' })).toBeVisible();
  const response = page.waitForResponse('**/cgi-bin/teavpn/luci-session');
  await held!.fulfill({ json: { authenticated: true, url: overview } });
  await response;
  await expect(page.getByTestId('luci-frame')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'VPN для всех устройств' })).toBeVisible();
});
