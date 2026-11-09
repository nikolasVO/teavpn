import { _electron as electron } from 'playwright';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
const executablePath = process.argv[2];
if (!executablePath) throw new Error('Usage: node scripts/test-package.mjs <packaged executable path>');
const profile = await fs.mkdtemp(path.join(os.tmpdir(), 'tea-packaged-smoke-'));
const env = { ...process.env, TEA_PROFILE_DIR: profile };
delete env.ELECTRON_RUN_AS_NODE;
let app;
try {
  app = await electron.launch({ executablePath: path.resolve(executablePath), args: [], env });
  const page = await app.firstWindow();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.getByTestId('welcome.demo').click();
  await page.getByTestId('connection.power').click();
  await page.getByTestId('permission.accept').click();
  await page.getByTestId('connection.status').filter({ hasText: 'Демо включено' }).waitFor();
  await page.getByTestId('connection.power').click();
  await page.getByTestId('connection.status').filter({ hasText: 'Не подключено' }).waitFor();
  const info = await page.evaluate(() => window.teaDesktop.getInfo());
  assert.equal(info.isPackaged, true);
  assert.equal(info.platform, process.platform);
  assert.equal(info.arch, process.arch);
  assert.deepEqual(errors, []);
  await fs.mkdir('docs/screenshots', { recursive: true });
  await page.screenshot({ animations: 'disabled', path: `docs/screenshots/packaged-${info.platform}-${info.arch}.png` });
  await fs.writeFile('docs/packaged-smoke.json', JSON.stringify({ ...info, result: 'passed', connectionAndDisconnect: true, rendererErrors: errors }, null, 2) + '\n');
  console.log('Packaged app smoke PASS:', info);
} finally {
  if (app) {
    const closed = app.waitForEvent('close');
    await app.evaluate(({ app }) => { setTimeout(() => app.quit(), 0); });
    await closed;
  }
  await fs.rm(profile, { recursive: true, force: true });
}
