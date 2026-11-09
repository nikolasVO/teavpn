// Synthetic Google and API fixtures only; no real account confirmation.
const { chromium, webkit } = require('../../desktop/node_modules/playwright');
const assert = require('node:assert/strict'); const fs = require('node:fs/promises'); const path = require('node:path');
const origin = process.env.TEAVPN_VISUAL_URL || 'http://127.0.0.1:3185';
const output = path.resolve(__dirname, '../screenshots/native-google');
const id = 'mga_' + 'g'.repeat(24), nonce = 'n'.repeat(43); let checks = 0;
function check(value) { assert.ok(value); checks++; }
(async () => {
 await fs.mkdir(output, { recursive: true });
 for (const [name, engine] of [['chrome', chromium], ['webkit', webkit]]) {
  const browser = await engine.launch({ headless: true, ...(name === 'chrome' ? { channel: 'chrome' } : {}) });
  try {
   for (const width of [320, 390, 1440]) for (const theme of ['dark', 'light']) {
    const context = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: 'reduce' });
    await context.addInitScript(theme => localStorage.setItem('vpnbrand:theme', theme), theme);
    let confirmations = 0; const runtimeErrors = [];
    await context.route('https://accounts.google.com/gsi/client', route => route.fulfill({ contentType: 'text/javascript', body: `window.google={accounts:{id:{initialize(c){window.googleFixture=c},renderButton(el){const b=document.createElement('button');b.textContent='Продолжить с Google';b.dataset.testid='google-test-button';b.onclick=()=>window.googleFixture.callback({credential:'synthetic-credential-'+ 's'.repeat(100)});el.appendChild(b)},cancel(){}}}};` }));
    await context.route('**/api/**', route => {
     const req = route.request(), url = new URL(req.url()); let response;
     if (url.pathname === '/api/mobile/v1/auth/google/request/' + id) response = { request_id: id, provider: 'google', client_id: '1234-synthetic.apps.googleusercontent.com', nonce, device_name: 'TeaVPN Android', platform: 'android', expires_at: new Date(Date.now()+600000).toISOString(), status: 'pending' };
     else if (url.pathname === '/api/mobile/v1/auth/google/confirm') {
      const data = req.postDataJSON(); check(data.request_id === id && data.user_code === 'ABCD-1234' && data.consent === true);
      check(data.credential.startsWith('synthetic-credential-') && !req.url().includes(data.credential));
      check(!req.headers().authorization); confirmations++; response = { confirmed: true };
     } else throw new Error('Unexpected route: ' + url.pathname);
     return route.fulfill({ contentType: 'application/json', body: JSON.stringify(response), headers: { 'Cache-Control': 'no-store' } });
    });
    const page = await context.newPage(); page.on('pageerror', e => runtimeErrors.push(e.message));
    await page.goto(origin + '/app-login/' + id); await page.getByLabel('Код из приложения TeaVPN').waitFor();
    check(await page.getByRole('button', { name: 'ПРОДОЛЖИТЬ ↗', exact: true }).isDisabled());
    await page.getByLabel('Код из приложения TeaVPN').fill('abcd-1234');
    check(await page.getByRole('button', { name: 'ПРОДОЛЖИТЬ ↗', exact: true }).isDisabled());
    await page.getByRole('checkbox').check();
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (name === 'chrome' && width === 390) await page.screenshot({ path: path.join(output, `consent-${theme}.png`), fullPage: true });
    await page.getByRole('button', { name: 'ПРОДОЛЖИТЬ ↗', exact: true }).click();
    await page.getByTestId('google-test-button').waitFor();
    check(await page.evaluate(() => window.googleFixture.nonce) === nonce);
    await page.getByTestId('google-test-button').click(); await page.getByRole('heading', { name: 'Вход подтверждён' }).waitFor();
    check(confirmations === 1); check(!new URL(page.url()).search && !new URL(page.url()).hash);
    check(!(await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))).includes('synthetic-credential'));
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)); check(runtimeErrors.length === 0);
    await context.close();
   }
  } finally { await browser.close(); }
 }
 await fs.writeFile(path.join(output, 'verification.json'), JSON.stringify({ checks, engines: ['Chrome', 'WebKit'], synthetic: true }, null, 2));
 console.log(JSON.stringify({ passed: checks }));
})().catch(error => { console.error(error); process.exitCode = 1; });
