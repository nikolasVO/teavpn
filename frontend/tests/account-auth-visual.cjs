// Browser fixtures only: no live credentials, messages, orders or VPN changes.
const {chromium,webkit}=require('../../desktop/node_modules/playwright');
const assert=require('node:assert/strict');const fs=require('node:fs/promises');const path=require('node:path');
const origin=process.env.TEAVPN_VISUAL_URL||'http://127.0.0.1:3185';
const output=path.resolve(__dirname,'../screenshots/account-auth');const checks=[];const errors=[];
const uid='11111111-1111-4111-8111-111111111111',did='22222222-2222-4222-8222-222222222222';
const requestId='mra_'+'A'.repeat(24),googleId='gga_'+'B'.repeat(24),nonce='N'.repeat(43);
const exp=()=>new Date(Date.now()+600000).toISOString();
function token(native=false){const encode=v=>Buffer.from(JSON.stringify(v)).toString('base64url');return encode({alg:'HS256',typ:'JWT'})+'.'+encode({sub:uid,role:'user',iss:'teavpn',aud:'teavpn-clients',iat:Math.floor(Date.now()/1000),exp:Math.floor(Date.now()/1000)+3600,...(native?{mobile_sid:'mbs_'+'s'.repeat(43)}:{})})+'.synthetic-signature';}
const user={id:uid,first_name:'Тестовый участник',name:'Тестовый участник',email:'fixture@example.test'};
const account={user,profiles:[{id:'fixture-profile',name:'Домашняя сеть',status:'active',expires_at:null,traffic_used_bytes:1024,traffic_limit_bytes:null}],subscription:{status:'active',plan_name:'MAX',lifetime:true,expires_at:null,device_limit:2,traffic_used_bytes:1024,traffic_limit_bytes:null},devices:[],servers:[],requires_session_upgrade:false};
const check=(name,value)=>{assert.ok(value,name);checks.push(name);};
async function setup(context,{google=false,telegram=false,handoff=false}={}){
 const state={approve:false,confirmed:false,googleComplete:0,googleLinked:false,start:0};
 await context.addInitScript(({telegram,handoff,requestId})=>{
  if(telegram)window.Telegram={WebApp:{initData:handoff?'start_param=mobile_'+requestId+'&auth_date=1&hash=fixture':'user=fixture&auth_date=1&hash=fixture',initDataUnsafe:{user:{id:123}},colorScheme:'dark',themeParams:{},ready(){},expand(){},onEvent(){},offEvent(){},HapticFeedback:{impactOccurred(){},notificationOccurred(){},selectionChanged(){}},BackButton:{show(){},hide(){},onClick(){},offClick(){}},MainButton:{show(){},hide(){},enable(){},onClick(){},offClick(){},setText(){return this;}}}};
 },{telegram,handoff,requestId});
 await context.route('https://accounts.google.com/gsi/client',route=>route.fulfill({contentType:'text/javascript',body:`window.google={accounts:{id:{initialize(c){window.fixtureGoogle=c},renderButton(el){const b=document.createElement('button');b.textContent='Продолжить с Google';b.dataset.testid='google-sdk-button';b.style.cssText='height:44px;padding:8px 18px;border:1px solid #999';b.onclick=()=>window.fixtureGoogle.callback({credential:'synthetic-google-credential-'+ 'x'.repeat(100)});el.appendChild(b)},cancel(){}}}};`}));
 await context.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({body:'',contentType:'text/javascript'}));
 await context.route('**/api/**',async route=>{
  const req=route.request(),url=new URL(req.url());const p=url.pathname;let body={},status=200;
  if(p==='/api/auth/providers')body={telegram:{enabled:true},google:{enabled:google}};
  else if(p==='/api/mobile/v1/auth/telegram/start'){state.start++;body={request_id:requestId,device_code:'mdd_'+'d'.repeat(43),verification_url:'https://vpntea.store/api/mobile/v1/auth/telegram/open/'+requestId,expires_at:exp(),user_code:'AAAA-BBBB',purpose:'user',interval:3};}
  else if(p==='/api/mobile/v1/auth/telegram/poll')body=state.approve?{status:'approved',token:token(true),user,expires_at:exp(),device_id:did}:{status:'pending'};
  else if(p==='/api/auth/login-email'||p==='/api/auth/telegram')body={token:token(),user};
  else if(p==='/api/mobile/v1/account')body=account;
  else if(p==='/api/user/certificates'||p==='/api/user/orders'||p==='/api/plans')body=[];
  else if(p==='/api/router/v1/account/devices')body={devices:[]};
  else if(p==='/api/auth/google/link')body={linked:state.googleLinked};
  else if(p.endsWith('/google/start')||p.endsWith('/google/link/start'))body={request_id:googleId,client_id:'123456-synthetic.apps.googleusercontent.com',nonce,expires_at:exp()};
  else if(p==='/api/auth/google/complete'||p==='/api/auth/google/link/complete'){
   const data=req.postDataJSON();check('Google proof stays in request body',data.request_id===googleId&&data.code_verifier.length>=43&&data.credential.startsWith('synthetic-google-credential'));
   check('Google identity never leaks into URL',!req.url().includes(data.credential)&&!req.url().includes(data.code_verifier));
   if(p.includes('/link/')){state.googleLinked=true;body={linked:true};}else{state.googleComplete++;body={token:token(),user};}
  }else if(p==='/api/mobile/v1/auth/telegram/request/'+requestId)body={request_id:requestId,user_code:'AAAA-BBBB',device_name:'TeaVPN Web',platform:'web',status:'pending',expires_at:exp(),purpose:'user'};
  else if(p==='/api/mobile/v1/auth/telegram/confirm'){const d=req.postDataJSON();check('Telegram consent and entered code required',d.consent===true&&d.user_code==='AAAA-BBBB');state.confirmed=true;body={confirmed:true};}
  else if(p.startsWith('/api/mobile/v1/devices/')&&req.method()==='DELETE')body={revoked:true};
  else{errors.push('Unexpected fixture route '+req.method()+' '+p);status=404;body={detail:'Fixture missing'};}
  await route.fulfill({status,contentType:'application/json',headers:{'Cache-Control':'no-store'},body:JSON.stringify(body)});
 });return state;
}
async function noOverflow(page,label){check(label,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));}
async function run(name,engine){
 const browser=await engine.launch({headless:true,...(name==='chrome'?{channel:'chrome'}:{})});
 try{
  for(const width of [320,390,768,1440])for(const theme of ['dark','light']){
   const context=await browser.newContext({viewport:{width,height:900},reducedMotion:'reduce'});const state=await setup(context);
   await context.addInitScript(theme=>localStorage.setItem('vpnbrand:theme',theme),theme);
   const p=await context.newPage();p.on('pageerror',e=>errors.push(e.message));await p.goto(origin+'/login');await p.getByTestId('login-method-bot').waitFor();
   await noOverflow(p,`${name}/${width}/${theme} login no overflow`);
   check(`${name}/${width}/${theme} Google honestly unavailable`,await p.getByTestId('login-method-google').isDisabled());
   check(`${name}/${width}/${theme} shared font`,(await p.getByRole('heading',{name:/С возвращением/}).evaluate(el=>getComputedStyle(el).fontFamily)).includes('JetBrains'));
   if(name==='chrome'&&[390,1440].includes(width))await p.screenshot({path:path.join(output,`login-${width}-${theme}.png`),fullPage:true});
   await p.getByTestId('login-method-bot').click();await p.getByTestId('telegram-user-code').waitFor();
   await noOverflow(p,`${name}/${width}/${theme} Telegram wait no overflow`);
   check(`${name}/${width}/${theme} request visible code`,(await p.getByTestId('telegram-user-code').innerText()).includes('AAAA-BBBB'));
   if(name==='chrome'&&width===390&&theme==='dark')await p.screenshot({path:path.join(output,'telegram-wait-390-dark.png'),fullPage:true});
   state.approve=true;await p.getByTestId('dashboard-layout').waitFor({timeout:12000});await p.getByTestId('dashboard-user-name').waitFor();
   await noOverflow(p,`${name}/${width}/${theme} signed-in cabinet no overflow`);
   check(`${name}/${width}/${theme} theme persists after login`,await p.locator('html').evaluate(el=>el.classList.contains('dark'))===(theme==='dark'));
   if(name==='chrome'&&[390,1440].includes(width))await p.screenshot({path:path.join(output,`dashboard-${width}-${theme}.png`),fullPage:true});
   if(width<780){await p.getByTestId('bottom-nav-more').click();await p.keyboard.press('Escape');check(`${name}/${width}/${theme} menu Escape focus`,await p.getByTestId('bottom-nav-more').evaluate(el=>el===document.activeElement));}
   await context.close();
  }
  {
   const context=await browser.newContext({viewport:{width:390,height:844}});await setup(context);const p=await context.newPage();await p.goto(origin+'/dashboard/routers');await p.waitForURL('**/login?redirect=*');await p.getByTestId('login-method-email').click();await p.getByTestId('login-email-input').fill('fixture@example.test');await p.getByTestId('login-password-input').fill('fixture-password');await p.getByTestId('login-email-submit').click();await p.waitForURL('**/dashboard/routers');check(name+' email preserves return destination',true);await context.close();
  }
  {
   const context=await browser.newContext({viewport:{width:390,height:844}});const state=await setup(context,{google:true});const p=await context.newPage();await p.goto(origin+'/login');await p.getByTestId('login-method-google').click();await p.getByTestId('google-sdk-button').click();await p.getByTestId('dashboard-user-name').waitFor();check(name+' Google reaches real cabinet contract',state.googleComplete===1);
   check(name+' provider credentials are not persisted',!(await p.evaluate(()=>JSON.stringify({...localStorage,...sessionStorage}))).includes('synthetic-google-credential'));
   await p.goto(origin+'/dashboard/settings');await p.getByRole('button',{name:/ПРИВЯЗАТЬ GOOGLE/}).click();await p.getByTestId('google-sdk-button').click();await p.getByText('[ ✓ ] Google привязан к вашему аккаунту.').waitFor();check(name+' Google explicit linking retains customer',state.googleLinked);await context.close();
  }
  {
   const context=await browser.newContext({viewport:{width:390,height:844}});const state=await setup(context,{telegram:true,handoff:true});const p=await context.newPage();await p.goto(origin+'/?tgWebAppStartParam=mobile_'+requestId);await p.getByTestId('telegram-handoff').waitFor();
   check(name+' Main App root reaches branded confirmation',await p.getByTestId('auth-shell').count()===1&&new URL(p.url()).pathname==='/tg');
   await p.locator('#handoff-code').fill('AAAA-BBBB');const confirm=p.getByRole('button',{name:/ПОДТВЕРДИТЬ ВХОД/});check(name+' confirmation requires consent',await confirm.isDisabled());await p.getByRole('checkbox').check();await confirm.click();await p.getByRole('heading',{name:'Вход подтверждён'}).waitFor();check(name+' explicit Telegram handoff confirms',state.confirmed);
   await noOverflow(p,name+' Telegram confirmation no overflow');if(name==='chrome')await p.screenshot({path:path.join(output,'telegram-confirmed-390.png'),fullPage:true});await context.close();
  }
  {
   const context=await browser.newContext({viewport:{width:390,height:844}});await setup(context,{telegram:true});const p=await context.newPage();await p.goto(origin+'/#tgWebAppData=fixture');await p.getByTestId('dashboard-user-name').waitFor();check(name+' signed Telegram entry uses same cabinet',await p.getByTestId('dashboard-layout').count()===1);await context.close();
  }
 }finally{await browser.close();}
}
(async()=>{await fs.mkdir(output,{recursive:true});try{await run('chrome',chromium);await run('webkit',webkit);check('no runtime or unhandled API errors',errors.length===0);}finally{await fs.writeFile(path.join(output,'verification.json'),JSON.stringify({checks,errors},null,2));}console.log(JSON.stringify({passed:checks.length,errors},null,2));})().catch(e=>{console.error(e);process.exitCode=1;});
