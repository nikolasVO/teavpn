import { test, expect, type Page, type ElectronApplication } from '@playwright/test';
import { _electron as electron } from 'playwright';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
let app: ElectronApplication;
let page: Page;
let profile: string;
let errors: string[];
async function launch() {
  const env = { ...process.env, TEA_PROFILE_DIR: profile };
  delete env.ELECTRON_RUN_AS_NODE;
  app = await electron.launch({ args: ['.'], env });
  page = await app.firstWindow();
  page.on('pageerror', error => errors.push(error.message));
  await expect(page.getByTestId('welcome.demo')).toBeVisible();
}
async function closeApp() {
  if (!app || app.process().exitCode !== null) return;
  // Let the inspector evaluation return before Electron tears down its context.
  const closed = app.waitForEvent('close');
  await app.evaluate(({ app }) => { setTimeout(() => app.quit(), 0); });
  await closed;
}
test.beforeEach(async () => { profile = await fs.mkdtemp(path.join(os.tmpdir(), 'tea-desktop-ui-')); errors = []; await launch(); });
test.afterEach(async () => { await closeApp(); await fs.rm(profile, { recursive: true, force: true }); expect(errors).toEqual([]); });
async function enter() { await page.getByTestId('welcome.demo').click(); await expect(page.getByTestId('connection.status')).toHaveText('Не подключено'); }

test('real desktop shell is isolated and demo connection can be cancelled', async () => {
  expect(page.url()).toBe('tea://app/index.html');
  expect(await page.evaluate(() => typeof (window as any).require)).toBe('undefined');
  expect(await page.evaluate(() => typeof (window as any).process)).toBe('undefined');
  expect((await page.evaluate(() => window.teaDesktop!.getInfo())).platform).toBe(process.platform);
  expect(await page.evaluate(() => window.teaDesktop!.openExternal('file:///etc/passwd' as any))).toEqual({ ok: false, message: 'not-configured' });
  expect(await page.evaluate(async () => { try { await fetch('https://example.com'); return true; } catch { return false; } })).toBe(false);
  await enter();
  await page.getByTestId('connection.power').click();
  await page.getByTestId('permission.accept').click();
  await page.getByTestId('connection.power').click();
  await expect(page.getByTestId('connection.status')).toHaveText('Не подключено');
  await page.waitForTimeout(1350);
  await expect(page.getByTestId('connection.status')).toHaveText('Не подключено');
  await page.getByTestId('connection.power').click();
  await expect(page.getByTestId('connection.status')).toHaveText('Демо включено');
  await page.getByTestId('connection.power').click();
  await expect(page.getByTestId('connection.status')).toHaveText('Не подключено');
});

test('search retains focus, preferences survive a real process restart, logout resets demo', async () => {
  await enter();
  await page.getByTestId('nav.servers').click();
  await page.getByTestId('server.search').pressSequentially('Frankfurt');
  await expect(page.getByTestId('server.search')).toBeFocused();
  await expect(page.getByTestId('server.de')).toBeVisible();
  await expect(page.getByTestId('server.fr')).toHaveCount(0);
  await page.getByTestId('server.de').click();
  await page.getByTestId('nav.settings').click();
  await page.getByRole('button', { name: /Тема оформления/ }).click();
  await page.getByTestId('theme.light').click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await closeApp();
  await launch();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await enter();
  await expect(page.getByText('Германия', { exact: true })).toBeVisible();
  await page.getByTestId('nav.profile').click();
  await page.getByTestId('profile.logout').click();
  await page.getByTestId('dialog.confirm').click();
  await expect(page.getByTestId('welcome.demo')).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
});

test('test subscription gates connection and activation returns to the home root', async () => {
  await enter();
  await page.getByTestId('nav.subscription').click();
  await page.getByRole('button', { name: 'Тестовые состояния доступа', exact: true }).click();
  await page.getByTestId('scenario.access.expired').click();
  await page.getByTestId('nav.home').click();
  await page.getByTestId('connection.power').click();
  await expect(page.getByRole('heading', { name: 'Моя подписка', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Тестовые состояния доступа', exact: true }).click();
  await page.getByTestId('activation.preview').click();
  await page.getByTestId('activation.home').click();
  await page.getByTestId('connection.power').click();
  await expect(page.getByTestId('permission.accept')).toBeVisible();
});

test('desktop layout fits compact windows, light theme and English work', async () => {
  await enter();
  await fs.mkdir('docs/screenshots', { recursive: true });
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/home-dark.png' });
  await page.getByTestId('nav.settings').click();
  await page.getByRole('button', { name: /Тема оформления/ }).click();
  await page.getByTestId('theme.light').click();
  await page.getByTestId('nav.settings').click();
  await page.getByRole('button', { name: /Язык приложения/ }).click();
  await page.getByTestId('language.en').click();
  await page.getByTestId('nav.home').click();
  await expect(page.getByTestId('connection.status')).toHaveText('Not connected');
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/home-light.png' });
  await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setSize(800, 600));
  await page.waitForTimeout(200);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await expect(page.getByTestId('connection.power')).toBeVisible();
  await expect(page.getByTestId('connection.power')).toBeInViewport({ ratio: 1 });
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/compact-light.png' });
});

test('auth validates the right field, clears passwords and returns to welcome', async () => {
  await page.getByRole('button', { name: 'Создать аккаунт', exact: true }).click();
  await page.getByLabel('Email', { exact: true }).fill('invalid');
  await page.getByRole('button', { name: 'Создать аккаунт', exact: true }).click();
  await expect(page.getByLabel('Email', { exact: true })).toHaveAttribute('aria-invalid', 'true');
  await page.getByLabel('Email', { exact: true }).fill('demo@example.com');
  await page.locator('input[name=password]').fill('short');
  await page.getByRole('button', { name: 'Создать аккаунт', exact: true }).click();
  await expect(page.locator('input[name=password]')).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByLabel('Email', { exact: true })).toHaveAttribute('aria-invalid', 'false');
  await page.locator('input[name=password]').fill('demo-pass-123');
  await page.locator('input[name=confirmation]').fill('different-123');
  await page.getByRole('button', { name: 'Создать аккаунт', exact: true }).click();
  await expect(page.locator('input[name=confirmation]')).toHaveAttribute('aria-invalid', 'true');
  await page.locator('input[name=confirmation]').fill('demo-pass-123');
  await page.getByRole('button', { name: 'Создать аккаунт', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.locator('input[name=password]')).toHaveValue('');
  await expect(page.locator('input[name=confirmation]')).toHaveValue('');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Уже есть аккаунт? Войти', exact: true }).click();
  await page.getByRole('button', { name: 'Нет аккаунта? Зарегистрироваться', exact: true }).click();
  await page.getByRole('button', { name: 'Назад', exact: true }).click();
  await expect(page.getByTestId('welcome.demo')).toBeVisible();
  const saved = await page.evaluate(() => JSON.stringify({ ...localStorage }));
  expect(saved).not.toContain('demo-pass-123');
  expect(saved).not.toContain('demo@example.com');
});

test('automatic server toggle stays in settings and stops the old connection', async () => {
  await enter();
  await page.getByTestId('nav.servers').click();
  await page.getByTestId('server.de').click();
  await page.getByTestId('connection.power').click();
  await page.getByTestId('permission.accept').click();
  await expect(page.getByTestId('connection.status')).toHaveText('Демо включено');
  await page.getByTestId('nav.settings').click();
  await page.getByRole('button', { name: /Настройки VPN/ }).click();
  await page.getByRole('switch', { name: /Автовыбор сервера/ }).click();
  await expect(page.getByRole('heading', { name: 'Настройки подключения', exact: true })).toBeVisible();
  await expect(page.getByRole('switch', { name: /Автовыбор сервера/ })).toBeChecked();
  await page.getByTestId('nav.home').click();
  await expect(page.getByTestId('connection.status')).toHaveText('Не подключено');
  await expect(page.getByText('Нидерланды', { exact: true })).toBeVisible();
});

test('three primary sections retain nested navigation and router cannot imply device access', async () => {
  await enter();
  const primary = page.getByRole('navigation', { name: 'Основная навигация' });
  await expect(primary.getByRole('button')).toHaveCount(3);
  await page.getByTestId('nav.servers').click();
  await expect(page.getByTestId('nav.home')).toHaveAttribute('aria-current', 'page');
  await page.getByRole('button', { name: 'Назад', exact: true }).click();
  await expect(page.getByTestId('connection.status')).toBeVisible();
  await page.getByTestId('nav.router').click();
  await expect(page.getByTestId('router.screen')).toBeVisible();
  await expect(page.getByText('Доступ к роутеру не подключён', { exact: true })).toBeVisible();
  await expect(page.getByRole('switch')).toHaveCount(0);
  await expect(page.getByTestId('nav.router')).toHaveAttribute('aria-current', 'page');
  await fs.mkdir('docs/screenshots', { recursive: true });
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/router-dark.png' });
  await page.getByTestId('nav.settings').click();
  await page.getByTestId('settings.profile').click();
  await expect(page.getByTestId('nav.settings')).toHaveAttribute('aria-current', 'page');
  await page.getByRole('button', { name: 'Назад', exact: true }).click();
  await page.getByTestId('settings.subscription').click();
  await expect(page.getByRole('heading', { name: 'Моя подписка', exact: true })).toBeVisible();
  await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setSize(800, 600));
  await page.getByTestId('nav.router').click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/router-compact-dark.png' });
});
