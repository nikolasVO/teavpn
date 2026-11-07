// Read-only regression for a paused frame during adaptive ASCII density changes.
// The GPU readback delay is injected into this browser context only.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium, webkit } = require('../../desktop/node_modules/playwright');

const origin = process.env.TEAVPN_VISUAL_URL || 'http://127.0.0.1:3185';
const output = path.resolve(__dirname, '../screenshots/ux-polish/density-verification.json');
const report = { checks: [], errors: [], browsers: {} };
const check = (label, condition) => { assert.ok(condition, label); report.checks.push(label); };

async function sample(canvas) {
  return canvas.evaluate(element => {
    const pixels = element.getContext('2d').getImageData(0, 0, element.width, element.height).data;
    let painted = false;
    for (let index = 3; index < pixels.length; index += 4) {
      if (pixels[index] > 0) { painted = true; break; }
    }
    return {
      frame: Number(element.dataset.frame),
      quality: Number(element.dataset.quality),
      renderMs: Number(element.dataset.renderMs),
      width: element.width,
      height: element.height,
      painted,
    };
  });
}

async function run(name, engine) {
  const browser = await engine.launch({ headless: true, ...(name === 'chrome' ? { channel: 'chrome', args: ['--enable-unsafe-swiftshader'] } : {}) });
  const result = report.browsers[name] = { version: browser.version(), framesChecked: 0, readbackDelayMs: 26 };
  try {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true, reducedMotion: 'reduce' });
    await context.route('**/api/**', route => {
      if (route.request().method() !== 'GET') {
        report.errors.push(`${name}: unexpected API write`);
        return route.abort();
      }
      return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
    });
    await context.addInitScript(delay => {
      window.__densityQA = { contexts: new Set() };
      const getContext = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (kind, ...args) {
        const context = getContext.call(this, kind, ...args);
        if (context && kind.includes('webgl')) window.__densityQA.contexts.add(this);
        return context;
      };
      const readPixels = WebGL2RenderingContext.prototype.readPixels;
      WebGL2RenderingContext.prototype.readPixels = function (...args) {
        const start = performance.now();
        while (performance.now() - start < delay) { /* Simulate a slow GPU readback. */ }
        return readPixels.apply(this, args);
      };
    }, result.readbackDelayMs);
    const page = await context.newPage();
    page.on('pageerror', error => report.errors.push(`${name}: ${error.message}`));
    await page.goto(origin, { waitUntil: 'domcontentloaded' });
    await page.evaluate(() => document.fonts.ready);
    const canvas = page.locator('canvas.is-ready').first();
    await canvas.waitFor();
    await canvas.focus();
    await page.waitForTimeout(100);
    result.initial = await sample(canvas);
    check(`${name}: initial reduced-motion model is painted`, result.initial.painted && result.initial.quality === 1);

    for (let index = 0; index < 110; index++) {
      const previous = await canvas.getAttribute('data-frame');
      await page.keyboard.press('ArrowRight');
      await page.waitForFunction(previous => document.querySelector('canvas.is-ready')?.dataset.frame !== previous, previous, { timeout: 5000 });
      const state = await sample(canvas);
      assert.ok(state.painted, `${name}: adaptive frame ${state.frame} must retain visible glyphs (quality ${state.quality})`);
      result.framesChecked++;
      result.final = state;
    }
    check(`${name}: every requested frame retains visible glyphs`, result.framesChecked === 110);
    check(`${name}: sustained slow frames reduce glyph density`, result.final.quality < result.initial.quality && result.final.quality >= .64);
    await page.waitForTimeout(250);
    const settled = await sample(canvas);
    check(`${name}: final reduced-motion frame stays painted without a redraw`, settled.painted && settled.frame === result.final.frame);
    check(`${name}: density change reuses the WebGL context`, await page.evaluate(() => window.__densityQA.contexts.size) === 1);
    check(`${name}: density adjustment retains live ASCII rendering`, await page.getByTestId('ascii-router').getAttribute('data-renderer') === 'webgl-ascii');
  } finally {
    await browser.close();
  }
}

(async () => {
  await fs.mkdir(path.dirname(output), { recursive: true });
  try {
    await run('chrome', chromium);
    await run('webkit', webkit);
    check('No runtime errors or live API writes', report.errors.length === 0);
  } finally {
    await fs.writeFile(output, JSON.stringify(report, null, 2) + '\n');
  }
  console.log(JSON.stringify(report, null, 2));
})().catch(error => { console.error(error); process.exitCode = 1; });
