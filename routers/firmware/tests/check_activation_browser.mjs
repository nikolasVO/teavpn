#!/usr/bin/env node
// Local browser contract smoke. All account/API traffic uses synthetic fixtures;
// external traffic is blocked. This never logs in to production or makes charges.
// Prerequisite: node production/web/build-router-activation.mjs
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { resolve, extname } from 'node:path';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const build = resolve(root, 'production/web/router-activation-build');
const require = createRequire(resolve(root, 'routers/firmware/ui/package.json'));
const { chromium, expect } = require('@playwright/test');
const manifest = JSON.parse(await readFile(resolve(build, 'build-manifest.json'), 'utf8'));
const scriptPath = Object.keys(manifest.files).find(path => path.endsWith('.js'));
const script = await readFile(resolve(build, scriptPath), 'utf8');
assert(script.includes('/router/activate'), 'Build the production web bundle with the activation page first');
const html = await readFile(resolve(build, 'index.html'), 'utf8');
assert(html.includes('/router/activate/assets/') && !html.includes('src="/assets/') && !html.includes('href="/assets/'));
const mime = { '.html': 'text/html', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png' };
const server = createServer(async (request, response) => {
  const pathname = new URL(request.url, 'http://localhost').pathname;
  if (pathname === '/') { response.writeHead(200, { 'Content-Type': 'text/html' }).end('<!doctype html><title>Existing application</title><p>Existing application preserved</p>'); return; }
  const candidate = pathname.startsWith('/router/activate/assets/') ? resolve(build, pathname.slice('/router/activate/'.length))
    : ['/router/activate', '/router/activate/'].includes(pathname) ? resolve(build, 'index.html') : '';
  if (!candidate.startsWith(build + '/')) { response.writeHead(403).end(); return; }
  try { response.writeHead(200, { 'Content-Type': mime[extname(candidate)] ?? 'application/octet-stream' }); response.end(await readFile(candidate)); }
  catch { response.writeHead(404).end(); }
});
await new Promise(done => server.listen(0, '127.0.0.1', done));
const origin = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ channel: 'chrome' });
try {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  const writes = [];
  let approved = false, operatorTest = false;
  await context.route('**/*', route => route.request().url().startsWith(origin) ? route.fallback() : route.abort());
  await context.route(`${origin}/api/**`, async route => {
    const url = new URL(route.request().url()), method = route.request().method();
    if (method !== 'GET') writes.push({ path: url.pathname, method, body: route.request().postDataJSON() });
    if (url.pathname === '/api/auth/login-email') return route.fulfill({ json: { token: 'synthetic-audit-token', user: { id: 'synthetic-owner', email: 'fixture@example.test' } } });
    if (url.pathname === '/api/user/certificates') return route.fulfill({ json: [] });
    if (url.pathname === '/api/router/v1/account/clients') return route.fulfill({ json: { clients: [{ id: operatorTest ? 'synthetic-test-slot' : 'synthetic-paid-slot', name: operatorTest ? 'Тестовый MAX · роутер' : 'MAX · existing paid fixture', access_type: operatorTest ? 'operator_test' : 'purchase', access_label: operatorTest ? 'Тестовый MAX' : 'Оплаченная подписка', expires_at: '2027-11-06T00:00:00Z' }] } });
    if (url.pathname === '/api/router/v1/account/devices') return route.fulfill({ json: { devices: approved ? [{ id: 'synthetic-router', name: 'Роутер для проверки', model: 'Xiaomi AX3000T RD23', status: 'pending', xray_client_id: 'synthetic-paid-slot' }] : [] } });
    if (url.pathname === '/api/router/v1/pair/approve') {
      assert.deepEqual(route.request().postDataJSON(), { user_code: '1234ABCD', xray_client_id: 'synthetic-paid-slot' });
      assert.equal(route.request().headers().authorization, 'Bearer synthetic-audit-token');
      approved = true;
      return route.fulfill({ json: { status: 'approved', device_id: 'synthetic-router' } });
    }
    if (url.pathname === '/api/router/v1/account/devices/synthetic-router' && method === 'DELETE') return route.fulfill({ json: { status: 'revoked' } });
    throw new Error(`Unexpected API request: ${method} ${url.pathname}`);
  });
  await page.goto(origin + '/router/activate/?code=1234-ABCD');
  await expect(page.getByText('Вход в личный кабинет', { exact: true })).toBeVisible();
  await page.getByLabel('Email', { exact: true }).fill('fixture@example.test');
  await page.getByLabel('Пароль', { exact: true }).fill('synthetic-password-not-real');
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await expect(page.getByLabel('Код из интерфейса роутера')).toHaveValue('1234-ABCD');
  await expect(page.getByLabel('VPN-профиль', { exact: true })).toHaveValue('synthetic-paid-slot');
  await page.getByRole('button', { name: 'Подтвердить подключение роутера' }).click();
  await expect(page.getByRole('status')).toContainText('Подключение подтверждено');
  assert.equal(new URL(page.url()).searchParams.has('code'), false);
  await expect(page.getByText('Ожидает подключения', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Отозвать подключение', exact: true }).click();
  assert(!writes.some(write => write.method === 'DELETE'), 'Revocation must wait for explicit confirmation');
  await page.getByRole('button', { name: 'Отозвать подключение', exact: true }).click();
  await expect(page.getByText('Подключение отозвано', { exact: true })).toBeVisible();
  assert.deepEqual(writes.map(({ path, method }) => ({ path, method })), [
    { path: '/api/auth/login-email', method: 'POST' },
    { path: '/api/router/v1/pair/approve', method: 'POST' },
    { path: '/api/router/v1/account/devices/synthetic-router', method: 'DELETE' },
  ]);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Mobile layout must not overflow');
  operatorTest = true;
  const testPage = await context.newPage();
  await testPage.goto(origin + '/router/activate/?code=1234-ABCD');
  await expect(testPage.getByLabel('VPN-профиль', { exact: true })).toHaveValue('synthetic-test-slot');
  await expect(testPage.getByText('Временный тестовый доступ оператора. Это не покупка и не оплата подписки.', { exact: true })).toBeVisible();
  await expect(testPage.getByRole('option', { name: /Тестовый MAX/ })).toHaveCount(1);
  await testPage.getByRole('link', { name: 'На главную', exact: true }).click();
  await expect(testPage).toHaveTitle('Existing application');
  await expect(testPage.getByText('Existing application preserved')).toBeVisible();
  console.log(JSON.stringify({ local_mock_only: true, standalone_route: '/router/activate/', absolute_asset_prefix: true, login_preserves_code: true, paid_slot_selection: true,
    approval_contract: true, code_removed_after_approval: true, explicit_revoke_confirmation: true,
    no_billing_or_provisioning_requests: true, operator_test_labeled_honestly: true, home_reloads_existing_application: true, mobile_width: 390 }));
} finally {
  await browser.close();
  await new Promise(done => server.close(done));
}
