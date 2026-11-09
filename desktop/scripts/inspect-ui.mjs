import { _electron as electron } from 'playwright';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
const profile = await fs.mkdtemp(path.join(os.tmpdir(), 'tea-desktop-inspect-'));
const launchEnv = { ...process.env, TEA_PROFILE_DIR: profile };
delete launchEnv.ELECTRON_RUN_AS_NODE;
let app;
try {
  app = await electron.launch({ args: ['.'], env: launchEnv, timeout: 30000 });
  const page = await app.firstWindow();
  page.on('pageerror', error => console.error('Renderer error:', error.message));
  await page.waitForSelector('button');
  console.log((await page.locator('body').innerText()).slice(0, 3500));
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/welcome-dark.png' });
  await page.getByRole('button', { name: 'Посмотреть демоверсию', exact: true }).click();
  await page.getByRole('heading', { name: 'VPN', exact: true }).waitFor({ timeout: 3000 }).catch(() => {});
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/home-dark.png' });
  await page.getByTestId('nav.servers').click();
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/regions-dark.png' });
  await page.getByTestId('nav.router').click();
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/router-dark.png' });
  await page.getByTestId('nav.settings').click();
  await page.screenshot({ animations: 'disabled', path: 'docs/screenshots/settings-dark.png' });
  console.log('URL:', page.url());
  console.log('Bridge:', await page.evaluate(() => window.teaDesktop.getInfo()));
} finally {
  if (app) {
    const closed = app.waitForEvent('close');
    await app.evaluate(({ app }) => { setTimeout(() => app.quit(), 0); });
    await closed;
  }
  await fs.rm(profile, { recursive: true, force: true });
}
