// Browser fixtures only; no real router, account or network changes.
const { chromium } = require('../../desktop/node_modules/playwright');
const assert = require('node:assert/strict');
const origin = process.env.TEAVPN_VISUAL_URL || 'http://127.0.0.1:3186';
const encode = value => Buffer.from(JSON.stringify(value)).toString('base64url');
const token = encode({alg:'HS256'}) + '.' + encode({sub:'router-fixture-user',role:'user',iss:'teavpn',aud:'teavpn-clients',exp:Math.floor(Date.now()/1000)+3600}) + '.synthetic';
const user = {id:'router-fixture-user',name:'Fixture',first_name:'Fixture',email:'fixture@example.test',isDemo:false};
(async () => {
  const browser = await chromium.launch({channel:'chrome',headless:true});
  let passed = 0;
  try {
    for (const width of [390, 1440]) {
      const context = await browser.newContext({viewport:{width,height:1000}});
      const state = {vpn:false,posts:[],lost:true,forceMismatch:false};
      const router = () => ({id:'fixture-router',name:'Домашний роутер',model:'RD23',online:true,management_available:true,can_set_lan_vpn:true,
        enabled:true,connected:true,country:'NL',countries:[{id:'NL',name:'Нидерланды'}],observed_at:new Date().toISOString(),
        networks:{split_configured:true,ssid_2g:'tea_2.4',ssid_5g:'tea_5',ssid_vpn:'teavpn_5',lan_vpn:state.vpn}});
      await context.addInitScript(({user,token}) => localStorage.setItem(`teavpn:v2:session:api:${location.origin}`, JSON.stringify({user,token,isDemo:false,method:'email_password',createdAt:new Date().toISOString()})), {user,token});
      await context.route('**/api/**', async route => {
        const path = new URL(route.request().url()).pathname;
        let body = [];
        if (path === '/api/router/v1/account/routers') body = {routers:[router()]};
        else if (path === '/api/router/v1/account/routers/fixture-router') body = {router:router()};
        else if (path === '/api/router/v1/account/routers/fixture-router/commands') {
          const request = route.request().postDataJSON();
          assert.equal(route.request().headers().authorization,'Bearer '+token);
          assert.deepEqual(request.parameters,{});
          state.posts.push(request);
          if (!state.forceMismatch) state.vpn = request.action === 'lan_vpn_enable';
          if (state.lost) { state.lost=false; await route.abort(); return; }
          body = {command:{id:'fixture-job',action:request.action,status:'succeeded'}};
        } else if (path.endsWith('/commands/fixture-job')) body = {command:{id:'fixture-job',action:state.posts.at(-1).action,status:'succeeded'}};
        else if (path === '/api/mobile/v1/account') body = {user,profiles:[],subscription:{status:'active',plan_name:'MAX',lifetime:true,expires_at:null,device_limit:2},devices:[],servers:[],requires_session_upgrade:false};
        else if (path === '/api/router/v1/account/devices') body = {devices:[]};
        else if (path === '/api/auth/providers') body = {telegram:{enabled:false},google:{enabled:false}};
        await route.fulfill({json:body});
      });
      const page = await context.newPage();
      const errors=[]; page.on('pageerror',error=>errors.push(error.message));
      await page.goto(origin+'/dashboard/routers');
      await page.getByRole('heading',{name:'Три сети Wi-Fi'}).waitFor();
      for (const name of ['tea_2.4','tea_5','teavpn_5']) assert.equal(await page.getByText(name,{exact:true}).count(),1);
      await page.getByRole('button',{name:'НАПРАВИТЬ LAN ЧЕРЕЗ VPN',exact:true}).click();
      await page.waitForFunction(() => Array.from({length:sessionStorage.length},(_,i)=>sessionStorage.key(i)).some(key=>key.startsWith('teavpn:router-lan:')));
      while (state.posts.length===0) await page.waitForTimeout(50);
      const firstKey=state.posts[0].idempotency_key;
      await page.reload();
      await page.getByText('Режим LAN подтверждён роутером. Переподключите проводные устройства.',{exact:true}).waitFor();
      assert.ok(state.posts.length>=2);
      assert.ok(state.posts.every(post=>post.idempotency_key===firstKey));
      assert.equal(await page.getByRole('button',{name:'ПЕРЕКЛЮЧИТЬ LAN БЕЗ VPN',exact:true}).isEnabled(),true);
      state.forceMismatch=true;
      await page.getByRole('button',{name:'ПЕРЕКЛЮЧИТЬ LAN БЕЗ VPN',exact:true}).click();
      await page.getByText('Результат не подтверждён. Проверьте состояние перед следующей командой.',{exact:true}).waitFor();
      assert.equal(state.vpn,true);
      assert.equal(await page.getByRole('button',{name:'ОЖИДАЕМ ПОДТВЕРЖДЕНИЯ…',exact:true}).isDisabled(),true);
      await page.getByRole('button',{name:'ОБНОВИТЬ СОСТОЯНИЕ',exact:true}).click();
      await page.getByText('Получено последнее состояние роутера.',{exact:true}).waitFor();
      assert.equal(await page.getByRole('button',{name:'ПЕРЕКЛЮЧИТЬ LAN БЕЗ VPN',exact:true}).isEnabled(),true);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2), 'horizontal overflow');
      assert.deepEqual(errors,[]);
      await page.screenshot({path:`/tmp/teavpn-router-networks-${width}.png`,fullPage:true});
      passed++; await context.close();
    }
  } finally { await browser.close(); }
  console.log(`PASS: ${passed} viewports; three SSIDs, LAN confirmation, lost response recovery with same key, uncertain result, no overflow.`);
})().catch(error=>{console.error(error);process.exitCode=1;});
