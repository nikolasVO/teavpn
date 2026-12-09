// Real built UI with isolated HTTP fixtures; no production orders or payments.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const http = require('node:http');
const { execFileSync } = require('node:child_process');
const { chromium } = require('../../routers/console/node_modules/@playwright/test');
const root = path.resolve(__dirname, '../..');
const catalog = JSON.parse(execFileSync(path.join(root, '.venv/bin/python'), ['-c', 'import json;from services.commerce import catalog;print(json.dumps(catalog()))'], {cwd:root, env:{...process.env,PYTHONPATH:path.join(root,'production/api'),TEAVPN_COMMERCE_FULFILLMENT_READY:'false'}}));
const build = path.join(root,'frontend/build');
const mime = {'.html':'text/html','.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml','.json':'application/json','.woff2':'font/woff2'};
const server = http.createServer(async(req,res) => {
  try {
    const url = new URL(req.url,'http://localhost'); let file = path.resolve(build,'.'+decodeURIComponent(url.pathname));
    if (!file.startsWith(build+path.sep)) file = path.join(build,'index.html');
    if (!(await fs.stat(file).catch(()=>null))?.isFile()) file = path.join(build,'index.html');
    res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream'});res.end(await fs.readFile(file));
  } catch {res.writeHead(500).end();}
});

async function main() {
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const origin=`http://127.0.0.1:${server.address().port}`;
  const browser=await chromium.launch({channel:'chrome',headless:true});
  const errors=[];let created=0;const results=[];
  try {
    for (const width of [390,1440]) {
      const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
      await context.addInitScript(()=>{
        const claims={sub:'fixture-owner',role:'user',iss:'teavpn',aud:'teavpn-clients',exp:Math.floor(Date.now()/1000)+3600};
        const token='e30.'+btoa(JSON.stringify(claims)).replaceAll('=','')+'.fixture';
        localStorage.setItem('teavpn:v2:session:api:'+location.origin,JSON.stringify({token,user:{id:'fixture-owner',name:'Тестовый покупатель',isDemo:false},isDemo:false}));
        const action={show(){return this;},hide(){return this;},enable(){return this;},setText(){return this;},onClick(){return this;},offClick(){return this;}};
        window.Telegram={WebApp:{initData:'signed-test-fixture',initDataUnsafe:{},version:'8.0',colorScheme:'dark',themeParams:{},ready(){},expand(){},onEvent(){},offEvent(){},MainButton:action,BackButton:action}};
      });
      const page=await context.newPage();page.on('pageerror',error=>errors.push(error.message));
      await page.route(/^https?:\/\/(?!127\.0\.0\.1(?::|\/))/, route=>route.abort());
      const orders={};let paid=false;
      await page.route('**/api/**',async route=>{
        const req=route.request();const pathname=new URL(req.url()).pathname;
        const reply=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
        if(pathname==='/api/commerce/catalog')return reply(catalog);
        if(pathname==='/api/commerce/orders'&&req.method()==='GET')return reply(Object.values(orders));
        if(pathname==='/api/commerce/orders'&&req.method()==='POST'){
          const body=req.postDataJSON();created++;
          assert.equal(body.kind,'combined');assert.equal(body.delivery.city,'Москва');
          assert.equal(body.router_months,6);assert.equal(body.vpn_months,3);assert.equal(body.extra_devices,1);
          assert.equal(body.price,undefined);assert.equal(body.status,undefined);
          const order={id:'fixture-order',kind:'combined',status:'awaiting_payment',fulfillment_status:'not_paid',created_at:new Date().toISOString(),instructions_url:null,quote:{currency:'RUB',amount_minor:(13500+1200+600)*100,physical:true,lines:[{code:'router',title:'Роутер + VPN ULTRA',amount_minor:1350000},{code:'vpn',title:'VPN · 3 мес.',amount_minor:120000},{code:'devices',title:'Дополнительное устройство',amount_minor:60000}]}};
          orders[order.id]=order;return reply(order);
        }
        if(pathname.endsWith('/instructions'))return paid?reply({order_id:'fixture-order',kind:'combined',fulfillment_status:'pending_activation',sections:[{title:'VPN на телефоне и компьютере',steps:['Добавьте подписку в совместимое приложение.'],links:[{title:'Приложения TeaVPN',url:'/apps'}],app_store:'App Store — скоро'},{title:'Роутер TeaVPN',steps:['Подключите кабель к WAN-порту.'],links:[{title:'Настройка роутера',url:'/connect/router'}]}]}):reply({detail:'Инструкция покупки доступна после подтверждения оплаты'},409);
        if(pathname==='/api/commerce/orders/fixture-order')return reply({...orders['fixture-order'],status:paid?'paid':'awaiting_payment',instructions_url:paid?'/purchase/fixture-order/instructions':null});
        if(pathname==='/api/mobile/v1/account')return reply({user:{id:'fixture-owner',name:'Тестовый покупатель'},profiles:[],devices:[],servers:[],subscription:{status:'inactive',device_limit:0}});
        if(pathname==='/api/user/orders'||pathname==='/api/user/certificates')return reply([]);
        return reply({detail:'Test fixture has no endpoint'},404);
      });
      await page.goto(origin+'/shop?kind=combined',{waitUntil:'domcontentloaded'});
      await page.getByRole('heading',{name:'Роутер + отдельный VPN',exact:true}).waitFor();
      await page.getByLabel('Срок доступа',{exact:false}).selectOption('6');
      await page.getByRole('radio',{name:/90 дней/}).check();
      await page.getByText('Добавить устройства или трафик',{exact:false}).click();
      await page.getByLabel('Дополнительные устройства',{exact:false}).fill('1');
      await page.getByRole('button',{name:/Продолжить ·/}).click();
      assert.equal(created,results.length,'Empty delivery cannot create an order');
      for(const [name,value] of Object.entries({recipient:'Тестовый покупатель',phone:'+79991234567',email:'buyer@example.org',country:'Россия',city:'Москва',postal_code:'123456',address:'Тестовая улица, дом 1'}))await page.locator(`[name="${name}"]`).fill(value);
      await page.getByRole('button',{name:/Продолжить ·/}).click();
      await page.getByText(/Заказ fixture-/).waitFor();
      await page.getByText('Другие способы оплаты',{exact:false}).click();
      assert.equal(await page.getByRole('button',{name:/СБП/}).isDisabled(),true);
      assert.equal(await page.getByRole('button',{name:/Криптовалюта/}).isDisabled(),true);
      assert.equal(await page.getByRole('button',{name:/Telegram Stars/}).isDisabled(),true);
      const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);assert.equal(overflow,false);
      const screenshotDirectory=path.join(root,'frontend/screenshots/commerce');await fs.mkdir(screenshotDirectory,{recursive:true});
      await page.screenshot({path:path.join(screenshotDirectory,`checkout-${width}.png`),fullPage:true});
      await page.goto(origin+'/purchase/fixture-order/instructions',{waitUntil:'domcontentloaded'});
      await page.getByRole('alert').filter({hasText:'после подтверждения оплаты'}).waitFor();
      paid=true;await page.reload({waitUntil:'domcontentloaded'});await page.getByRole('heading',{name:'Роутер TeaVPN',exact:true}).waitFor();
      assert.equal(await page.getByRole('button',{name:'App Store — скоро'}).isDisabled(),true);
      await page.goto(origin+'/tg/shop',{waitUntil:'domcontentloaded'});await page.getByRole('heading',{name:'VPN',exact:true}).waitFor();
      results.push({width,delivery_required:true,combined_order:true,disabled_payments:true,paid_gated_guide:true,mini_app:true});
      await context.close();
    }
    assert.deepEqual(errors,[]);console.log(JSON.stringify({results,runtime_errors:errors},null,2));
  } finally {await browser.close();server.close();}
}
main().catch(error=>{console.error(error);server.close();process.exitCode=1;});
