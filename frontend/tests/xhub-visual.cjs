const assert=require('node:assert/strict');const fs=require('node:fs/promises');const path=require('node:path');const http=require('node:http');
const {execFileSync}=require('node:child_process');const {chromium}=require('../../routers/console/node_modules/@playwright/test');
const root=path.resolve(__dirname,'../..');const build=path.join(root,'frontend/build');
const catalog=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c','import json;from services.commerce import catalog;print(json.dumps(catalog()))'],{cwd:root,env:{...process.env,PYTHONPATH:path.join(root,'production/api'),XHUB_API_KEY:'xh_live_fixture',XHUB_API_SECRET:'fixture-only',XHUB_ENABLED:'true',XHUB_RETAIL_FULFILLMENT_READY:'true',XHUB_PAYMENT_METHODS:'sbp',TEAVPN_COMMERCE_FULFILLMENT_READY:'false'}}));
const mime={'.html':'text/html','.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml','.json':'application/json','.woff2':'font/woff2'};
const server=http.createServer(async(req,res)=>{try{let f=path.resolve(build,'.'+new URL(req.url,'http://localhost').pathname);if(!f.startsWith(build+path.sep)||!(await fs.stat(f).catch(()=>null))?.isFile())f=path.join(build,'index.html');res.writeHead(200,{'Content-Type':mime[path.extname(f)]||'application/octet-stream'});res.end(await fs.readFile(f));}catch{res.writeHead(500).end();}});
(async()=>{await new Promise(r=>server.listen(0,'127.0.0.1',r));const origin='http://127.0.0.1:'+server.address().port;const browser=await chromium.launch({channel:'chrome',headless:true});const cases=[];try{
for(const width of [390,1440]){
 const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
 await context.addInitScript(()=>{const token='e30.'+btoa(JSON.stringify({sub:'fixture-owner',role:'user',iss:'teavpn',aud:'teavpn-clients',exp:Math.floor(Date.now()/1000)+3600})).replaceAll('=','')+'.fixture';localStorage.setItem('teavpn:v2:session:api:'+location.origin,JSON.stringify({token,user:{id:'fixture-owner',name:'Тестовый покупатель',isDemo:false},isDemo:false}));});
 const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));let invoices=0;let paid=false;
 const order={id:'fixture-xhub-order',kind:'vpn',status:'awaiting_payment',fulfillment_status:'not_paid',created_at:new Date().toISOString(),instructions_url:null,quote:{currency:'RUB',amount_minor:45000,physical:false,lines:[{code:'vpn_1m',title:'VPN · 1 мес.',amount_minor:45000}]}};
 await page.route(/^https?:\/\/(?!127\.0\.0\.1(?::|\/))/,r=>r.abort());
 await page.route('**/api/**',async route=>{const req=route.request(),url=new URL(req.url());const reply=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
  if(url.pathname==='/api/commerce/catalog')return reply(catalog);
  if(url.pathname==='/api/commerce/orders')return reply(req.method()==='POST'?order:[]);
  if(url.pathname==='/api/commerce/orders/fixture-xhub-order/invoice'){
   const body=req.postDataJSON();assert.equal(body.method,'sbp');assert.equal(body.customer_phone,'+79001234567');assert.equal(body.customer_email,'buyer@example.org');assert.equal(body.consent_to_payment_data,true);assert.equal(body.amount_minor,undefined);invoices++;return reply({url:'https://pay.x-hub.online/fixture-safe-link',currency:'RUB',amount:450});
  }
  if(url.pathname==='/api/commerce/orders/fixture-xhub-order')return reply({...order,status:paid?'paid':'awaiting_payment',instructions_url:paid?'/purchase/fixture-xhub-order/instructions':null});
  return reply({detail:'Fixture endpoint unavailable'},404);
 });
 await page.goto(origin+'/shop');await page.getByRole('heading',{name:'VPN',exact:true}).waitFor();
 await page.getByRole('button',{name:/Продолжить ·/}).click();await page.getByRole('heading',{name:'Как оплатим?'}).waitFor();
 await page.getByRole('button',{name:/Оплатить .*СБП/}).click();assert.equal(invoices,0);await page.getByRole('alert').waitFor();
 await page.getByLabel('Email плательщика',{exact:true}).fill('buyer@example.org');await page.getByLabel('Телефон плательщика с кодом страны',{exact:true}).fill('+79001234567');
 await page.getByRole('button',{name:/Оплатить .*СБП/}).click();assert.equal(invoices,0);
 await page.locator('.commerce-payment-consent input').check();await page.getByRole('button',{name:/Оплатить .*СБП/}).click();await page.getByRole('link',{name:'Перейти к оплате',exact:true}).waitFor();assert.equal(invoices,1);
 assert.equal(await page.getByRole('link',{name:'Перейти к оплате',exact:true}).getAttribute('href'),'https://pay.x-hub.online/fixture-safe-link');
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));const dir=path.join(root,'frontend/screenshots/xhub');await fs.mkdir(dir,{recursive:true});await page.screenshot({path:path.join(dir,`invoice-${width}.png`),fullPage:true});
 await page.goto(origin+'/purchase/fixture-xhub-order/status?status=paid');await page.getByRole('heading',{name:'Проверяем оплату.'}).waitFor();assert.equal(await page.getByRole('link',{name:'ИНСТРУКЦИЯ ПО ПОДКЛЮЧЕНИЮ'}).count(),0);
 paid=true;await page.getByRole('button',{name:'ПРОВЕРИТЬ СТАТУС'}).click();await page.getByRole('heading',{name:'Оплата подтверждена.'}).waitFor();assert.equal(await page.getByRole('link',{name:'ИНСТРУКЦИЯ ПО ПОДКЛЮЧЕНИЮ'}).count(),1);
 assert.equal(errors.length,0,errors.join('\n'));cases.push({width,contacts_required:true,consent_required:true,verified_redirect:true,forged_return_stays_pending:true,server_status_unlocks:true,runtime_errors:0});await context.close();
}console.log(JSON.stringify({passed:true,cases},null,2));}finally{await browser.close();server.close();}})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
