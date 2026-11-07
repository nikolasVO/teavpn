// Read-only visual regression: existing contracts are fixtures, all API writes blocked.
// TEAVPN_VISUAL_URL defaults to the local dev server; artifacts are public UI only.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium, webkit } = require('../../desktop/node_modules/playwright');
const origin = process.env.TEAVPN_VISUAL_URL || 'http://127.0.0.1:3182';
const output = process.env.TEAVPN_VISUAL_OUTPUT ? path.resolve(process.env.TEAVPN_VISUAL_OUTPUT) : path.resolve(__dirname, '../screenshots/router-3d-v2');
const report = { checks: [], errors: [], browsers: {}, screenshots: [] };
const check = (name, value) => { assert.ok(value, name); report.checks.push(name); };
const plans = [30, 90, 365].map((days, i) => ({ id: `fixture-max-${days}`, name:'MAX', category:'standard', duration_days:days, price:[2990,7490,24990][i], currency:'KZT', devices_included:i+1, active:true, features:[] }));
async function protect(context) {
  await context.route('**/api/**', route => {
    if (route.request().method() !== 'GET') { report.errors.push('Unexpected API write'); return route.abort(); }
    const p = new URL(route.request().url()).pathname;
    return route.fulfill({ status:200, contentType:'application/json', body:JSON.stringify(p === '/api/plans' ? plans : []) });
  });
  await context.addInitScript(() => {
    window.__asciiQA = { contexts:[], readbacks:0, glyphs:[] };
    const get = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type, ...args) { const c = get.call(this,type,...args); if(c && type.includes('webgl')) window.__asciiQA.contexts.push(this); return c; };
    const read = WebGL2RenderingContext.prototype.readPixels;
    WebGL2RenderingContext.prototype.readPixels = function(...args) { window.__asciiQA.readbacks++; return read.apply(this,args); };
    const text = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function(glyph,...args) { if(glyph.length===1 && !window.__asciiQA.glyphs.includes(glyph)) window.__asciiQA.glyphs.push(glyph); return text.call(this,glyph,...args); };
  });
}
async function ready(page) { await page.getByTestId('ascii-router').first().locator('canvas.is-ready').waitFor({timeout:25000}); }
async function shot(page, name, fullPage=false) { const filename = `${name}.png`; await page.screenshot({path:path.join(output, filename),fullPage}); report.screenshots.push(filename); }
async function state(page) { return page.locator('canvas.is-ready').first().evaluate(c => ({...c.dataset})); }
async function bounds(page) {
  return page.locator('canvas.is-ready').first().evaluate(c => {
    const {width:w,height:h}=c, d=c.getContext('2d').getImageData(0,0,w,h).data;
    let minX=w,minY=h,maxX=0,maxY=0,count=0;
    for(let y=0;y<h;y++)for(let x=0;x<w;x++)if(d[(y*w+x)*4+3]>20){minX=Math.min(minX,x);minY=Math.min(minY,y);maxX=Math.max(maxX,x);maxY=Math.max(maxY,y);count++;}
    return {minX,minY,maxX,maxY,w,h,count};
  });
}
async function noOverflow(page, name) { check(name,await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)); }
async function go(page, route='/') { await page.goto(origin+route,{waitUntil:'domcontentloaded',timeout:30000}); }
async function pause(page) { await page.getByRole('button',{name:'Остановить вращение'}).first().click(); }
async function browserChecks(name,type) {
  const browser = await type.launch({headless:true,...(name==='chrome'?{channel:'chrome',args:['--enable-unsafe-swiftshader']}:{})});
  report.browsers[name] = { version:browser.version() };
  try {
    const context = await browser.newContext({viewport:{width:1440,height:1000}});
    await protect(context);
    const p=await context.newPage(); p.on('pageerror',e=>report.errors.push(`${name}: ${e.message}`));
    await go(p); await ready(p);
    await p.waitForTimeout(1600);
    const pipeline=await p.evaluate(()=>({contexts:window.__asciiQA.contexts.length,offscreen:window.__asciiQA.contexts.every(c=>!c.isConnected),readbacks:window.__asciiQA.readbacks,glyphs:window.__asciiQA.glyphs}));
    check(`${name}: real offscreen WebGL to ASCII glyph pipeline`,pipeline.contexts>0&&pipeline.offscreen&&pipeline.readbacks>2&&pipeline.glyphs.length>=7);
    const a=await state(p); await p.waitForTimeout(300); const b=await state(p);
    check(`${name}: continuous automatic rotation`,Number(b.yaw)>Number(a.yaw));
    report.browsers[name].render= b;
    await pause(p); const stopped=await state(p); await p.waitForTimeout(200);
    check(`${name}: pause stops rendering`,(await state(p)).frame===stopped.frame);
    await p.getByRole('button',{name:'Сбросить положение роутера'}).first().click(); await p.waitForTimeout(100);
    await p.locator('h1').click();
    await noOverflow(p,`${name}: desktop has no horizontal overflow`);
    await shot(p,`${name}-desktop-ultra`);
    const front=await bounds(p);
    check(`${name}: large solid ASCII surface`,front.count>5000 && (front.maxY-front.minY)/front.h>.65);
    const canvas=p.locator('canvas.is-ready').first(); await canvas.focus();
    for(let angle=0;angle<8;angle++) {
      for(let step=0;step<5;step++)await p.keyboard.press('ArrowRight');
      await p.waitForTimeout(60);
      const box=await bounds(p);
      check(`${name}: full-turn framing angle ${angle}`,box.minX>0&&box.minY>0&&box.maxX<box.w-1&&box.maxY<box.h-1);
      if(angle===3) await p.getByTestId('ascii-router').first().screenshot({path:path.join(output,`${name}-ultra-rear.png`)});
    }
    await p.getByTestId('hero-model-max').click();
    await p.waitForFunction(()=>document.querySelector('canvas.is-ready')?.dataset.geometry==='max');
    await p.waitForTimeout(350);
    check(`${name}: model switch completes`,await p.getByTestId('ascii-router').first().getAttribute('data-switching')==='false');
    await p.getByRole('button',{name:'Сбросить положение роутера'}).first().click(); await p.waitForTimeout(100);
    const max=await bounds(p);
    check(`${name}: MAX geometry differs from ULTRA`,Math.abs(max.count-front.count)>500);
    await shot(p,`${name}-desktop-max`);
    const box=await canvas.boundingBox();
    await p.mouse.move(box.x+box.width*.45,box.y+box.height*.6); await p.mouse.down();
    await p.mouse.move(box.x+box.width*.63,box.y+box.height*.67,{steps:8}); await p.mouse.up();
    const released=await state(p); await p.waitForTimeout(160); const inertial=await state(p);
    check(`${name}: horizontal and vertical drag with inertia`,Number(inertial.yaw)>Number(released.yaw)+.01&&Number(inertial.pitch)>.01);
    await p.emulateMedia({reducedMotion:'reduce'}); await p.waitForTimeout(80);
    const reduced=await state(p); await p.waitForTimeout(200);
    check(`${name}: reduced motion stops rendering`,(await state(p)).frame===reduced.frame);
    await canvas.focus(); await p.keyboard.press('Home'); await p.waitForTimeout(60);
    check(`${name}: reduced motion retains keyboard reset`,Math.abs(Number((await state(p)).yaw)+.57)<.001);
    await p.emulateMedia({reducedMotion:'no-preference'});
    await p.getByRole('button',{name:'Включить вращение'}).first().click();
    await p.evaluate(()=>window.scrollTo(0,document.body.scrollHeight)); await p.waitForTimeout(200);
    const hidden=await state(p); await p.waitForTimeout(200);
    check(`${name}: offscreen renderer sleeps`,(await state(p)).frame===hidden.frame);
    await p.evaluate(()=>window.scrollTo(0,0)); await p.waitForTimeout(350);
    check(`${name}: onscreen renderer resumes`,(await state(p)).frame!==hidden.frame);
    await go(p,'/tariffs'); await p.getByTestId('subscription-max-buy').waitFor();
    check(`${name}: original MAX price/currency retained`,(await p.locator('body').innerText()).includes('KZT'));
    await p.getByTestId('subscription-duration-3').click();
    check(`${name}: original duration links retained`,(await p.getByTestId('subscription-max-buy').getAttribute('href')).includes('fixture-max-90'));
    await go(p,'/routers/ultra'); await ready(p);
    check(`${name}: detail route uses ULTRA geometry`,(await state(p)).geometry==='ultra');
    await go(p,'/help'); await p.getByTestId('help-search').fill('роутер');
    await p.getByTestId('help-search-results').waitFor();
    check(`${name}: help search retained`,await p.locator('[data-testid=help-search-results] li').count()>0);
    const mobile=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true}); await protect(mobile);
    const m=await mobile.newPage(); m.on('pageerror',e=>report.errors.push(`${name} mobile: ${e.message}`));
    await go(m); await ready(m); await pause(m);
    await m.getByRole('button',{name:'Сбросить положение роутера'}).first().click(); await m.waitForTimeout(100);
    await m.evaluate(()=>window.scrollTo(0,0));
    await noOverflow(m,`${name}: mobile has no horizontal overflow`);
    check(`${name}: mobile model follows heading and precedes actions`,await m.evaluate(()=>{const h=document.querySelector('h1').getBoundingClientRect(),v=document.querySelector('canvas').getBoundingClientRect(),a=document.querySelector('[data-testid=hero-vpn-cta]').getBoundingClientRect();return v.top>=h.bottom&&v.bottom<a.top;}));
    check(`${name}: mobile heading keeps word spacing`,(await m.locator('h1').innerText()).includes('Интернет '));
    await shot(m,`${name}-mobile-ultra`);
    const touchBefore=await state(m); await m.getByRole('button',{name:'Повернуть роутер вправо'}).first().tap(); await m.waitForTimeout(80);
    check(`${name}: mobile touch controls`,Number((await state(m)).yaw)>Number(touchBefore.yaw));
    if(name==='chrome') {
      const c=await m.locator('canvas').first().boundingBox();const cdp=await mobile.newCDPSession(m);
      await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:c.x+80,y:c.y+150}]});
      for(let i=1;i<=5;i++)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:c.x+80+i*24,y:c.y+150}]});
      await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]}); await m.waitForTimeout(100);
      check('chrome: native mobile horizontal swipe rotates model',Number((await state(m)).yaw)>Number(touchBefore.yaw)+.8);
    }
    await m.getByTestId('hero-model-max').tap(); await m.waitForTimeout(650); await m.getByRole('button',{name:'Сбросить положение роутера'}).first().click(); await m.waitForTimeout(100);await m.evaluate(()=>window.scrollTo(0,0));
    await shot(m,`${name}-mobile-max`);
    await m.getByTestId('mobile-menu-button').tap();await m.getByTestId('mobile-nav-help').tap();
    check(`${name}: mobile navigation retained`,new URL(m.url()).pathname==='/help');
    const fallback=await browser.newContext({viewport:{width:390,height:844}});await protect(fallback);
    await fallback.addInitScript(()=>{const get=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(type,...args){return type.includes('webgl')?null:get.call(this,type,...args);};});
    const f=await fallback.newPage();await go(f);await f.getByText('ASCII / STATIC').waitFor();
    check(`${name}: no-WebGL fallback remains usable`,await f.locator('.ascii-router__fallback').first().isVisible()&&await f.getByTestId('hero-vpn-cta').isVisible());
    await shot(f,`${name}-mobile-fallback`);
  } finally { await browser.close(); }
}
(async()=>{await fs.mkdir(output,{recursive:true});try { await browserChecks('chrome',chromium);await browserChecks('webkit',webkit);check('No runtime errors or live writes',report.errors.length===0); }finally{await fs.writeFile(path.join(output,'verification.json'),JSON.stringify(report,null,2)+'\n');}console.log(JSON.stringify(report,null,2));})().catch(e=>{console.error(e);process.exitCode=1;});
