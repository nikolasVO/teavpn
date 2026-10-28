import { test, expect, type Page } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';

const byId = (page: Page, id: string) => page.getByTestId(id);
const browserErrors = new WeakMap<Page, string[]>();
const saved = (page: Page) => page.evaluate(() => JSON.parse(localStorage.getItem('tea.router.plans.v1')!));
async function addProfile(page: Page, name = 'Домашняя сеть') {
  await byId(page, 'header.add').click();
  await byId(page, 'profile.name').fill(name);
  await byId(page, 'profile.model').fill('Тестовая модель · версия для проверки');
  await byId(page, 'profile.save').click();
  await expect(byId(page, 'profile.save')).toBeDisabled();
}

test.beforeEach(async ({ page }) => {
  const errors: string[] = [];
  browserErrors.set(page, errors);
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', response => { if (response.status() >= 400) errors.push(`${response.status()} ${response.url()}`); });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Обзор сети', exact: true })).toBeVisible();
});
test.afterEach(async ({ page }) => { expect(browserErrors.get(page), 'No missing assets or browser runtime errors').toEqual([]); });

test('profile validation, focused typing, persistence, discard, families and deletion', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await byId(page, 'header.add').click();
  const name = byId(page, 'profile.name');
  await name.fill('');
  await name.pressSequentially('Домашняя сеть', { delay: 15 });
  await expect(name).toBeFocused();
  await expect(name).toHaveValue('Домашняя сеть');
  await byId(page, 'profile.managementUrl').fill('http://203.0.113.1');
  await byId(page, 'profile.save').click();
  await expect(byId(page, 'form.errors')).toContainText('HTTP разрешён только');
  expect(await page.evaluate(() => localStorage.getItem('tea.router.plans.v1'))).toBeNull();
  await byId(page, 'profile.managementUrl').fill('http://192.168.1.1');
  await byId(page, 'profile.lanSubnet').fill('192.168.1.2/24');
  await byId(page, 'profile.save').click();
  await expect(byId(page, 'form.errors')).toContainText('Нужен адрес сети');
  await byId(page, 'profile.lanSubnet').fill('192.168.1.0/24');
  for (const family of ['openwrt', 'routeros', 'asuswrt-merlin', 'keenetic', 'pfsense', 'opnsense', 'generic']) {
    await byId(page, 'profile.firmware').selectOption(family);
    await expect(byId(page, 'profile.firmware')).toHaveValue(family);
  }
  await byId(page, 'profile.save').click();
  expect((await saved(page)).profiles[0].name).toBe('Домашняя сеть');
  await page.reload();
  await byId(page, 'nav.profiles').click();
  await expect(name).toHaveValue('Домашняя сеть');
  await expect(byId(page, 'profile.firmware')).toHaveValue('generic');
  await name.fill('Несохранённое изменение');
  await byId(page, 'profiles.add').click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await byId(page, 'dialog.cancel').click();
  await expect(name).toHaveValue('Несохранённое изменение');
  await byId(page, 'profiles.add').click();
  await byId(page, 'dialog.confirm').click();
  await expect(byId(page, 'profile.delete')).toHaveCount(0);
  await name.fill('Второй роутер');
  await byId(page, 'profile.save').click();
  expect((await saved(page)).profiles).toHaveLength(2);
  await byId(page, 'profile.delete').click();
  await byId(page, 'dialog.cancel').click();
  expect((await saved(page)).profiles).toHaveLength(2);
  await byId(page, 'profile.delete').click();
  await byId(page, 'dialog.confirm').click();
  expect((await saved(page)).profiles).toHaveLength(1);
  await expect(name).toHaveValue('Домашняя сеть');
  expect(errors).toEqual([]);
});

test('selected devices, DNS, cancellation and save keep the displayed plan consistent', async ({ page }) => {
  await addProfile(page);
  await byId(page, 'nav.routes').click();
  await byId(page, 'routing.selected').click();
  await byId(page, 'routing.save').click();
  await expect(byId(page, 'form.errors')).toContainText('Добавьте хотя бы один');
  await byId(page, 'device.ip').fill('192.168.9.20');
  await byId(page, 'device.add').click();
  await expect(page.getByRole('alert').last()).toContainText('внутри LAN');
  await byId(page, 'device.ip').fill('192.168.1.20');
  await byId(page, 'device.add').click();
  await expect(byId(page, 'devices.list')).toContainText('192.168.1.20');
  await byId(page, 'device.ip').fill('192.168.1.20');
  await byId(page, 'device.add').click();
  await expect(page.getByRole('alert').last()).toContainText('повторяется');
  await byId(page, 'routing.dnsMode').selectOption('custom');
  await byId(page, 'routing.dnsServers').fill('1.1.1.1, 9.9.9.9');
  await byId(page, 'routing.killSwitch').uncheck();
  await byId(page, 'routing.save').click();
  expect((await saved(page)).profiles[0]).toMatchObject({ routingMode: 'selected', selectedDevices: ['192.168.1.20'], dnsServers: ['1.1.1.1', '9.9.9.9'], killSwitch: false });
  await byId(page, 'routing.dnsServers').fill('8.8.8.8');
  await byId(page, 'routing.cancel').click();
  await byId(page, 'dialog.confirm').click();
  await expect(byId(page, 'routing.dnsServers')).toHaveValue('1.1.1.1, 9.9.9.9');
  await page.reload();
  await byId(page, 'nav.routes').click();
  await expect(byId(page, 'routing.selected')).toHaveAttribute('aria-pressed', 'true');
  await expect(byId(page, 'routing.dnsServers')).toHaveValue('1.1.1.1, 9.9.9.9');
  await expect(byId(page, 'routing.killSwitch')).not.toBeChecked();
  await byId(page, 'routing.dnsServers').fill('1.1.1.1, 9.9.9.9, 8.8.8.8, 8.8.4.4');
  await expect(byId(page, 'toast')).toContainText('не больше трёх');
  await expect(byId(page, 'routing.dnsServers')).toHaveValue('1.1.1.1, 9.9.9.9');
});

test('demo can be cancelled and never claims a protected connection', async ({ page }) => {
  const externalRequests: string[] = [];
  page.on('request', request => { if (!request.url().startsWith('http://127.0.0.1:4175')) externalRequests.push(request.url()); });
  await addProfile(page);
  await byId(page, 'nav.diagnostics').click();
  await byId(page, 'diagnostics.run').click();
  await expect(byId(page, 'diagnostic.server.required')).toContainText('Нужны данные VPN-сервера');
  await byId(page, 'demo.toggle').click();
  await expect(byId(page, 'demo.status')).toContainText('Запуск');
  await byId(page, 'demo.toggle').click();
  await expect(byId(page, 'demo.status')).toContainText('остановлена');
  await page.waitForTimeout(1100);
  await expect(byId(page, 'demo.status')).toContainText('остановлена');
  await byId(page, 'demo.toggle').click();
  await expect(byId(page, 'demo.status')).toContainText('VPN выключен');
  await expect(page.getByText('Локально · VPN выключен')).toBeVisible();
  await byId(page, 'demo.toggle').click();
  await expect(byId(page, 'demo.status')).toContainText('остановлена');
  expect(externalRequests).toEqual([]);
});

test('validated export/import is atomic and destructive actions require confirmation', async ({ page }) => {
  await addProfile(page, 'Первый профиль');
  const initial = await saved(page);
  await byId(page, 'nav.exchange').click();
  const downloadEvent = page.waitForEvent('download');
  await byId(page, 'export.download').click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toMatch(/^tea-router-plan-.*\.json$/);
  await byId(page, 'import.text').fill('{"invalid":true}');
  await byId(page, 'import.submit').click();
  await expect(byId(page, 'form.errors')).toContainText('Неизвестный формат');
  await expect(page.getByRole('dialog')).not.toBeVisible();
  expect(await saved(page)).toEqual(initial);
  const withSecret = structuredClone(initial);
  withSecret.profiles[0].privateKey = 'DO NOT IMPORT';
  await byId(page, 'import.text').fill(JSON.stringify(withSecret));
  await byId(page, 'import.submit').click();
  await expect(byId(page, 'form.errors')).toContainText('ключи, пароли');
  expect(await saved(page)).toEqual(initial);
  const imported = structuredClone(initial);
  imported.profiles[0].name = 'Импортированный профиль';
  await byId(page, 'import.file').setInputFiles({ name: 'router-plan.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(imported)) });
  await expect(byId(page, 'import.text')).toHaveValue(JSON.stringify(imported));
  await byId(page, 'import.submit').click();
  await expect(page.getByRole('dialog')).toContainText('Файл прошёл проверку');
  await byId(page, 'dialog.cancel').click();
  expect(await saved(page)).toEqual(initial);
  await byId(page, 'import.submit').click();
  await byId(page, 'dialog.confirm').click();
  expect((await saved(page)).profiles[0].name).toBe('Импортированный профиль');
  await byId(page, 'nav.settings').click();
  await byId(page, 'settings.reset').click();
  await byId(page, 'dialog.cancel').click();
  expect((await saved(page)).profiles).toHaveLength(1);
  await byId(page, 'settings.reset').click();
  await byId(page, 'dialog.confirm').click();
  expect(await page.evaluate(() => localStorage.getItem('tea.router.plans.v1'))).toBeNull();
  await byId(page, 'nav.dashboard').click();
  await expect(page.getByText('Профили роутеров', { exact: true }).last()).toBeVisible();
});

test('themes, responsive widths and screenshots remain usable', async ({ page }) => {
  const output = resolve('../docs/screenshots');
  await mkdir(output, { recursive: true });
  await addProfile(page, 'Домашняя сеть');
  await byId(page, 'nav.dashboard').click();
  await page.screenshot({ path: resolve(output, 'overview-dark.png'), fullPage: true });
  await byId(page, 'nav.settings').click();
  await byId(page, 'theme.light').click();
  await expect(page.locator('.app')).toHaveAttribute('data-theme', 'light');
  await page.reload();
  await expect(page.locator('.app')).toHaveAttribute('data-theme', 'light');
  await byId(page, 'nav.profiles').click();
  await page.screenshot({ path: resolve(output, 'profile-light.png'), fullPage: true });
  await byId(page, 'nav.settings').click();
  await byId(page, 'theme.dark').click();
  for (const width of [320, 390, 768, 1024]) {
    await page.setViewportSize({ width, height: 900 });
    for (const route of ['dashboard', 'profiles', 'routes', 'diagnostics', 'exchange', 'settings']) {
      await byId(page, `nav.${route}`).click();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      expect(overflow, `${route} overflows at ${width}px`).toBe(false);
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await byId(page, 'nav.dashboard').click();
  await page.screenshot({ path: resolve(output, 'mobile.png'), fullPage: true });
});
