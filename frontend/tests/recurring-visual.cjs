const assert = require('node:assert/strict');
const fs = require('node:fs'); const path = require('node:path'); const http = require('node:http');
const {chromium} = require('../../routers/console/node_modules/@playwright/test');
const build = process.env.TEAVPN_TEST_BUILD ? path.resolve(process.env.TEAVPN_TEST_BUILD) : path.resolve(__dirname, '../build');
const server = http.createServer((req,res) => {
  let filename = path.join(build, decodeURIComponent(new URL(req.url,'http://local').pathname));
  if (!fs.existsSync(filename) || fs.statSync(filename).isDirectory()) filename = path.join(build,'index.html');
  res.setHeader('Content-Type',filename.endsWith('.js')?'application/javascript':filename.endsWith('.css')?'text/css':'text/html');
  fs.createReadStream(filename).pipe(res);
});
(async () => {
  await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
  const origin = 'http://127.0.0.1:'+server.address().port;
  const browser = await chromium.launch({channel:'chrome',headless:true}); const cases=[];
  try {
    for (const width of [390,1440]) {
      const context = await browser.newContext({viewport:{width,height:1100},reducedMotion:'reduce'});
      await context.addInitScript(() => {
        const token='e30.'+btoa(JSON.stringify({sub:'fixture-owner',role:'user',iss:'teavpn',aud:'teavpn-clients',exp:Math.floor(Date.now()/1000)+3600})).replaceAll('=','')+'.fixture';
        localStorage.setItem('teavpn:v2:session:api:'+location.origin,JSON.stringify({token,user:{id:'fixture-owner',name:'Покупатель',isDemo:false},isDemo:false}));
      });
      const page=await context.newPage();const errors=[];page.on('pageerror',error=>errors.push(error.message));
      let sub=null, creates=0, cancels=0;
      await page.route(/^https?:\/\/(?!127\.0\.0\.1(?::|\/))/,r=>r.abort());
      await page.route('**/api/**', async route => {
        const req=route.request(),url=new URL(req.url());const reply=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
        if(url.pathname==='/api/commerce/orders/paid-order') return reply({id:'paid-order',kind:'vpn',status:'fulfilled',fulfillment_status:'fulfilled',created_at:new Date().toISOString(),instructions_url:'/purchase/paid-order/instructions',quote:{currency:'RUB',amount_minor:75000,physical:false,lines:[]}});
        if(url.pathname==='/api/commerce/orders/paid-order/subscription') {
          if(req.method()==='POST') {
            const body=req.postDataJSON();assert.equal(body.consent_to_recurring,true);assert.equal(body.consent_to_payment_data,true);
            assert.match(body.idempotency_key,/^[a-f0-9-]{36}$/);assert.equal(body.amount_minor,undefined);creates++;
            sub={id:'local-mandate',order_id:'paid-order',status:'pending_binding',amount_minor:65000,interval_days:30,binding_url:'https://pay.x-hub.online/p/s/fixture-binding',next_charge_at:'2026-12-24T10:00:00Z'};
            return reply(sub);
          }
          return reply({available:true,eligible:true,terms:{amount_minor:65000,interval_days:30,months:1},subscription:sub});
        }
        if(url.pathname==='/api/commerce/subscriptions/local-mandate/cancel') {cancels++;sub={...sub,cancel_requested:true};return reply({detail:'Bank temporarily unavailable'},503);}
        return reply({});
      });
      await page.goto(origin+'/purchase/paid-order/status?status=active');
      const section=page.getByRole('article',{name:'Автопродление VPN'});await section.waitFor();
      const start=section.getByRole('button',{name:'ПОДКЛЮЧИТЬ АВТОПРОДЛЕНИЕ',exact:true});assert(await start.isDisabled());
      const boxes=section.getByRole('checkbox');assert.equal(await boxes.count(),2);
      await boxes.nth(0).check();assert(await start.isDisabled());await boxes.nth(1).check();await start.click();
      const bank=section.getByRole('link',{name:'ПОДТВЕРДИТЬ В БАНКЕ'});await bank.waitFor();assert.equal(creates,1);assert.equal(await bank.getAttribute('href'),'https://pay.x-hub.online/p/s/fixture-binding');
      assert.equal(await section.getByText('Автопродление подключено.',{exact:false}).count(),0);
      sub={...sub,status:'active',binding_url:null};await section.getByRole('button',{name:'ОБНОВИТЬ АВТОПЛАТЁЖ'}).click();await section.getByText('Автопродление подключено.',{exact:false}).waitFor();
      await section.getByRole('button',{name:'ОТМЕНИТЬ АВТОПРОДЛЕНИЕ',exact:true}).click();await section.getByText('Отмена запрошена.',{exact:false}).waitFor();assert.equal(cancels,1);
      assert.equal(await page.getByRole('link',{name:'ИНСТРУКЦИЯ ПО ПОДКЛЮЧЕНИЮ',exact:true}).count(),1);
      sub={...sub,status:'cancelled'};await section.getByRole('button',{name:'ОБНОВИТЬ АВТОПЛАТЁЖ'}).click();await section.getByText('Автопродление отменено.',{exact:false}).waitFor();
      assert(await section.getByRole('button',{name:'ПОДКЛЮЧИТЬ АВТОПРОДЛЕНИЕ',exact:true}).isDisabled());
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.deepEqual(errors,[]);
      cases.push({width,separate_consents:true,server_controls_binding:true,cancel_survives_bank_timeout:true,paid_access_preserved:true});await context.close();
    }
    console.log(JSON.stringify({passed:true,cases},null,2));
  } finally { await browser.close();server.close(); }
})().catch(error=>{console.error(error);server.close();process.exitCode=1;});
