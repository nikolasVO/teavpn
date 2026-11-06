#!/usr/bin/env node
// Reads {email,password} only from JSON stdin. Real public login + read-only UI.
// No pairing, approval, revocation, billing, provisioning or persistent browser.
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const require = createRequire(resolve(root, 'routers/firmware/ui/package.json'));
const { chromium } = require('@playwright/test');
const origin = 'https://vpntea.store';
let browser, context, stage = 'input', loginCount = 0, blockedWrites = 0;
try {
  let raw = '';
  for await (const chunk of process.stdin) {
    raw += chunk;
    if (raw.length > 16384) throw new Error('invalid_input');
  }
  const credentials = JSON.parse(raw);
  raw = '';
  if (typeof credentials.email !== 'string' || typeof credentials.password !== 'string'
      || !credentials.email || !credentials.password) throw new Error('invalid_input');
  stage = 'browser';
  browser = await chromium.launch({ channel: 'chrome' });
  context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  await context.route('**/*', async route => {
    const request = route.request(), method = request.method(), url = new URL(request.url());
    if (['GET', 'HEAD', 'OPTIONS'].includes(method)) return route.continue();
    if (method === 'POST' && url.origin === origin && url.pathname === '/api/auth/login-email' && loginCount === 0) {
      loginCount++;
      return route.continue();
    }
    blockedWrites++;
    return route.abort('blockedbyclient');
  });
  await context.routeWebSocket('**/*', socket => socket.close());
  const page = await context.newPage();
  page.setDefaultTimeout(20_000);
  stage = 'public_page';
  await page.goto(origin + '/router/activate/', { waitUntil: 'domcontentloaded', timeout: 45_000 });
  stage = 'login';
  await page.getByLabel('Email', { exact: true }).fill(credentials.email);
  await page.getByLabel('Пароль', { exact: true }).fill(credentials.password);
  credentials.password = '';
  credentials.email = '';
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  stage = 'account';
  await page.getByRole('heading', { name: 'Роутер TeaVPN', exact: true }).waitFor();
  const selection = page.getByLabel('VPN-профиль', { exact: true });
  await selection.waitFor();
  const testOption = selection.getByRole('option', { name: /Тестовый MAX/ });
  if (await testOption.count() !== 1) throw new Error('test_access_missing');
  const value = await testOption.getAttribute('value');
  await selection.selectOption(value);
  if (!await page.getByText('Временный тестовый доступ оператора. Это не покупка и не оплата подписки.', { exact: true }).isVisible()) throw new Error('test_label_missing');
  const body = await page.locator('body').innerText();
  if (body.includes('Ожидает подключения') || body.split('\n').some(line => line.trim() === 'Подключён')) throw new Error('unexpected_active_router');
  if (!await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)) throw new Error('mobile_overflow');
  if (loginCount !== 1 || blockedWrites !== 0) throw new Error('unexpected_write_attempt');
  console.log(JSON.stringify({ ok: true, real_public_page: true, login: true, test_option: true,
    honest_operator_label: true, no_active_router: true, mobile_width: 390,
    login_posts: loginCount, blocked_non_login_writes: blockedWrites,
    paired: false, billing_writes: false, credentials_logged: false }));
} catch (error) {
  const allowed = new Set(['invalid_input', 'test_access_missing', 'test_label_missing', 'unexpected_active_router', 'mobile_overflow', 'unexpected_write_attempt']);
  console.log(JSON.stringify({ ok: false, stage, reason: allowed.has(error?.message) ? error.message : 'check_failed',
    login_posts: loginCount, blocked_non_login_writes: blockedWrites, credentials_logged: false }));
  process.exitCode = 1;
} finally {
  await context?.close();
  await browser?.close();
}
