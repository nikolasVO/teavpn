// Local UI fixtures only. This script never contacts production or real routers.
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { resolve, dirname, extname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '../../routers/firmware/ui/node_modules/@playwright/test/index.mjs';
import { parseRouterCsv, safeResult, validateStationManifest } from './src/pages/admin/routerFleetApi.js';

const here = dirname(fileURLToPath(import.meta.url));
const web = resolve(here, 'build-router-fleet/payload/web');
const token = 'fleet-ui-test-admin';
const code = 'TEST-ONLY-ENROLLMENT-CODE';
const model = 'xiaomi-rd23';
assert.deepEqual(parseRouterCsv('asset_tag,notes\nTEA-1,"Принтер, офис"'), [{ asset_tag: 'TEA-1', notes: 'Принтер, офис', model }]);
assert.equal(parseRouterCsv('asset_tag,notes\r\nTEA-1,"Две\nстроки и ""кавычки"""')[0].notes, 'Две\nстроки и "кавычки"');
for (const invalid of ['', 'asset_tag\n', 'asset_tag\nA\na', 'asset_tag,mac\nA,invalid', 'asset_tag\n"A"suffix', 'asset_tag\n' + Array.from({ length: 101 }, (_, i) => `TEA-${i}`).join('\n')]) assert.throws(() => parseRouterCsv(invalid));
assert.equal(safeResult({ nested: { access_token: 'hidden' }, ok: true }).nested.access_token, '[скрыто]');
const packageHash = 'a'.repeat(64), packageName = `teavpn-station-${packageHash.slice(0, 16)}.zip`;
const packageManifest = { url: `/router-tools/${packageName}`, filename: packageName, sha256: packageHash, size: 12345, platforms: ['macos', 'windows'] };
assert.equal(validateStationManifest(packageManifest, 'https://teavpn.test').filename, packageName);
assert.throws(() => validateStationManifest({ ...packageManifest, url: `https://outside.test/router-tools/${packageName}` }, 'https://teavpn.test'));
assert.throws(() => validateStationManifest({ ...packageManifest, sha256: 'b'.repeat(64) }, 'https://teavpn.test'));

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://localhost');
    if (!url.pathname.startsWith('/admin/routers')) { res.setHeader('Content-Type', 'text/html'); res.end('<!doctype html><html><body><main>MAIN_SPA</main></body></html>'); return; }
    const path = url.pathname.startsWith('/admin/routers/assets/') ? join(web, url.pathname) : join(web, 'admin/routers/index.html');
    if (!path.startsWith(web)) throw new Error('outside test root');
    res.setHeader('Content-Type', ({ '.js': 'application/javascript', '.css': 'text/css', '.html': 'text/html' })[extname(path)] || 'application/octet-stream');
    res.end(await readFile(path));
  } catch { res.writeHead(404); res.end('Not found'); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ headless: true });
const now = '2026-11-06T09:00:00Z';
const device = (id, asset, online) => ({ id, asset_tag: asset, model, state: online ? 'managed' : 'stock', online, runtime_update_ready: online, client_email: online ? 'client@example.com' : null, mac: `02:00:00:00:00:0${id}`, serial: `SN-${id}`, batch: 'Партия 1', tags: ['тест'], firmware_version: online ? 'TeaVPN 0.2' : null, last_seen_at: online ? now : null, telemetry: online ? { vpn: { enabled: true, connected: true, country: 'NL' } } : null });
const defaultRouters = [device('1', 'TEA-001', true), device('2', 'TEA-002', false)];

async function fixture(viewport = { width: 1440, height: 1100 }, { readonly = false, failList = false, authenticated = true } = {}) {
  const context = await browser.newContext({ viewport, locale: 'ru-RU', timezoneId: 'Europe/Moscow' });
  if (authenticated) await context.addInitScript(value => localStorage.setItem('vpn_admin_token', value), token);
  const page = await context.newPage(); const writes = []; const errors = []; let routers = structuredClone(defaultRouters), jobs = [], releases = [], campaigns = [], supportSession = null, supportCommands = [];
  routers[0].service_console_ready = true;
  page.on('pageerror', error => errors.push(error.message));
  await page.route(`${base}/router-tools/station-package.json`, async route => {
    assert.equal(route.request().headers().authorization, undefined, 'Public download manifest must not receive an administrator bearer token');
    await route.fulfill({ json: packageManifest });
  });
  await page.route(`${base}/api/**`, async route => {
    const request = route.request(), path = new URL(request.url()).pathname.replace('/api/admin/routers', '');
    if (!request.url().includes('/api/admin/routers')) return route.fulfill({ json: {} });
    assert.equal(request.headers().authorization, `Bearer ${token}`);
    const body = request.method() === 'GET' ? null : request.postDataJSON();
    if (body) writes.push({ path, body });
    if (path === '/1/support' && request.method() === 'GET') return route.fulfill({ json: { sessions: supportSession ? [supportSession] : [] } });
    if (path === '/1/support' && request.method() === 'POST') {
      supportSession = { id: 'support-fixture', router_id: '1', status: 'active', reason: body.reason, expires_at: new Date(Date.now() + 900000).toISOString() };
      return route.fulfill({ json: supportSession });
    }
    if (path === '/1/support/support-fixture' && request.method() === 'GET') return route.fulfill({ json: { session: supportSession, commands: supportCommands } });
    if (path === '/1/support/support-fixture' && request.method() === 'DELETE') { supportSession.status = 'closed'; return route.fulfill({ json: { closed: true } }); }
    if (path === '/1/support/support-fixture/commands') {
      const command = { id: 'command-fixture', command: body.command, status: 'finished', exit_code: 0, output: 'fixture-command-complete' };
      supportCommands = [command]; return route.fulfill({ json: command });
    }
    if (path === '' && failList) return route.fulfill({ status: 503, json: { detail: 'Fixture unavailable' } });
    if (path === '') return route.fulfill({ json: { routers, stats: { total: routers.length, online: 1 }, permissions: { write: !readonly, diagnostics: true }, capabilities: { max_batch: 100, actions: ['diagnostics', 'refresh', 'vpn_enable', 'vpn_disable', 'set_country', 'reboot'], station_actions: ['inspect', 'prepare'], countries: [{ id: 'DE', name: 'Германия' }, { id: 'NL', name: 'Нидерланды' }], prepare: true, runtime_update: true, firmware_update: false } } });
    if (path === '/stations') return route.fulfill({ json: { stations: [{ id: 'station-1', name: 'Рабочее место 1', platform: 'macos', status: 'active', online: true, last_seen_at: now, created_at: now, capabilities: ['inspect', 'prepare'] }] } });
    if (path === '/jobs' && request.method() === 'GET') return route.fulfill({ json: { jobs } });
    if (path === '/audit') return route.fulfill({ json: { audit: [] } });
    if (path === '/ota/releases' && request.method() === 'GET') return route.fulfill({ json: { releases } });
    if (path === '/ota/releases' && request.method() === 'POST') {
      const release = { id: body.release_id, sequence: 2, version: '0.1.2', expires_at: Math.floor(Date.now() / 1000) + 86400 };
      releases = [release]; return route.fulfill({ json: { release, created: true } });
    }
    if (path === '/ota/campaigns' && request.method() === 'GET') return route.fulfill({ json: { campaigns } });
    if (path === '/ota/campaigns' && request.method() === 'POST') {
      assert.ok(body.idempotency_key); assert.ok(body.router_ids.length > 0);
      const campaign = { id: 'campaign-fixture', release_id: body.release_id, channel: body.channel, status: 'active', created_at: now,
        targets: body.router_ids.map(router_id => ({ router_id, state: 'pending', updated_at: now })) };
      campaigns = [campaign]; return route.fulfill({ json: { campaign } });
    }
    if (path === '/ota/campaigns/campaign-fixture/pause') {
      campaigns[0].status = 'paused'; return route.fulfill({ json: { campaign: campaigns[0] } });
    }
    if (path === '/bulk') { routers.push(...body.routers.map((item, index) => ({ ...item, id: `new-${index}`, state: 'stock', online: false }))); return route.fulfill({ json: { routers: body.routers } }); }
    if (path === '/jobs' && request.method() === 'POST') { assert.ok(body.router_ids.length > 0); assert.ok(body.idempotency_key); jobs = body.router_ids.map(id => ({ id: `job-${id}`, router_id: id, action: body.action, status: 'queued', created_at: now })); return route.fulfill({ json: { jobs } }); }
    if (path === '/enrollments') return route.fulfill({ json: { enrollment_code: code, enrollment_id: 'enrollment-test', kind: body.kind, expires_at: new Date(Date.now() + 600000).toISOString() } });
    if (path === '/1' || path === '/2') {
      const router = routers.find(item => item.id === path.slice(1));
      return route.fulfill({ json: { router, jobs: [], audit: [] } });
    }
    throw new Error(`Unmocked fixture request: ${request.method()} ${path}`);
  });
  await page.goto(`${base}/admin/routers/`);
  if (authenticated) await page.getByRole('heading', { name: 'Роутеры', exact: true }).waitFor();
  return { page, context, writes, errors };
}

let checks = 0;
try {
  const desktop = await fixture(); const { page, writes, errors } = desktop;
  await page.getByRole('button', { name: 'TEA-001 Xiaomi AX3000T · RD23', exact: true }).waitFor();
  assert.equal(writes.length, 0, 'No mutation may happen merely by opening the page'); checks++;
  await page.getByRole('button', { name: 'TEA-001 Xiaomi AX3000T · RD23', exact: true }).click();
  await page.getByRole('button', { name: 'Сервисная консоль', exact: true }).click();
  assert.equal(writes.length, 0, 'Opening the console tab does not grant root access');
  await page.getByRole('button', { name: 'Открыть сервисный сеанс', exact: true }).click();
  await page.getByRole('button', { name: 'Состояние WAN', exact: true }).waitFor();
  assert.equal(writes.at(-1).body.minutes, 15);
  await page.getByRole('button', { name: 'Состояние WAN', exact: true }).click();
  await page.getByRole('button', { name: 'Выполнить', exact: true }).click();
  await page.getByText('fixture-command-complete', { exact: true }).waitFor();
  assert.equal(writes.at(-1).body.command, 'ubus call network.interface.wan status');
  await page.getByRole('button', { name: 'Закрыть доступ', exact: true }).click();
  await page.getByRole('button', { name: 'Открыть сервисный сеанс', exact: true }).waitFor();
  await page.getByRole('dialog').getByRole('button', { name: 'Close', exact: true }).click(); checks++;
  await page.getByRole('checkbox', { name: 'Выбрать TEA-001' }).check();
  await page.getByRole('button', { name: 'Изменить страну VPN', exact: true }).click();
  await page.getByRole('dialog').getByRole('combobox').selectOption('DE');
  await page.getByRole('button', { name: 'Поставить в очередь' }).click();
  await page.getByRole('heading', { name: 'Очередь операций' }).waitFor();
  assert.deepEqual(writes.at(-1).body.parameters, { country: 'DE' });
  assert.deepEqual(writes.at(-1).body.router_ids, ['1']); checks++;
  await page.getByRole('tab', { name: 'Устройства', exact: true }).click();
  await page.getByTestId('fleet-add-router').click();
  const add = page.getByRole('dialog');
  assert.equal(await add.getByRole('button', { name: 'Добавить в реестр' }).isDisabled(), true);
  await add.getByLabel('Инвентарный номер *', { exact: true }).fill('TEA-003');
  await add.getByRole('button', { name: 'Добавить в реестр' }).click();
  await page.getByRole('button', { name: 'TEA-003 Xiaomi AX3000T · RD23', exact: true }).waitFor();
  assert.equal(writes.at(-1).body.routers[0].asset_tag, 'TEA-003'); checks++;
  await page.getByRole('checkbox', { name: 'Выбрать TEA-001' }).check();
  await page.getByRole('button', { name: 'Перезагрузить', exact: true }).click();
  assert.equal(await page.getByRole('button', { name: 'Поставить в очередь' }).isDisabled(), true);
  await page.getByRole('dialog').getByRole('button', { name: 'Отмена' }).click(); checks++;
  await page.getByRole('tab', { name: 'Станции подготовки', exact: true }).click();
  await page.getByRole('button', { name: 'Подключить станцию', exact: true }).click();
  const enrollment = page.getByRole('dialog');
  await enrollment.getByRole('link', { name: 'Скачать помощник', exact: false }).waitFor();
  assert.equal(await enrollment.getByRole('link', { name: 'Скачать помощник', exact: false }).getAttribute('href'), packageManifest.url);
  await enrollment.getByLabel('Название станции').fill('Windows station');
  await enrollment.getByLabel('Операционная система').selectOption('windows');
  await enrollment.getByRole('button', { name: 'Создать одноразовый код' }).click();
  await enrollment.getByText(code, { exact: true }).waitFor();
  assert.equal(writes.at(-1).body.platform, 'windows');
  assert.equal(await page.evaluate(value => JSON.stringify(localStorage).includes(value), code), false);
  await enrollment.getByRole('button', { name: 'Готово, закрыть' }).click();
  assert.equal(await page.getByText(code, { exact: true }).count(), 0); checks++;
  await page.getByRole('tab', { name: 'Обновления', exact: true }).click();
  await page.getByRole('heading', { name: 'Обновления TeaVPN', exact: true }).waitFor();
  await page.getByLabel('Идентификатор опубликованного релиза').fill('runtime-fixture-002');
  await page.getByRole('button', { name: 'Проверить и зарегистрировать', exact: true }).click();
  await page.getByRole('option', { name: /runtime-fixture-002/ }).waitFor({ state: 'attached' });
  await page.getByRole('checkbox', { name: 'Обновить TEA-002', exact: true }).check();
  await page.getByLabel('Канал выпуска').selectOption('stable');
  await page.getByRole('button', { name: 'Назначить выбранным (2)', exact: true }).click();
  await page.getByRole('heading', { name: 'runtime-fixture-002', exact: true }).waitFor();
  assert.deepEqual(writes.at(-1).body.router_ids, ['1', '2']);
  assert.equal(writes.at(-1).body.channel, 'stable');
  assert.equal(writes.at(-1).body.pause_after_failures, 1); checks++;
  await page.getByRole('button', { name: 'Приостановить', exact: true }).click();
  await page.getByText(/Выпуск приостановлен|Приостановлено/, { exact: false }).waitFor();
  assert.equal(writes.at(-1).path, '/ota/campaigns/campaign-fixture/pause'); checks++;
  await page.getByRole('tab', { name: 'Устройства', exact: true }).click();
  await page.screenshot({ path: '/tmp/teavpn-fleet-desktop.png', fullPage: true });
  assert.deepEqual(errors, []);
  await page.getByRole('link', { name: 'Servers', exact: true }).first().click();
  await page.getByText('MAIN_SPA', { exact: true }).waitFor();
  assert.equal(new URL(page.url()).pathname, '/admin/servers'); checks++;
  await desktop.context.close();

  const mobile = await fixture({ width: 390, height: 844 });
  await mobile.page.getByRole('button', { name: 'TEA-001 Xiaomi AX3000T · RD23', exact: true }).waitFor();
  assert.equal(await mobile.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true, 'Page must not overflow mobile viewport');
  await mobile.page.screenshot({ path: '/tmp/teavpn-fleet-mobile.png', fullPage: true });
  await mobile.page.getByTestId('fleet-add-router').click();
  await mobile.page.getByRole('dialog').getByRole('button', { name: 'Партия из CSV' }).click();
  await mobile.page.getByLabel('CSV с заголовком').fill('asset_tag,mac\nMOBILE-1,02:00:00:00:00:11\nMOBILE-2,02:00:00:00:00:12');
  await mobile.page.getByRole('button', { name: 'Добавить в реестр' }).click();
  await mobile.page.getByRole('button', { name: 'MOBILE-2 Xiaomi AX3000T · RD23', exact: true }).waitFor();
  assert.equal(mobile.writes.at(-1).body.routers.length, 2);
  await mobile.page.getByRole('tab', { name: 'Обновления', exact: true }).click();
  await mobile.page.getByRole('heading', { name: 'Обновления TeaVPN', exact: true }).waitFor();
  assert.equal(await mobile.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true, 'OTA view must fit the mobile viewport');
  await mobile.page.screenshot({ path: '/tmp/teavpn-fleet-ota-mobile.png', fullPage: true });
  assert.deepEqual(mobile.errors, []); checks++;
  await mobile.context.close();

  const readonly = await fixture(undefined, { readonly: true });
  await readonly.page.getByRole('button', { name: 'TEA-001 Xiaomi AX3000T · RD23', exact: true }).waitFor();
  assert.equal(await readonly.page.getByTestId('fleet-add-router').isDisabled(), true);
  await readonly.page.getByRole('checkbox', { name: 'Выбрать TEA-001' }).check();
  await readonly.page.getByRole('button', { name: 'Диагностика', exact: true }).waitFor();
  assert.equal(await readonly.page.getByRole('button', { name: 'Включить VPN', exact: true }).count(), 0);
  await readonly.page.getByRole('tab', { name: 'Обновления', exact: true }).click();
  assert.equal(await readonly.page.getByRole('button', { name: 'Проверить и зарегистрировать', exact: true }).isDisabled(), true);
  assert.equal(await readonly.page.getByRole('checkbox', { name: 'Обновить TEA-001', exact: true }).isDisabled(), true);
  assert.equal(readonly.writes.length, 0); checks++;
  await readonly.context.close();

  const unavailable = await fixture(undefined, { failList: true });
  await unavailable.page.getByRole('alert').filter({ hasText: 'Не обновлены: устройства' }).waitFor();
  assert.equal(await unavailable.page.getByTestId('fleet-add-router').isDisabled(), true);
  assert.equal(unavailable.writes.length, 0); checks++;
  await unavailable.context.close();

  const anonymous = await fixture(undefined, { authenticated: false });
  await anonymous.page.waitForURL(`${base}/admin/login`);
  assert.equal(anonymous.writes.length, 0); checks++;
  await anonymous.context.close();

  const loader = await readFile(resolve(here, 'router-fleet-navigation.js'), 'utf8');
  const navigation = await browser.newContext(); const navPage = await navigation.newPage();
  for (const path of ['/admin', '/admin/login', '/admin/login/', '/', '/administrator']) {
    await navPage.goto(base + path);
    await navPage.setContent('<!doctype html><html><body><nav id="desktop"><a href="/admin/servers">Servers</a></nav><nav id="mobile"><a href="/admin/servers">Servers</a></nav></body></html>');
    await navPage.addScriptTag({ content: loader });
    const expected = path === '/admin' ? 2 : 0;
    await navPage.waitForFunction(count => document.querySelectorAll('[data-teavpn-fleet-nav]').length === count, expected);
    for (let i = 0; i < 4; i++) await navPage.evaluate(() => document.body.appendChild(document.createElement('span')));
    assert.equal(await navPage.locator('[data-teavpn-fleet-nav]').count(), expected);
    if (expected) { assert.equal(await navPage.locator('#desktop [data-teavpn-fleet-nav]').count(), 1); assert.equal(await navPage.locator('#mobile [data-teavpn-fleet-nav]').count(), 1); }
    checks++;
  }
  await navPage.goto(base + '/admin');
  await navPage.setContent('<!doctype html><html><body><nav><a href="/admin/servers">Servers</a><a href="/admin/routers">Роутеры</a></nav><nav><a href="/admin/servers">Servers</a><a href="/admin/routers/">Роутеры</a></nav></body></html>');
  await navPage.addScriptTag({ content: loader });
  assert.equal(await navPage.locator('[data-teavpn-fleet-nav]').count(), 0);
  assert.equal(await navPage.getByRole('link', { name: 'Роутеры', exact: true }).count(), 2); checks++;
  await navigation.close();
  console.log(JSON.stringify({ ok: true, browser_checks: checks, csv_redaction_manifest: 'passed', navigation_loader: 'passed', production_requests: 0, screenshots: ['/tmp/teavpn-fleet-desktop.png', '/tmp/teavpn-fleet-mobile.png'] }));
} finally { await browser.close(); await new Promise(resolve => server.close(resolve)); }
