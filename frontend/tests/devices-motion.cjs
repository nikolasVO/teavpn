// Browser-level checks for the decorative 3D scene, including its no-WebGL fallback.
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('../../desktop/node_modules/playwright');
const root = path.resolve(__dirname, '../build');
const output = path.resolve(__dirname, '../screenshots/apps');
const types = { '.html': 'text/html', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.json': 'application/json', '.woff2': 'font/woff2', '.png': 'image/png' };
const server = http.createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://localhost');
    if (url.pathname.startsWith('/api/')) { res.writeHead(200, { 'Content-Type': 'application/json' }).end('{}'); return; }
    let file = path.resolve(root, '.' + decodeURIComponent(url.pathname));
    if (!file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
    if (!(await fs.stat(file).catch(() => null))?.isFile()) file = path.join(root, 'index.html');
    res.writeHead(200, { 'Content-Type': types[path.extname(file)] || 'application/octet-stream' }).end(await fs.readFile(file));
  } catch { res.writeHead(500).end(); }
});
let checks = 0;
const errors = [];
const check = (value, message) => { assert.ok(value, message); checks++; };
(async () => {
  await fs.mkdir(output, { recursive: true });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = process.env.APPS_TEST_ORIGIN || 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 950 }, deviceScaleFactor: 2 });
    await context.addInitScript(() => {
      localStorage.setItem('vpnbrand:theme', 'dark');
      const original = HTMLCanvasElement.prototype.getContext;
      window.__contexts = [];
      HTMLCanvasElement.prototype.getContext = function (...args) {
        const result = original.apply(this, args);
        if (args[0] === 'webgl2' && result) window.__contexts.push(result);
        return result;
      };
    });
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(String(error)));
    await page.goto(origin + '/apps');
    const surface = page.locator('.device-scene-canvas');
    await page.waitForSelector('.device-constellation[data-ready=true]');
    await page.evaluate(() => document.fonts.ready);
    const before = await surface.evaluate(el => ({ frame: Number(el.dataset.frame), image: el.toDataURL() }));
    await page.waitForTimeout(1400);
    check(await surface.evaluate((el, before) => Number(el.dataset.frame) > before.frame + 5 && el.toDataURL() !== before.image, before), '3D scene visibly animates without interaction');
    check(await page.locator('.device-constellation').evaluate(el => getComputedStyle(el).pointerEvents === 'none' && !el.querySelector('button, a, input, [tabindex]')), 'Scene has no pointer controls or keyboard focus targets');
    await page.locator('.apps-hero').screenshot({ path: path.join(output, 'devices-3d-desktop-dark.png') });
    await page.evaluate(() => window.scrollTo({ top: document.body.scrollHeight, behavior: 'instant' }));
    await page.waitForFunction(() => document.querySelector('.device-scene-canvas').dataset.motion === 'paused');
    const paused = await surface.getAttribute('data-frame');
    await page.waitForTimeout(350);
    check(await surface.getAttribute('data-frame') === paused, 'Offscreen scene stops drawing');
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
    await page.waitForFunction(frame => Number(document.querySelector('.device-scene-canvas').dataset.frame) > Number(frame), paused);
    check(true, 'Scene resumes when visible');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.waitForFunction(() => document.querySelector('.device-scene-canvas').dataset.motion === 'reduced');
    await page.waitForTimeout(150);
    const still = await surface.evaluate(el => el.toDataURL());
    await page.waitForTimeout(400);
    check(await surface.evaluate((el, still) => el.toDataURL() === still, still), 'Reduced-motion preference keeps a still 3D illustration');
    const reducedFrame = await surface.getAttribute('data-frame');
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await page.waitForFunction(frame => Number(document.querySelector('.device-scene-canvas').dataset.frame) > Number(frame), reducedFrame);
    check(true, 'Animation resumes when reduced motion is turned off');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.waitForFunction(() => document.querySelector('.device-scene-canvas').dataset.motion === 'reduced');
    const darkImage = await surface.evaluate(el => el.toDataURL());
    await page.evaluate(() => { document.documentElement.classList.remove('dark'); document.documentElement.style.colorScheme = 'light'; });
    await page.waitForTimeout(150);
    check(await surface.evaluate((el, still) => el.toDataURL() !== still, darkImage), 'Paused 3D scene redraws in the new theme');
    await page.locator('.apps-hero').screenshot({ path: path.join(output, 'devices-3d-desktop-light.png') });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(250);
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Mobile scene does not overflow');
    check(await surface.evaluate(el => el.width >= el.getBoundingClientRect().width * 1.9), 'Mobile canvas retains Retina resolution');
    await page.locator('.apps-hero').screenshot({ path: path.join(output, 'devices-3d-mobile-light.png') });
    await page.evaluate(() => { document.documentElement.classList.add('dark'); document.documentElement.style.colorScheme = 'dark'; });
    await page.waitForTimeout(150);
    await page.locator('.apps-hero').screenshot({ path: path.join(output, 'devices-3d-mobile-dark.png') });
    await page.locator('#macos').scrollIntoViewIfNeeded();
    await page.locator('#macos').screenshot({ path: path.join(output, 'mac-processor-mobile.png') });
    await page.evaluate(() => { window.__oldSurface = document.querySelector('.device-scene-canvas'); });
    await page.locator('.apps-help a').click();
    await page.waitForTimeout(200);
    check(await page.evaluate(() => window.__contexts.length > 0 && window.__contexts.every(gl => gl.isContextLost())), 'Leaving the page releases WebGL contexts');
    const retired = await page.evaluate(() => window.__oldSurface.dataset.frame);
    await page.waitForTimeout(250);
    check(await page.evaluate(frame => window.__oldSurface.dataset.frame === frame, retired), 'No animation survives unmount');
    await context.close();
    const fallback = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await fallback.addInitScript(() => {
      const original = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (...args) { return args[0] === 'webgl2' ? null : original.apply(this, args); };
    });
    const fallbackPage = await fallback.newPage();
    fallbackPage.on('pageerror', error => errors.push(String(error)));
    await fallbackPage.goto(origin + '/apps');
    await fallbackPage.waitForFunction(() => document.querySelector('.device-scene-canvas')?.dataset.motion === 'fallback');
    check(await fallbackPage.locator('.device-sketch').isVisible(), 'Unsupported WebGL leaves a complete SVG illustration');
    check(await fallbackPage.getByTestId('download-android').getAttribute('href').then(href => href.endsWith('.apk')), 'Downloads remain usable without WebGL');
    await fallback.close();
    check(errors.length === 0, 'No runtime exceptions');
    const report = { origin, checks, errors, result: 'passed' };
    await fs.writeFile(path.join(output, process.env.APPS_TEST_ORIGIN ? 'devices-live-verification.json' : 'devices-motion-verification.json'), JSON.stringify(report, null, 2) + '\n');
    console.log(JSON.stringify(report));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => server.close());
