// Public UI fixtures only. Real download integrity is verified during publication.
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { chromium, webkit } = require('../../desktop/node_modules/playwright');
const releases = require('../src/config/app-releases.json');
const root = path.resolve(__dirname, '../build');
const output = path.resolve(__dirname, '../screenshots/apps');
const catalog = JSON.parse(execFileSync(path.resolve(__dirname, '../../.venv/bin/python'), ['-c', 'import json;from services.commerce import catalog;print(json.dumps(catalog()))'], { env: { ...process.env, PYTHONPATH: path.resolve(__dirname, '../../production/api') } }));
const types = { '.html': 'text/html', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.json': 'application/json', '.woff2': 'font/woff2', '.png': 'image/png' };
const server = http.createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://localhost');
    if (url.pathname.startsWith('/api/')) {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(url.pathname === '/api/commerce/catalog' ? catalog : url.pathname === '/api/plans' ? [] : {})); return;
    }
    let file = path.resolve(root, '.' + decodeURIComponent(url.pathname));
    if (file !== root && !file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
    if (!(await fs.stat(file).catch(() => null))?.isFile()) file = path.join(root, 'index.html');
    res.writeHead(200, { 'Content-Type': types[path.extname(file)] || 'application/octet-stream' });
    res.end(await fs.readFile(file));
  } catch { res.writeHead(500).end(); }
});
let checks = 0;
function check(value, message) { assert.ok(value, message); checks++; }
const report = { screenshots: [], errors: [] };
async function noOverflow(page) {
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'No horizontal page overflow');
  check(await page.locator('.terminal-header-inner').evaluate(el => {
    const children = [...el.children].filter(el => getComputedStyle(el).display !== 'none');
    return children.every((el, index) => !index || children[index - 1].getBoundingClientRect().right <= el.getBoundingClientRect().left + 1);
  }), 'Header items do not overlap');
}
async function shot(page, name) {
  await page.screenshot({ path: path.join(output, name + '.png'), fullPage: true });
  report.screenshots.push(name + '.png');
}
(async () => {
  await fs.mkdir(output, { recursive: true });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  for (const [name, engine] of [['chrome', chromium], ['webkit', webkit]]) {
    const browser = await engine.launch({ headless: true, ...(name === 'chrome' ? { channel: 'chrome' } : {}) });
    try {
      for (const width of [320, 390, 1024, 1190, 1440]) for (const theme of ['dark', 'light']) {
        const context = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: 'reduce' });
        await context.addInitScript(theme => localStorage.setItem('vpnbrand:theme', theme), theme);
        const page = await context.newPage();
        page.on('pageerror', error => report.errors.push(String(error)));
        await page.goto(origin + '/apps');
        await page.locator('#apps-title').waitFor();
        check(await page.locator('.app-platform').count() === 8, 'All eight app platform choices are visible');
        check(await page.getByTestId('app-platform-router').count() === 0, 'No firmware download card for preflashed routers');
        check((await page.locator('.apps-router-callout').innerText()).includes('уже перепрошитым'), 'Ready-to-use router offer is clear');
        await noOverflow(page);
        check((await page.title()).includes('Приложения'), 'Catalog has SEO title');
        check((await page.locator('#ios').innerText()).includes('готовится') && await page.locator('#ios a[download]').count() === 0, 'iOS never offers a fake IPA');
        check((await page.locator('#windows').innerText()).includes('не создаёт VPN'), 'Desktop demo limitation is visible');
        for (const [id, key] of [['android', 'android'], ['windows', 'windows'], ['macos', 'macArm'], ['linux', 'linux'], ['android-tv', 'androidTv'], ['smart-tv', 'webos']]) {
          check(await page.getByTestId('download-' + id).getAttribute('href') === releases.baseUrl + releases.artifacts[key].file, 'Download maps to exact artifact: ' + id);
        }
        if (name === 'chrome' && [390, 1440].includes(width)) await shot(page, 'catalog-' + width + '-' + theme);
        await page.getByTestId('apps-filter-mobile').click();
        check(await page.locator('.app-platform').count() === 2, 'Mobile filter');
        await page.getByTestId('apps-filter-desktop').focus();
        await page.keyboard.press('Enter');
        check(await page.locator('.app-platform').count() === 3, 'Keyboard-accessible desktop filter');
        await page.getByRole('radio', { name: 'Apple Silicon', exact: true }).focus();
        await page.keyboard.press('ArrowRight');
        check(await page.getByRole('radio', { name: 'Intel', exact: true }).isChecked(), 'Mac processor is keyboard accessible');
        check(await page.getByTestId('download-macos').getAttribute('href') === releases.baseUrl + releases.artifacts.macIntel.file, 'Mac Intel has its own download');
        check((await page.locator('#macos .app-release-meta').innerText()).includes((releases.artifacts.macIntel.bytes / 1048576).toLocaleString('ru-RU', { maximumFractionDigits: 1 })), 'Mac size follows the selected processor');
        await page.locator('.app-build-option').filter({ hasText: 'Apple Silicon' }).click();
        check(await page.getByTestId('download-macos').getAttribute('href') === releases.baseUrl + releases.artifacts.macArm.file, 'Mac Apple Silicon can be reselected by tapping its tile');
        await page.getByTestId('apps-filter-home').click();
        check(await page.locator('.app-platform').count() === 3, 'TV filter');
        await page.getByTestId('apps-filter-all').click();
        check(await page.locator('.app-platform').count() === 8, 'All platforms restored');
        await noOverflow(page);
        if (width === 390 && theme === 'dark') {
          await page.getByTestId('mobile-menu-button').click();
          await page.getByTestId('mobile-nav-apps').click();
          check(await page.getByTestId('mobile-menu').count() === 0, 'Mobile app navigation closes menu');
          await page.goto(origin + '/');
          const section = page.locator('[aria-labelledby=platforms-heading]');
          await section.scrollIntoViewIfNeeded();
          await noOverflow(page);
          check(await section.locator('p').evaluateAll(items => items.every(el => el.scrollWidth <= el.clientWidth + 1)), 'Home copy fits its column');
          check(await section.locator('h2').innerText().then(t => t.includes('На ваших устройствах')), 'Landing platform message');
          if (name === 'chrome') await section.screenshot({ path: path.join(output, 'home-platforms-mobile.png') });
          await section.locator('a[href="/apps#macos"]').click();
          await page.locator('#macos').waitFor();
          await page.waitForTimeout(200);
          check(await page.locator('#macos').evaluate(el => { const top = el.getBoundingClientRect().top; return top >= 0 && top < 180; }), 'Home platform link scrolls to matching platform');
        }
        if (width === 1440 && name === 'chrome') {
          await page.goto(origin + '/');
          const section = page.locator('[aria-labelledby=platforms-heading]');
          await section.scrollIntoViewIfNeeded();
          await section.screenshot({ path: path.join(output, 'home-platforms-' + theme + '.png') });
          await page.getByTestId('home-apps-cta').click();
          check(new URL(page.url()).pathname === '/apps', 'Homepage CTA opens catalog');
        }
        await context.close();
      }
    } finally { await browser.close(); }
  }
  check(report.errors.length === 0, 'No runtime exceptions');
})().then(() => console.log(JSON.stringify({ checks, ...report }))).catch(error => { console.error(error); process.exitCode = 1; }).finally(async () => {
  await fs.writeFile(path.join(output, 'verification.json'), JSON.stringify({ checks, ...report }, null, 2) + '\n');
  server.close();
});
