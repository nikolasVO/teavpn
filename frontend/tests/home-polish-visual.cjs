// Public UI only. API fixtures are read-only; no orders, messages or VPN actions.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium, webkit} = require('../../desktop/node_modules/playwright');
const origin = process.env.TEAVPN_VISUAL_URL || 'http://127.0.0.1:3185';
const output = path.resolve(__dirname, '../screenshots/ux-polish');
const report = {checks: [], errors: [], measurements: [], browsers: {}};
const plans = [30,90,365].map((days,i)=>({id:`fixture-max-${days}`,name:'MAX',category:'standard',duration_days:days,price:[2990,7490,24990][i],currency:'KZT',devices_included:i+1,active:true,features:[]}));
const check = (name, value) => {assert.ok(value,name);report.checks.push(name);};
async function setup(context, mode='normal') {
  let retry = false;
  await context.route('**/api/**',route=>{
    if(route.request().method()!=='GET') {report.errors.push('Unexpected API write');return route.abort();}
    if(new URL(route.request().url()).pathname==='/api/plans') {
      if(mode==='error'&&!retry) {retry=true;return route.fulfill({status:503,body:'{}'});}
      return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(mode==='empty'?[]:plans)});
    }
    return route.fulfill({status:200,contentType:'application/json',body:'[]'});
  });
  await context.addInitScript(()=>{
    window.__polish = {contexts:[],lost:0};
    const get=HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext=function(type,...args){const ctx=get.call(this,type,...args);if(ctx&&type.includes('webgl')){window.__polish.contexts.push(this);this.addEventListener('webglcontextlost',()=>window.__polish.lost++);}return ctx;};
  });
}
async function go(page,route='/') {await page.goto(origin+route,{waitUntil:'domcontentloaded'});await page.evaluate(()=>document.fonts.ready);await page.evaluate(()=>document.documentElement.style.scrollBehavior='auto');}
async function ready(page) {await page.locator('canvas.is-ready').first().waitFor();await page.waitForTimeout(600);}
async function shot(page,name) {await page.screenshot({path:path.join(output,`${name}.png`)});}
async function top(page) {await page.evaluate(()=>window.scrollTo(0,0));await page.waitForTimeout(100);}
async function noOverflow(page,label) {check(label,await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));}
async function measure(page,name) {return page.evaluate(browser=>({browser,width:window.innerWidth,height:window.innerHeight,ctaY:Math.round(document.querySelector('[data-testid=hero-vpn-cta]').getBoundingClientRect().top+window.scrollY),pageHeight:document.body.scrollHeight,sections:[...document.querySelectorAll('main section,.terminal-footer')].map(el=>({id:el.getAttribute('aria-labelledby')||'footer',height:Math.round(el.getBoundingClientRect().height)}))}),name);}
async function run(name,engine) {
  const browser=await engine.launch({headless:true,...(name==='chrome'?{channel:'chrome',args:['--enable-unsafe-swiftshader']}:{})});report.browsers[name]=browser.version();
  try {
    for(const width of [320,375,390,430,768,1024,1440,1920]) {
      const context=await browser.newContext({viewport:{width,height:width<768?844:1000},deviceScaleFactor:width<768?3:1,isMobile:width<768,hasTouch:width<768});await setup(context);
      const p=await context.newPage();p.on('pageerror',e=>report.errors.push(name+': '+e.message));await go(p);await ready(p);
      await p.getByRole('button',{name:'Остановить вращение'}).first().click();await p.getByRole('button',{name:'Сбросить положение роутера'}).first().click();await p.waitForTimeout(100);await top(p);
      await noOverflow(p,`${name}: ${width}px no horizontal overflow`);report.measurements.push(await measure(p,name));
      if(width<768) {
        check(`${name}: ${width}px hero CTA visible above fold`,await p.getByTestId('hero-vpn-cta').evaluate(el=>el.getBoundingClientRect().bottom<=window.innerHeight));
        check(`${name}: ${width}px primary touch targets >=44px`,await p.evaluate(()=>[...document.querySelectorAll('.terminal-hero button,.terminal-hero-actions a,.terminal-mobile-trigger,.home-subscriptions button,.home-offer-action,.terminal-phone button,.terminal-phone select,.terminal-footer a')].filter(e=>e.getClientRects().length).every(e=>{const b=e.getBoundingClientRect();return b.height>=44&&b.width>=44;})));
      }
      if(width===390) {
        if(name==='chrome')await shot(p,'after-hero-390');
        check(`${name}: Retina uses native DPR3 glyph canvas`,Number(await p.locator('canvas').first().getAttribute('data-pixel-ratio'))===3);
        await p.getByTestId('mobile-menu-button').click();await p.getByTestId('mobile-nav-home').click();check(`${name}: current-route menu closes`,await p.getByTestId('mobile-menu').count()===0);
        await p.getByTestId('mobile-menu-button').click();await p.getByTestId('mobile-nav-help').focus();await p.keyboard.press('Escape');check(`${name}: Escape restores menu trigger focus`,await p.getByTestId('mobile-menu-button').evaluate(el=>el===document.activeElement));
        await p.getByTestId('home-subscription-duration-3').click();
        check(`${name}: MAX exact catalog total/currency/devices`,(await p.getByTestId('home-subscription-max-price').innerText()).replace(/\s/g,'').includes('7490,00KZT') || (await p.getByTestId('home-subscription-max-price').innerText()).replace(/\s/g,'').includes('7490KZT'));
        check(`${name}: confirmed device count updates`,(await p.getByTestId('home-subscription-max-devices').innerText()).includes('2'));
        check(`${name}: exact checkout identifier/period`,await p.getByTestId('home-subscription-max-buy').getAttribute('href')==='/checkout?tariff=fixture-max-90&period=3');
        check(`${name}: missing six-month and ULTRA offers aren't fabricated`,await p.getByTestId('home-subscription-duration-6').count()===0&&await p.getByTestId('home-subscription-ultra-buy').count()===0&&await p.getByTestId('home-subscription-ultra-catalog').getAttribute('href')==='/tariffs?plan=ultra');
        const preview=p.getByTestId('app-preview'),power=p.getByTestId('app-preview-connect');await power.click();check(`${name}: connecting state blocks repeated activation`,await preview.getAttribute('data-connection-state')==='connecting'&&await power.isDisabled());
        await p.waitForFunction(()=>document.querySelector('[data-testid=app-preview]').dataset.connectionState==='connected');
        check(`${name}: connected demo status`,(await preview.locator('.terminal-phone-status').innerText()).includes('Подключено'));
        if(name==='chrome'){await preview.screenshot({path:path.join(output,'mobile-demo-connected.png')});}
        await power.click();check(`${name}: disconnecting state`,await preview.getAttribute('data-connection-state')==='disconnecting');await p.waitForFunction(()=>document.querySelector('[data-testid=app-preview]').dataset.connectionState==='disconnected');
        await preview.locator('select').selectOption('Германия');await p.getByRole('button',{name:'Настройки макета'}).click();check(`${name}: demo settings/countries retained`,(await p.locator('#app-preview-settings').innerText()).includes('Германия')&&await preview.locator('option').count()===2);
        await p.getByRole('button',{name:'Настройки макета'}).click();
        await p.emulateMedia({reducedMotion:'reduce'});await power.click();await p.waitForFunction(()=>document.querySelector('[data-testid=app-preview]').dataset.connectionState==='connected');check(`${name}: reduced-motion ring is static`,await p.locator('.terminal-power-ring').evaluate(el=>getComputedStyle(el).animationName)==='none');await p.emulateMedia({reducedMotion:'no-preference'});
        for(let i=0;i<6;i++){const faq=p.getByTestId(`home-faq-${i}`);await faq.locator('summary').click();check(`${name}: FAQ ${i+1} opens`,await faq.getAttribute('open')!==null);await faq.locator('summary').click();}
        const legalLinks=await p.locator('footer a[href^="/legal/"]').evaluateAll(links=>links.map(link=>link.getAttribute('href')));
        check(`${name}: legal and contact links retained`,['/legal/company','/legal/terms','/legal/privacy','/legal/refund'].every(href=>legalLinks.includes(href))&&await p.locator('footer a[href^="https://t.me/"]').count()===2);
        if(name==='chrome')for(const section of ['directions','speed','app','steps','faq']) {const el=p.locator(`section[aria-labelledby="${section}-heading"]`);await el.scrollIntoViewIfNeeded();await p.waitForTimeout(450);await el.screenshot({path:path.join(output,`mobile-${section}.png`)});}
        await top(p);const contexts=await p.evaluate(()=>window.__polish.contexts.length);const orientationFrame=Number(await p.locator('canvas').first().getAttribute('data-frame'));await p.setViewportSize({width:844,height:390});await p.locator('canvas').first().scrollIntoViewIfNeeded();await p.waitForFunction(before=>{const c=document.querySelector('canvas.is-ready');return c&&Number(c.dataset.frame)>before&&c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3&&v>0);},orientationFrame,{timeout:5000});await noOverflow(p,`${name}: landscape has no overflow`);check(`${name}: orientation reuses WebGL context`,await p.evaluate(()=>window.__polish.contexts.length)===contexts);
        check(`${name}: orientation still draws model`,await p.locator('canvas').first().evaluate(c=>c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3&&v>0)));
        await p.setViewportSize({width:390,height:650});await top(p);await p.waitForTimeout(200);if(name==='chrome')await shot(p,'after-hero-short-390');
        check(`${name}: short viewport preserves scene size`,(await p.locator('.ascii-router__viewport').first().boundingBox()).height>=230);
        check(`${name}: Safari viewport-fit and safe-area rule`,await p.locator('meta[name=viewport]').getAttribute('content').then(s=>s.includes('viewport-fit=cover')));
        if(name==='chrome') {const c=await p.locator('canvas').first().boundingBox(),cdp=await context.newCDPSession(p);await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:c.x+100,y:c.y+c.height-20}]});for(let n=1;n<=8;n++){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:c.x+100,y:c.y+c.height-20-n*20}]});await p.waitForTimeout(20);}await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await p.waitForTimeout(200);check('chrome: vertical gesture over model scrolls page',await p.evaluate(()=>window.scrollY>40));}
        await top(p);await p.getByTestId('hero-model-max').click();await p.evaluate(()=>window.__polish.contexts[0].dispatchEvent(new Event('webglcontextlost',{cancelable:true})));await p.getByText('ASCII / STATIC').waitFor();check(`${name}: context loss during switch clears busy state`,await p.getByTestId('ascii-router').getAttribute('data-switching')==='false');
        await p.getByTestId('hero-vpn-cta').click();check(`${name}: subscription CTA route`,new URL(p.url()).pathname==='/tariffs');
        await go(p);await ready(p);const lostBefore=await p.evaluate(()=>window.__polish.lost);await p.getByTestId('hero-router-cta').click();await p.waitForFunction(before=>window.__polish.lost>before,lostBefore);check(`${name}: GPU released on navigation`,true);check(`${name}: router CTA route`,new URL(p.url()).pathname==='/routers');await p.locator('a[href="/routers/ultra"]').first().click();await p.getByTestId('router-order-button').click();await p.waitForURL('**/routers/ultra/order');await p.getByTestId('router-delivery-form').waitFor();check(`${name}: original router purchase path`,new URL(p.url()).pathname==='/routers/ultra/order'&&await p.getByTestId('router-delivery-form').isVisible());
      }
      if(width===1440&&name==='chrome')await shot(p,'after-hero-1440');
      await context.close();
    }
    for(const mode of ['empty','error']) {
      const context=await browser.newContext({viewport:{width:390,height:844}});await setup(context,mode);const p=await context.newPage();await go(p);
      if(mode==='error'){await p.getByTestId('home-subscriptions-retry').click();await p.getByTestId('home-subscription-max-buy').waitFor();check(`${name}: catalog request retry restores offers`,true);}
      else {await p.getByTestId('home-subscription-max-catalog').waitFor();check(`${name}: empty catalog never sells a fabricated offer`,await p.getByTestId('home-subscription-max-buy').count()===0);}
      await context.close();
    }
    for(const width of [320,390,1440]) {
      const context=await browser.newContext({viewport:{width,height:844}});await setup(context);
      let release;const delayed=new Promise(resolve=>{release=resolve;});
      await context.route('**/api/plans',async route=>{await delayed;await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(plans)});});
      try {
        const p=await context.newPage();await go(p);
        const position=()=>p.locator('[aria-labelledby="app-heading"]').evaluate(el=>el.getBoundingClientRect().top+window.scrollY);
        const before=await position();release();await p.getByTestId('home-subscription-max-buy').waitFor();
        check(`${name}: ${width}px delayed catalog preserves following section position`,Math.abs(await position()-before)<1);
      } finally {release();await context.close();}
    }
  } finally {await browser.close();}
}
(async()=>{await fs.mkdir(output,{recursive:true});try{await run('chrome',chromium);await run('webkit',webkit);check('No runtime errors/API writes',report.errors.length===0);}finally{await fs.writeFile(path.join(output,'verification.json'),JSON.stringify(report,null,2)+'\n');}console.log(JSON.stringify({checks:report.checks.length,errors:report.errors,browsers:report.browsers,measurements:report.measurements},null,2));})().catch(e=>{console.error(e);process.exitCode=1;});
