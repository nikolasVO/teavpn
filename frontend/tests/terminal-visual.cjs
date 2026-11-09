// Local browser QA against the built app, using explicit preview data only.
// Run from frontend: node tests/terminal-visual.cjs
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium, expect } = require('../../routers/console/node_modules/@playwright/test');

const root = path.resolve(__dirname, '../build');
const output = path.resolve(__dirname, '../screenshots/ascii-terminal');
const types = { '.html':'text/html', '.js':'application/javascript', '.css':'text/css', '.svg':'image/svg+xml', '.png':'image/png', '.json':'application/json', '.woff2':'font/woff2', '.ico':'image/x-icon' };
const server = http.createServer(async (request, response) => {
  try {
    const pathname = decodeURIComponent(new URL(request.url, 'http://localhost').pathname);
    let file = path.resolve(root, '.' + pathname);
    if (file !== root && !file.startsWith(root + path.sep)) { response.writeHead(403).end(); return; }
    const stat = await fs.stat(file).catch(() => null);
    if (!stat?.isFile()) file = path.join(root, 'index.html');
    response.writeHead(200, { 'Content-Type': `${types[path.extname(file)] || 'application/octet-stream'}; charset=utf-8`, 'Cache-Control':'no-store' });
    response.end(await fs.readFile(file));
  } catch { response.writeHead(500).end(); }
});

async function main() {
  await fs.mkdir(output, { recursive:true });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ channel:'chrome', headless:true });
  const findings = [], errors = [];
  try {
    for (const theme of process.env.TEAVPN_VISUAL_NATIVE_ONLY ? [] : ['dark','light']) {
      const context = await browser.newContext({ viewport:{ width:1440,height:1000 }, reducedMotion:'reduce', colorScheme:theme });
      await context.addInitScript(({theme}) => {
        localStorage.setItem('vpnbrand:theme', theme);
        localStorage.setItem('teavpn:v2:session:preview', JSON.stringify({
          user:{ id:'demo-user', name:'Демо Пользователь', email:'demo@example.com', isDemo:true },
          token:'demo-local-visual-fixture', method:'email_otp', isDemo:true, label:'Демо-сессия', createdAt:new Date().toISOString(),
        }));
        sessionStorage.setItem('vpnbrand:tg-splash-shown','1');
      }, { theme });
      // No connected accounts or Telegram network are used by these previews.
      await context.route('**/*', async route => {
        if (route.request().url().startsWith(origin)) await route.continue();
        else await route.fulfill({ status:200, contentType:'application/javascript', body:'' });
      });
      const page = await context.newPage();
      page.on('pageerror', error => errors.push(`${theme}: ${error.message}`));
      async function capture(name) {
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth + 1), `${name} must fit its viewport after data load`);
        await page.screenshot({ path:path.join(output, `${name}-${theme}.png`), fullPage:true });
      }
      async function check(route, width, ready) {
        await page.setViewportSize({ width,height:width === 390 ? 844 : 1000 });
        await page.goto(`${origin}${route}${route.includes('?') ? '&' : '?'}preview=1`);
        await page.getByTestId(ready).waitFor({state:'visible'});
        await page.locator('[data-testid="loading-skeleton"]').waitFor({state:'hidden'}).catch(() => {});
        const size = await page.evaluate(() => ({ width:innerWidth, scroll:document.documentElement.scrollWidth }));
        assert.ok(size.scroll <= size.width + 1, `${route} overflows ${width}px: ${size.scroll}`);
        findings.push({ route,width,theme,overflow:false });
      }
      for (const width of [1440,390]) {
        await check('/', width, 'site-header');
        await capture(`site-${width}`);
        await check('/routers', width, 'site-header');
        await page.locator('.catalog-router-card').first().waitFor({state:'visible'});
        await capture(`routers-${width}`);
        await check('/tariffs', width, 'site-header');
        await page.locator('.catalog-plan').first().waitFor({state:'visible'});
        await capture(`tariffs-${width}`);
        await check('/dashboard', width, 'dashboard-user-name');
        await capture(`dashboard-${width}`);
        await check('/tg', width, 'tg-user-name');
        await page.locator('[data-testid="tg-status-orb"] svg').waitFor({state:'visible'});
        const nav = await page.getByTestId('tg-bottom-nav').boundingBox();
        assert.ok(nav && nav.y + nav.height <= (width === 390 ? 844 : 1000) + 1, 'TG navigation must remain visible');
        assert.match(await page.getByTestId('tg-shell').evaluate(el=>getComputedStyle(el).fontFamily),/ui-monospace/);
        const cdp = await context.newCDPSession(page);
        await cdp.send('DOM.enable'); await cdp.send('CSS.enable');
        const {root:documentNode} = await cdp.send('DOM.getDocument');
        const {nodeId} = await cdp.send('DOM.querySelector',{nodeId:documentNode.nodeId,selector:'[data-testid="tg-screen-title"]'});
        const {fonts} = await cdp.send('CSS.getPlatformFontsForNode',{nodeId});
        assert.ok(fonts.length && fonts.every(font=>!/Times/i.test(font.familyName)), 'Cyrillic heading must use a monospace font, without Times fallback');
        await cdp.detach();
        await capture(`telegram-${width}`);
      }
      await page.setViewportSize({ width:390,height:844 });
      await page.goto(`${origin}/tg?preview=1`);
      await page.getByTestId('tg-user-name').waitFor({state:'visible'});
      await page.getByTestId('tg-nav-buy').click();
      await page.getByTestId('tg-buy').waitFor({state:'visible'});
      await capture('telegram-tariffs-390');
      await page.getByTestId('tg-nav-profile').click();
      await page.getByTestId('tg-profile-name').waitFor({state:'visible'});
      await capture('telegram-profile-390');
      await context.close();
    }
    // A native Telegram host may offer blue UI colors. They must not replace
    // TeaVPN's palette; only its dark/light variant and safe insets are used.
    for (const theme of ['dark','light']) {
      const context = await browser.newContext({ viewport:{width:390,height:844}, reducedMotion:'reduce' });
      await context.addInitScript(({theme}) => {
        localStorage.setItem('vpnbrand:theme',theme);
        sessionStorage.setItem('vpnbrand:tg-splash-shown','1');
        const callbacks = new Map();
        const chain = { setText(){return this;}, show(){return this;}, hide(){return this;}, enable(){return this;}, onClick(){return this;}, offClick(){return this;} };
        const app = {
          initData:'local-preview-fixture', initDataUnsafe:{ user:{id:1,first_name:'Демо Telegram'} }, colorScheme:theme,
          themeParams:{ bg_color:'#182536',text_color:'#ffffff',hint_color:'#777777',button_color:'#2298ed',button_text_color:'#ffffff',secondary_bg_color:'#21354f' },
          safeAreaInset:{ top:20,bottom:12,left:0,right:0 },contentSafeAreaInset:{top:4,bottom:0,left:0,right:0},
          ready(){},expand(){},close(){},onEvent(event,cb){if(!callbacks.has(event))callbacks.set(event,new Set());callbacks.get(event).add(cb);},offEvent(event,cb){callbacks.get(event)?.delete(cb);},
          MainButton:{...chain},BackButton:{...chain},HapticFeedback:{impactOccurred(){},notificationOccurred(){}},
        };
        window.Telegram={WebApp:app};
        window.__visualTelegramTheme = value => { app.colorScheme=value;callbacks.get('themeChanged')?.forEach(cb=>cb()); };
      }, {theme});
      await context.route('**/*', route => route.request().url().startsWith(origin) ? route.continue() : route.fulfill({status:200,body:''}));
      const page = await context.newPage();
      page.on('pageerror', error => errors.push(`Telegram ${theme}: ${error.message}`));
      await page.goto(`${origin}/tg?preview=1`);
      await page.getByTestId('tg-user-name').waitFor({state:'visible'});
      assert.equal(await page.getByTestId('tg-shell').getAttribute('data-framed'),'false');
      const expected = theme === 'dark' ? 'rgb(5, 8, 7)' : 'rgb(243, 245, 239)';
      assert.equal(await page.evaluate(()=>getComputedStyle(document.body).backgroundColor),expected);
      const insets = await page.evaluate(() => ({top:getComputedStyle(document.documentElement).getPropertyValue('--tg-safe-top'),bottom:getComputedStyle(document.documentElement).getPropertyValue('--tg-safe-bottom')}));
      assert.equal(insets.top,'24px');assert.equal(insets.bottom,'12px');
      await page.screenshot({path:path.join(output,`telegram-native-390-${theme}.png`),fullPage:true});
      const next = theme === 'dark' ? 'light':'dark';
      await page.evaluate(next=>window.__visualTelegramTheme(next),next);
      try {
        await expect(page.locator('body')).toHaveCSS('background-color',
          next === 'dark' ? 'rgb(5, 8, 7)' : 'rgb(243, 245, 239)', { timeout:5000 });
      } catch (cause) {
        console.error('Native theme state:', await page.evaluate(()=>({
          rootClass:document.documentElement.className, hostScheme:window.Telegram.WebApp.colorScheme,
          bodyBackground:getComputedStyle(document.body).backgroundColor,
          backgroundToken:getComputedStyle(document.documentElement).getPropertyValue('--background'),
          rootStyle:document.documentElement.getAttribute('style'),
        })));
        throw cause;
      }
      await page.getByTestId('tg-nav-buy').click();
      await page.getByTestId('tg-buy').waitFor({state:'visible'});
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth + 1));
      findings.push({route:'/tg',width:390,theme,nativeTelegramFixture:true,palettePreserved:true,safeInsets:insets,themeEvent:true});
      await context.close();
    }
    assert.deepEqual(errors, [], 'No browser runtime errors');
    await fs.writeFile(path.join(output,process.env.TEAVPN_VISUAL_NATIVE_ONLY ? 'verification-native.json' : 'verification.json'), JSON.stringify({ mode:'explicit local preview, no live API', findings, runtimeErrors:errors }, null,2)+'\n');
    console.log(`Verified ${findings.length} site/dashboard/TG viewport and theme combinations; screenshots: ${output}`);
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode=1; }).finally(() => server.close());
