// Built production UI, isolated HTTP fixtures: no live accounts or payments.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises'); const path = require('node:path'); const http = require('node:http');
const {chromium}=require('../../routers/console/node_modules/@playwright/test');
const root=path.resolve(__dirname,'../..'),build=path.join(root,'frontend/build'),output=path.join(root,'artifacts/interface-20261124/screenshots');
const mime={'.html':'text/html','.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml','.woff2':'font/woff2','.json':'application/json','.png':'image/png'};
const server=http.createServer(async(req,res)=>{let file=path.resolve(build,'.'+new URL(req.url,'http://local').pathname);if(!file.startsWith(build+path.sep)||!(await fs.stat(file).catch(()=>null))?.isFile())file=path.join(build,'index.html');res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream'});res.end(await fs.readFile(file));});
(async()=>{await fs.mkdir(output,{recursive:true});await new Promise(r=>server.listen(0,'127.0.0.1',r));const origin='http://127.0.0.1:'+server.address().port;const browser=await chromium.launch({channel:'chrome',headless:true});const cases=[];
try{for(const width of [320,390,1440])for(const theme of ['dark','light']){
 const context=await browser.newContext({viewport:{width,height:900},reducedMotion:'reduce'});
 await context.addInitScript(theme=>{localStorage.setItem('vpnbrand:theme',theme);const claims={sub:'fixture-owner',role:'user',iss:'teavpn',aud:'teavpn-clients',exp:Math.floor(Date.now()/1000)+3600};const token='e30.'+btoa(JSON.stringify(claims)).replaceAll('=','')+'.fixture';localStorage.setItem('teavpn:v2:session:api:'+location.origin,JSON.stringify({token,user:{id:'fixture-owner',name:'Тестовый участник',isDemo:false},isDemo:false}));const action={show(){return this},hide(){return this},onClick(){return this},offClick(){return this},enable(){return this},setText(){return this}};window.Telegram={WebApp:{initData:'fixture-only',colorScheme:theme,initDataUnsafe:{user:{id:123}},version:'8.0',themeParams:{},ready(){},expand(){},onEvent(){},offEvent(){},BackButton:action,MainButton:action}};Object.defineProperty(navigator,'clipboard',{value:{async writeText(value){window.fixtureCopied=value}},configurable:true});},theme);
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));let active=true;
 await page.route(/^https?:\/\/(?!127\.0\.0\.1(?::|\/))/,r=>r.abort());
 await page.route('**/api/**',async route=>{const req=route.request(),p=new URL(req.url()).pathname;const reply=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
  if(p==='/api/mobile/v1/account')return reply({user:{id:'fixture-owner',name:'Тестовый участник',email:'fixture@example.org'},profiles:active?[{id:'fixture-profile',name:'VPN',status:'active',expires_at:new Date(Date.now()+30*864e5).toISOString()}]:[],devices:[],servers:[],subscription:{status:active?'active':'inactive',device_limit:5,plan_name:'VPN TEA'}});
  if(p==='/api/user/certificates'||p==='/api/user/orders')return reply([]);
  if(p==='/api/user/vpn-access')return reply([{id:'fixture-profile',name:'VPN',subscription_url:'https://teavpn.cc/sub/fixture-owned-link'}]);
  if(p==='/api/router/v1/account/devices')return reply({devices:[]});
  if(p==='/api/auth/providers')return reply({telegram:{enabled:true},google:{enabled:false}});
  if(p==='/api/auth/google/link')return reply({linked:false});
  return reply({detail:'Fixture endpoint unavailable'},404);
 });
 for(const base of ['/dashboard','/tg']){
  await page.goto(origin+base,{waitUntil:'domcontentloaded'});await page.getByTestId('dashboard-user-name').waitFor();
  const primary=page.getByTestId('account-primary-action');assert.match(await primary.innerText(),/Настроить VPN/);
  const box=await primary.boundingBox();assert(box.height>=48);assert(box.y+box.height<900);
  assert(parseFloat(await primary.evaluate(el=>getComputedStyle(el).fontSize))>=14);
  assert.equal(await page.getByTestId('logo-mark').first().innerText().then(t=>t.includes('[___]')),true);
  await page.getByTestId('quick-action-copy').click();await page.waitForFunction(()=>window.fixtureCopied==='https://teavpn.cc/sub/fixture-owned-link');assert.equal(await page.evaluate(()=>window.fixtureCopied),'https://teavpn.cc/sub/fixture-owned-link');
  await page.getByTestId('quick-action-qr').click();await page.getByTestId('qr-modal').waitFor();assert.equal(await page.getByTestId('qr-modal-link').innerText(),'https://teavpn.cc/sub/fixture-owned-link');await page.getByTestId('qr-modal-close-button').click();await page.getByTestId('qr-modal').waitFor({state:'hidden'});
  if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1)){await page.screenshot({path:path.join(output,'overflow-debug.png'),fullPage:true});console.log(JSON.stringify({width,base,overflow:await page.evaluate(()=>[...document.querySelectorAll('body *')].filter(el=>{const r=el.getBoundingClientRect();return r.width>0&&(r.right>innerWidth+1||r.left< -1)}).slice(0,18).map(el=>({tag:el.tagName,cls:el.className,text:el.textContent.slice(0,70),rect:JSON.stringify(el.getBoundingClientRect())})))}));}
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
  if(width===390||width===1440){await page.evaluate(()=>window.scrollTo(0,0));await page.getByText('Ссылка подключения скопирована',{exact:true}).waitFor({state:'hidden'});}if(width===390||width===1440)await page.screenshot({path:path.join(output,`${base.slice(1)}-${width}-${theme}.png`),fullPage:true});
  await primary.click();await page.waitForURL(origin+(base==='/tg'?'/tg':'/dashboard')+'/subscriptions/fixture-profile#connect');await page.getByTestId('detail-link-value').waitFor();
  if(base==='/tg'){
   await page.getByTestId('bottom-nav-settings').click();await page.waitForURL(origin+'/tg/profile');await page.getByTestId('settings-profile').waitFor();
   await page.getByTestId('bottom-nav-more').click();for(const id of ['subscriptions','devices','routers','payments','settings','support'])assert(await page.getByTestId('drawer-nav-'+id).isVisible());await page.keyboard.press('Escape');assert(await page.getByTestId('bottom-nav-more').evaluate(el=>el===document.activeElement));
   await page.getByTestId('bottom-nav-support').click();await page.waitForURL(origin+'/tg/help');await page.getByTestId('tg-help').waitFor();
  }
 }
 active=false;await page.goto(origin+'/tg');await page.getByTestId('account-primary-action').waitFor();assert.match(await page.getByTestId('account-primary-action').innerText(),/Подключить VPN/);assert(await page.getByTestId('quick-action-copy').isDisabled());assert(await page.getByTestId('quick-action-qr').isDisabled());assert.equal(await page.getByTestId('account-primary-action').getAttribute('href'),'/tg/buy');
 for(const [alias,target] of [['/my-vpns','/tg/subscriptions'],['/payments','/tg/history'],['/instructions','/tg/connect']]){await page.goto(origin+alias,{waitUntil:'domcontentloaded'});await page.waitForURL(origin+target);assert.equal(new URL(page.url()).pathname,target);}
 await page.goto(origin+'/');await page.getByTestId('hero-vpn-cta').waitFor();assert(await page.getByTestId('hero-vpn-cta').isVisible());assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
 if(width===390)await page.screenshot({path:path.join(output,`home-${width}-${theme}.png`),fullPage:false});
 assert.deepEqual(errors,[]);cases.push({width,theme,primary_visible:true,ascii_preserved:true,owned_link_copy_and_qr:true,mini_navigation_stays_inside:true,all_account_sections_available:true,unpaid_access_disabled:true});await context.close();
}
console.log(JSON.stringify({passed:true,cases},null,2));
}finally{await browser.close();server.close();}})().catch(error=>{console.error(error);server.close();process.exitCode=1;});
