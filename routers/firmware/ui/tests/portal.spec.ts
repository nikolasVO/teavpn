import { test, expect, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const html = readFileSync(resolve(import.meta.dirname, '../../package/files/www/teavpn-portal/index.html'), 'utf8');
const origin = 'http://192.168.40.1:2080';
const baseline = {
  required: true, reason: 'expired', title: 'Подписка TeaVPN закончилась',
  message: 'Продлите подписку, чтобы снова пользоваться интернетом через VPN.',
  actionLabel: 'Продлить подписку', actionUrl: 'https://vpntea.store/',
  portalUrl: `${origin}/`, ssid: 'My VPN',
};

async function serve(page: Page, current: () => object, requests: string[] = []) {
  await page.route(`${origin}/**`, async route => {
    const request = route.request();
    requests.push(request.url());
    if (request.url() === `${origin}/cgi-bin/teavpn-portal/status`) {
      expect(request.headers().cookie).toBeUndefined();
      await route.fulfill({ json: current() });
    } else await route.fulfill({ contentType: 'text/html', body: html });
  });
  await page.goto(`${origin}/index.html`);
}

test('mobile captive page shows renewal without external assets or admin cookies', async ({ page, context }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await context.addCookies([{ name: 'teavpn_session', value: 'private-session', url: origin }]);
  const requests: string[] = [];
  await serve(page, () => baseline, requests);
  await expect(page).toHaveURL(`${origin}/index.html`);
  await expect(page.getByRole('heading', { name: baseline.title })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Продлить подписку', exact: true })).toHaveAttribute('href', 'https://vpntea.store/');
  await expect(page.getByText('Wi-Fi · My VPN')).toBeVisible();
  await expect(page.getByText('Если сайт оплаты не открывается', { exact: false })).toBeVisible();
  expect(requests.every(url => url.startsWith(origin))).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('unpaired router opens actual dynamic gateway admin, without renewal warning', async ({ page }) => {
  await serve(page, () => ({ ...baseline, reason: 'unpaired', title: 'Подписка TeaVPN не подключена',
    actionLabel: 'Подключить TeaVPN', actionUrl: 'http://192.168.40.1/teavpn/' }));
  await expect(page.getByRole('link', { name: 'Подключить TeaVPN', exact: true })).toHaveAttribute('href', 'http://192.168.40.1/teavpn/');
  await expect(page.getByText('Если сайт оплаты не открывается', { exact: false })).toBeHidden();
});

test('temporary unknown state does not claim that subscription expired', async ({ page }) => {
  await serve(page, () => ({ ...baseline, required: false, reason: 'unknown', title: 'Проверяем доступ к TeaVPN',
    message: 'Состояние временно недоступно. Это не означает, что подписка закончилась.',
    actionLabel: 'Открыть настройки роутера', actionUrl: 'http://192.168.40.1/teavpn/' }));
  await expect(page.getByRole('heading', { name: 'Проверяем доступ к TeaVPN' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Продлить подписку', exact: true })).toHaveCount(0);
  await expect(page.getByText('Это не означает, что подписка закончилась.', { exact: false })).toBeVisible();
});

test('public copy is text and unexpected action URLs cannot navigate', async ({ page }) => {
  await serve(page, () => ({ ...baseline, title: '<img src=x onerror=alert(1)>',
    message: '<script>alert(1)</script>', actionUrl: 'https://vpntea.store.evil.test/steal' }));
  await expect(page.getByRole('heading', { name: '<img src=x onerror=alert(1)>' })).toBeVisible();
  await expect(page.locator('img')).toHaveCount(0);
  await expect(page.locator('#action')).toBeHidden();
  await expect(page.locator('#action')).not.toHaveAttribute('href');
});

test('manual refresh shows recovered paid access', async ({ page }) => {
  let current = { ...baseline };
  await serve(page, () => current);
  await expect(page.getByRole('heading', { name: baseline.title })).toBeVisible();
  current = { ...baseline, required: false, reason: 'ready', title: 'TeaVPN подключён',
    message: 'Доступ через VPN подтверждён.', actionLabel: 'Открыть TeaVPN' };
  await page.getByRole('button', { name: 'Проверить ещё раз' }).click();
  await expect(page.getByRole('heading', { name: 'TeaVPN подключён' })).toBeVisible();
  await expect(page.getByRole('status')).toHaveText('Доступ восстановлен. Можно вернуться к сайтам.');
});

test('missing snapshot retains honest local-only unavailable view', async ({ page }) => {
  await page.route(`${origin}/**`, route => route.request().url().endsWith('/status')
    ? route.fulfill({ status: 503, json: { error: { message: 'Состояние пока недоступно' } } })
    : route.fulfill({ contentType: 'text/html', body: html }));
  await page.goto(`${origin}/`);
  await expect(page.getByRole('heading', { name: 'Состояние TeaVPN пока недоступно' })).toBeVisible();
  await expect(page.locator('#action')).toBeHidden();
  await expect(page.getByRole('status')).toHaveText('Повторим проверку автоматически.');
});

test('intercepted private IP uses canonical redirect when status rejects foreign Host', async ({ page }) => {
  const foreignOrigin = 'http://192.168.99.1:2080';
  await page.route(`${foreignOrigin}/**`, route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/cgi-bin/teavpn-portal/status') return route.fulfill({ status: 403, json: { error: { message: 'Forbidden' } } });
    if (path === '/cgi-bin/teavpn-captive-redirect') return route.fulfill({ contentType: 'text/plain', body: 'Native canonical redirect invoked' });
    return route.fulfill({ contentType: 'text/html', body: html });
  });
  await page.goto(`${foreignOrigin}/index.html`);
  await expect(page).toHaveURL(`${foreignOrigin}/cgi-bin/teavpn-captive-redirect`);
  await expect(page.getByText('Native canonical redirect invoked')).toBeVisible();
});
