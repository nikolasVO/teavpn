import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile, mkdir } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { dirname, extname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const here=dirname(fileURLToPath(import.meta.url)), root=resolve(here,'..');
const require=createRequire(import.meta.url);
let chromium;
try { ({chromium}=require('playwright')); }
catch { ({chromium}=createRequire(resolve(root,'../../desktop/package.json'))('playwright')); }
const { expect }=createRequire(resolve(root,'../../desktop/package.json'))('@playwright/test');
let server,browser,origin;
const prefix='/api/admin/vpn-infrastructure';
const p='vless_xhttp_tls';
const node=(id,country_code,roles=['entry','exit'])=>({id,name:id,country_code,roles,protocols:[p,'vless_reality'],endpoints:[{protocol:p,host:`${id.toLowerCase()}.example.test`,port:443,server_name:`${id.toLowerCase()}.example.test`,path:'/',alpn:['h2'],secret_configured:true}],status:'active',maintenance:false,priority:100,fallback_server_ids:[],revision:1,region:'',provider:'',asn:null});
const route=(id,entry='DE1',exit='DE1',kind='direct')=>({id,name:id,kind,entry_node_id:entry,exit_node_id:exit,entry_protocol:p,transit_protocol:kind==='direct'?null:'vless_reality',exit_country:'DE',fallback_route_ids:[],auto_failover:false,status:'active',revision:1});
before(async()=>{
  server=createServer(async(req,res)=>{
    const path=new URL(req.url,'http://localhost').pathname;
    if(path==='/admin/login'){res.writeHead(200,{'Content-Type':'text/html'});res.end('<h1>Admin login</h1>');return;}
    let file=path.replace(/^\//,'');
    if(/^\/admin\/infrastructure\/?$/.test(path))file='admin/infrastructure/index.html';
    if(file.includes('..')){res.writeHead(400);res.end();return;}
    try {const content=await readFile(resolve(root,'build-infrastructure/payload/web',file));res.writeHead(200,{'Content-Type':{'.js':'text/javascript','.css':'text/css','.html':'text/html'}[extname(file)]||'application/octet-stream'});res.end(content);}
    catch {res.writeHead(404);res.end();}
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));origin=`http://127.0.0.1:${server.address().port}`;
  const response=await fetch(origin+'/admin/infrastructure/');assert.equal(response.status,200);
  browser=await chromium.launch({headless:true});
});
after(async()=>{await browser?.close();if(server)await new Promise(resolve=>server.close(resolve));});
async function open({role='superadmin',expired=false,token='test-admin',width=1440}={}){
  const context=await browser.newContext({viewport:{width,height:1050},reducedMotion:'reduce'}),page=await context.newPage(),errors=[],calls=[];
  page.setDefaultTimeout(7000);page.on('pageerror',e=>errors.push(e.message));
  const state={servers:[node('RU1','RU',['entry','relay']),node('RU2','RU',['entry','relay']),node('DE1','DE'),node('DE2','DE')],routes:[route('DE-DIRECT'),route('DE-RU2','RU2','DE1','ru_relay')],groups:[],assignments:[],audit:[]};
  await context.addInitScript(({token})=>{if(!sessionStorage.getItem('seeded')){localStorage.setItem('vpn_token','retained-customer-token');if(token)localStorage.setItem('vpn_admin_token',token);sessionStorage.setItem('seeded','1');}},{token});
  await page.route('**/api/**',async interception=>{
    const request=interception.request(),url=new URL(request.url()),method=request.method(),path=url.pathname;
    const body=request.postDataJSON(),call={path,method,body,authorization:request.headers().authorization};calls.push(call);
    const reply=(data,status=200)=>interception.fulfill({status,contentType:'application/json',body:JSON.stringify(data)});
    if(expired)return reply({detail:'Expired'},401);
    if(path.startsWith('/api/admin/pinned-ru-monitor')){
      const suffix=path.slice('/api/admin/pinned-ru-monitor'.length);
      if(method!=='GET'&&role!=='superadmin')return reply({detail:'Superadmin required'},403);
      if(suffix==='/overview')return reply({permissions:{read:true,write:role==='superadmin'},settings:{browser_enabled:true,auto_ru_mode:'observe',browser_interval_seconds:1800,confirmation_interval_seconds:60},worker:{online:true,last_seen_at:1794643200},counts:{services:2,verified_profiles:1,queued:0,running:0},alerts:[],services:[
        {id:'ozon',name:'Ozon',domains:['ozon.ru'],policy:'PINNED_RU',profile:{enabled:true,status:'VERIFIED',scenario_id:'catalog-v1'},health:{status:'FRESH_AVAILABLE',last_outcome:'AVAILABLE',last_success_at:1794643200}},
        {id:'wildberries',name:'Wildberries',domains:['wildberries.ru'],policy:'PINNED_RU',profile:{enabled:true,status:'UNVERIFIED'},health:{status:'UNVERIFIED',last_outcome:'CAPTCHA_OR_BOT_CHALLENGE'}}]});
      if(suffix==='/health')return reply({items:[{id:'pair1',service_id:'ozon',egress_id:'RU3',expected_exit_ip:'193.106.175.39',status:'FRESH_AVAILABLE',last_success_at:1794643200}]});
      if(suffix==='/results')return reply({items:[{id:'result1',service_id:'wildberries',egress_id:'RU3',exit_ip:'193.106.175.39',scenario_id:'public-catalog',outcome:'CAPTCHA_OR_BOT_CHALLENGE',confidence:'low',reason:'Visible challenge',checked_at:1794643200}]});
      if(method==='GET')return reply({items:[]});
      return reply({queued:1});
    }
    if(!path.startsWith(prefix))return reply({detail:'Unexpected API'},404);
    const pathPart=path.slice(prefix.length);
    if(method==='GET'){
      if(pathPart==='/capabilities')return reply({permissions:{read:true,write:role==='superadmin'},protocols:[],feature_enabled:false});
      if(pathPart==='/overview')return reply({enabled:false,counts:{servers:state.servers.length,routes:state.routes.length,assignments:state.assignments.length,groups:state.groups.length},metrics:{measurements:[{scope:'server',target_id:'DE1',source:'server_operator',observed_at:'2026-11-09T09:00:00Z',status:'healthy',metrics:{cpu_percent:17,active_connections:0,rtt_ms:44.5}}],failover_events:0,client_report_count:0,server_metrics_source:'server_operator'},distribution:[]});
      if(pathPart.endsWith('/readiness'))return reply({verified:false,supported_clients:[]});
      const collection=pathPart.slice(1);if(state[collection])return reply({items:state[collection],total:state[collection].length,limit:200,offset:0});
    }
    if(method!=='GET'&&role!=='superadmin')return reply({detail:'Superadmin required'},403);
    if(pathPart==='/assignments/preview')return reply({preview_id:'preview-1',expires_at:new Date(Date.now()+300000).toISOString(),count:body.selector.target_ids.length||1,changes:(body.selector.target_ids.length?body.selector.target_ids:['*']).map((id,index)=>({id:`a-${index}`,before:null,after:{scope:body.selector.scope,target_id:id,exit_country:body.exit_country,route_id:body.route_id}}))});
    if(pathPart==='/assignments/apply'){state.audit.unshift({id:'audit-1',action:'assignments.apply',actor_id:'admin',created_at:new Date().toISOString(),changes:[]});return reply({audit_id:'audit-1',applied:2});}
    if(pathPart==='/assignments/rollback'){state.audit[0].rolled_back_by='rollback-1';return reply({audit_id:'rollback-1',restored:2});}
    if(pathPart==='/diagnostics')return reply({source:'server_probe',stages:{dns:{status:'ok'},tcp:{status:'ok'},tls:{status:'not_tested'},vpn_handshake:{status:'not_tested'},transit:{status:'not_tested'}}});
    if(pathPart==='/diagnostics/results')return reply({source:'client_report',...body});
    const match=pathPart.match(/^\/(servers|routes|groups)(?:\/([^/]+))?$/);
    if(match){const[,collection,id]=match;if(method==='POST'){const item={...body,id:`${collection}-${state[collection].length+1}`,revision:1};state[collection].push(item);return reply(item);}if(method==='PUT'){assert.equal(url.searchParams.get('expected_revision'),'1');const index=state[collection].findIndex(item=>item.id===id);state[collection][index]={...state[collection][index],...body,revision:2};return reply(state[collection][index]);}}
    return reply({detail:'Unexpected API request'},404);
  });
  await page.goto(origin+'/admin/infrastructure');
  if(token&&!expired)await expect(page.getByText('Обновлено',{exact:false})).toBeVisible();
  return {page,context,calls,state,errors};
}
const tab=(page,name)=>page.getByRole('tab',{name,exact:true}).click();
test('user token alone cannot open infrastructure or call its API',async()=>{
  const h=await open({token:null});try{await expect(h.page).toHaveURL(origin+'/admin/login');assert.equal(h.calls.length,0);}finally{await h.context.close();}
});
test('expired admin session redirects to login and preserves customer token',async()=>{
  const h=await open({expired:true});try{await expect(h.page).toHaveURL(origin+'/admin/login');assert.equal(await h.page.evaluate(()=>localStorage.getItem('vpn_admin_token')),null);assert.equal(await h.page.evaluate(()=>localStorage.getItem('vpn_token')),'retained-customer-token');}finally{await h.context.close();}
});
test('support sees measured values and read-only controls',async()=>{
  const h=await open({role:'support'});try{
    await expect(h.page.getByText('Режим просмотра.',{exact:false})).toBeVisible();
    await expect(h.page.getByRole('cell',{name:'CPU 17% RAM — / —'})).toBeVisible();
    await tab(h.page,'Серверы');await expect(h.page.getByRole('button',{name:'Добавить сервер'})).toBeDisabled();
    await tab(h.page,'Назначения');await expect(h.page.getByRole('button',{name:'Назначить маршрут'})).toBeDisabled();
    await tab(h.page,'Диагностика');await h.page.getByLabel('Разрешённый маршрут').selectOption('DE-DIRECT');await expect(h.page.getByRole('button',{name:'Проверить с сервера'})).toBeDisabled();
    assert.equal(h.calls.filter(call=>call.method!=='GET').length,0);assert.deepEqual(h.errors,[]);
  }finally{await h.context.close();}
});
test('superadmin creates server, direct route, fixed RU relay and group',async()=>{
  const h=await open();const {page}=h;try{
    await tab(page,'Серверы');await page.getByRole('button',{name:'Добавить сервер'}).click();let dialog=page.getByRole('dialog');
    await dialog.getByLabel('Название *',{exact:true}).fill('DE3');await dialog.getByLabel('Код страны *',{exact:true}).fill('DE');await dialog.getByLabel('Адрес *',{exact:true}).fill('de3.example.test');await dialog.getByLabel('TLS / REALITY SNI').fill('de3.example.test');
    await expect(dialog.getByLabel('Ссылка на секрет (запись)',{exact:true})).toHaveAttribute('type','password');
    await dialog.getByRole('button',{name:'Сохранить',exact:true}).click();await expect(dialog).toHaveCount(0);
    assert.ok(h.state.servers.some(item=>item.name==='DE3'));assert.ok(h.calls.find(call=>call.method==='POST'&&call.path===prefix+'/servers').body.roles.includes('entry'));
    await tab(page,'Маршруты');await page.getByRole('button',{name:'Создать маршрут',exact:true}).click();dialog=page.getByRole('dialog');
    await dialog.getByLabel('Название *',{exact:true}).fill('DE-DIRECT-UI');await dialog.getByLabel('Входной сервер *',{exact:true}).selectOption('DE1');await expect(dialog.getByLabel('Страна выхода',{exact:true})).toHaveValue('DE');await dialog.getByRole('button',{name:'Сохранить',exact:true}).click();await expect(dialog).toHaveCount(0);
    await page.getByRole('button',{name:'Создать маршрут',exact:true}).click();dialog=page.getByRole('dialog');await dialog.getByLabel('Название *',{exact:true}).fill('DE-RU-UI');await dialog.getByLabel('Тип маршрута').selectOption('ru_relay');await dialog.getByLabel('Входной сервер *',{exact:true}).selectOption('RU1');await dialog.getByLabel('Фиксированный выходной сервер *',{exact:true}).selectOption('DE1');await dialog.getByLabel('DE-RU2 · RU2 → DE1',{exact:true}).check();await dialog.getByText('Разрешить автоматическое переключение только',{exact:false}).click();await dialog.getByRole('button',{name:'Сохранить',exact:true}).click();await expect(dialog).toHaveCount(0);
    const saved=h.state.routes.find(item=>item.name==='DE-RU-UI');assert.equal(saved.exit_node_id,'DE1');assert.equal(saved.entry_node_id,'RU1');assert.deepEqual(saved.fallback_route_ids,['DE-RU2']);assert.equal(saved.auto_failover,true);
    await tab(page,'Группы');await page.getByRole('button',{name:'Создать группу'}).click();dialog=page.getByRole('dialog');await dialog.getByLabel('Название *',{exact:true}).fill('Pilot');await dialog.getByLabel('ID пользователей',{exact:true}).fill('u1\nu2\nu1');await dialog.getByRole('button',{name:'Сохранить',exact:true}).click();await expect(dialog).toHaveCount(0);assert.deepEqual(h.state.groups[0].user_ids,['u1','u2']);assert.deepEqual(h.errors,[]);
  }finally{await h.context.close();}
});
test('assignment preview is invalidated by edits and apply can be rolled back',async()=>{
  const h=await open();const {page}=h;try{
    await tab(page,'Назначения');await page.getByRole('button',{name:'Назначить маршрут'}).click();const dialog=page.getByRole('dialog');
    await dialog.getByLabel('ID пользователей *',{exact:true}).fill('u1\nu2');await dialog.getByLabel('Страна выхода *',{exact:true}).selectOption('DE');await dialog.getByLabel('Маршрут *',{exact:true}).selectOption('DE-DIRECT');await dialog.getByRole('button',{name:'Предпросмотр изменений'}).click();await expect(dialog.getByRole('button',{name:'Применить назначения'})).toBeVisible();assert.equal(h.calls.filter(call=>call.path.endsWith('/assignments/apply')).length,0);
    await dialog.getByLabel('Маршрут *',{exact:true}).selectOption('DE-RU2');await expect(dialog.getByRole('button',{name:'Применить назначения'})).toHaveCount(0);await dialog.getByRole('button',{name:'Предпросмотр изменений'}).click();await dialog.getByRole('button',{name:'Применить назначения'}).click();await expect(dialog).toHaveCount(0);
    const previews=h.calls.filter(call=>call.path.endsWith('/assignments/preview'));assert.equal(previews.length,2);assert.equal(previews[1].body.route_id,'DE-RU2');
    await tab(page,'История');await page.getByRole('button',{name:'Откатить',exact:true}).click();await page.getByRole('dialog').getByRole('button',{name:'Подтвердить изменение'}).click();await expect(page.getByRole('dialog')).toHaveCount(0);assert.ok(h.calls.some(call=>call.path.endsWith('/assignments/rollback')));assert.deepEqual(h.errors,[]);
  }finally{await h.context.close();}
});
test('diagnostic report requires consent and contains only ASN and structured stages',async()=>{
  const h=await open({width:390});const {page}=h;try{
    await tab(page,'Диагностика');await page.getByLabel('Разрешённый маршрут').selectOption('DE-DIRECT');await expect(page.getByRole('button',{name:'Сохранить результат испытания'})).toBeDisabled();await page.getByRole('button',{name:'Проверить с сервера'}).click();await expect(page.getByText('Полученный результат')).toBeVisible();
    await page.getByLabel('ASN оператора (необязательно)').fill('12389');await page.getByLabel('Проверенный этап').selectOption('vpn_handshake');await page.getByText('Пользователь согласился на передачу',{exact:false}).click();await page.getByRole('button',{name:'Сохранить результат испытания'}).click();
    await expect.poll(()=>h.calls.filter(call=>call.path.endsWith('/diagnostics/results')).length).toBe(1);const report=h.calls.find(call=>call.path.endsWith('/diagnostics/results')).body;assert.deepEqual(report,{route_id:'DE-DIRECT',operator_asn:12389,network_type:'cellular',consent:true,stages:{vpn_handshake:{status:'error'}}});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.getByText('Результат испытания сохранён.',{exact:true}).waitFor({state:'hidden'});await page.evaluate(()=>window.scrollTo(0,0));await mkdir(resolve(root,'verification/infrastructure'),{recursive:true});await page.screenshot({path:resolve(root,'verification/infrastructure/mobile-diagnostics.png'),fullPage:true});
    await page.setViewportSize({width:1440,height:1050});await tab(page,'Обзор');await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:resolve(root,'verification/infrastructure/desktop-overview.png'),fullPage:true});assert.deepEqual(h.errors,[]);
  }finally{await h.context.close();}
});
test('service monitor distinguishes unverified CAPTCHA and queues only a registered service',async()=>{
  const h=await open();try{
    await tab(h.page,'Сервисы PINNED_RU');
    await expect(h.page.getByText('На связи',{exact:true})).toBeVisible();
    const wb=h.page.getByRole('row').filter({has:h.page.getByText('Wildberries',{exact:true})});
    await expect(wb.getByRole('cell').nth(2)).toContainText('Профиль не проверен');
    await expect(wb.getByText('CAPTCHA / защита от ботов',{exact:true})).toBeVisible();
    await wb.getByRole('button',{name:'Поставить в очередь'}).click();
    await expect.poll(()=>h.calls.filter(call=>call.path.endsWith('/services/wildberries/check')).length).toBe(1);
    const call=h.calls.find(call=>call.path.endsWith('/services/wildberries/check'));
    assert.equal(call.method,'POST');assert.deepEqual(call.body,{});assert.equal(call.authorization,'Bearer test-admin');
    await tab(h.page,'Расписание');await expect(h.page.getByLabel('AUTO_RU').locator('option[value=enforce]')).toHaveJSProperty('disabled',true);
    await tab(h.page,'Выходные IP');await expect(h.page.getByText('193.106.175.39',{exact:true})).toBeVisible();
    await expect(h.page.getByRole('button',{name:'Исключить этот IP'})).toBeDisabled();
    await h.page.getByLabel('Причина административного изменения').fill('Подтверждено оператором');
    await h.page.getByRole('button',{name:'Исключить этот IP'}).click();
    await expect.poll(()=>h.calls.filter(call=>call.path.endsWith('/health/admin')).length).toBe(1);
    assert.deepEqual(h.calls.find(call=>call.path.endsWith('/health/admin')).body,{service_id:'ozon',egress_id:'RU3',exit_ip:'193.106.175.39',denied:true,reason:'Подтверждено оператором'});
    assert.deepEqual(h.errors,[]);
  }finally{await h.context.close();}
});
test('support cannot mutate service checks, dependencies or monitor settings',async()=>{
  const h=await open({role:'support'});try{
    await tab(h.page,'Сервисы PINNED_RU');
    await expect(h.page.getByRole('button',{name:'Поставить в очередь'}).first()).toBeDisabled();
    await tab(h.page,'Расписание');await expect(h.page.getByLabel('Браузерный мониторинг')).toBeDisabled();
    await expect(h.page.getByRole('button',{name:'Сохранить настройки'})).toBeDisabled();
    await tab(h.page,'Зависимости');await expect(h.page.getByRole('button',{name:'Добавить кандидата'})).toBeDisabled();
    assert.equal(h.calls.filter(call=>call.method!=='GET').length,0);assert.deepEqual(h.errors,[]);
  }finally{await h.context.close();}
});
