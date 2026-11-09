import { createAppStore, SERVERS, selectedServer, formatDuration, type Route, type StorageLike } from '../../../desktop/src/core/model';
import { nextFocus, remoteKey } from './focus';
import { detectPlatform, PLATFORMS, type Platform } from './platform';
import './styles.css';
import { terminalArt, teaMark, countryCode } from './terminal';

// Access storage inside each method: some TV engines throw even on property access.
const storage: StorageLike = {
  getItem: () => localStorage.getItem('tea.tv.offline.v1'),
  setItem: (_key, value) => localStorage.setItem('tea.tv.offline.v1', value),
  removeItem: () => localStorage.removeItem('tea.tv.offline.v1'),
};
const store = createAppStore(storage);
const root = document.getElementById('app')!;
const hostPlatform = detectPlatform(navigator.userAgent);
let platform: Platform = hostPlatform;
let dialog: 'exit' | 'reset' | null = null;
let previousRoute = '';
let beforeDialog = '';
const icon = (name: string) => {
  const paths: Record<string, string> = {
    home: '<path d="m3 10 9-7 9 7v10H3z"/><path d="M9 20v-7h6v7"/>',
    globe: '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
    router: '<rect x="3" y="13" width="18" height="7" rx="2"/><path d="M6 13V5m12 8V5M7 17h1m3 0h1M8 6a6 6 0 0 1 8 0"/>',
    settings: '<path d="M3 6h18M3 12h18M3 18h18"/><circle cx="8" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="8" cy="18" r="2"/>',
    power: '<path d="M12 3v9m-6-7a9 9 0 1 0 12 0"/>',
    shield: '<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6z"/><path d="m8 12 3 3 5-6"/>',
    arrow: '<path d="M5 12h14m-6-6 6 6-6 6"/>',
  };
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] ?? paths.shield}</svg>`;
};
function button(id: string, text: string, action: string, cls = '', extra = '') {
  return `<button data-focus="${id}" data-action="${action}" class="${cls}" ${extra}>${text}</button>`;
}
const statusLabels = {disconnected:'Демо остановлено',connecting:'Запускаем сценарий…',demoActive:'Демо запущено',error:'Ошибка в тестовом сценарии',offline:'Тест: сеть недоступна'};
function home() {
  const state = store.getSnapshot();
  const server = selectedServer(state);
  const phase = state.connection.phase;
  const running = phase === 'demoActive' || phase === 'connecting';
  return `<section class="home-grid">
    <div class="connection-panel"><div class="connection-heading"><h1>VPN</h1><span class="eyebrow">[ ДЕМО ]</span></div>${terminalArt('globe')}
      <p class="intro">// Локальный сценарий</p>
      <div class="power-row"><span class="status-square ${running ? 'running' : ''}" aria-hidden="true">${running ? '■' : '□'}</span><div><h2 role="status">${statusLabels[phase]}</h2><p id="duration">${phase === 'demoActive' ? '00:00:00' : 'Без подключения к серверу'}</p></div>
      </div><p class="connection-note">Демоверсия не создаёт VPN-туннель.</p>
      ${button('home-location',`<span class="country-code" aria-hidden="true">${countryCode(server.id)}</span><span><small>${state.settings.autoServer ? 'Автоматический выбор · пример' : 'Локация для демо'}</small><strong>${server.countryRu}</strong><span>${server.cityRu}</span></span>${icon('arrow')}`,'nav:servers','location-button')}
      ${button('power',`[ ${running ? 'ОСТАНОВИТЬ ДЕМО' : 'ЗАПУСТИТЬ ДЕМО'} ]`,'power',`primary connect-button ${running ? 'running' : ''}`,`aria-label="${running ? 'Остановить демо' : 'Запустить демо'}"`)}
    </div>
    <div class="side-cards"><article class="feature-card"><span class="eyebrow">[ ДОМАШНЯЯ СЕТЬ ]</span>${terminalArt('router')}<h2>Роутер</h2><p>Для телевизоров и проекторов с закрытой системой.</p>${button('home-router','Как это работает '+icon('arrow'),'nav:help','text-button')}</article>
      <article class="small-card"><span class="status-dot"></span><div><strong>Локальный режим</strong><p>Можно проверить интерфейс и настройки без аккаунта.</p></div></article></div>
  </section>`;
}
function servers() {
  const state = store.getSnapshot();
  return `<div class="page-heading"><div class="eyebrow">ЛОКАЦИИ</div><h1>Регион</h1><p>Примеры серверов. Доступность и задержка сейчас не измеряются.</p></div>
    <div class="server-grid">${button('server-auto',`${icon('globe')}<strong>Автоматически</strong><span>Для демо: Нидерланды</span><b>${state.settings.autoServer ? 'Выбрано' : 'Выбрать'}</b>`,'server:auto',`server-card ${state.settings.autoServer?'selected':''}`)}
      ${SERVERS.map(server=>button(`server-${server.id}`,`<span class="country-code" aria-hidden="true">${countryCode(server.id)}</span><strong>${server.countryRu}</strong><span>${server.cityRu}</span><b>${!state.settings.autoServer && state.settings.selectedServerId === server.id ? 'Выбрано' : 'Локация для демо'}</b>`,`server:${server.id}`,`server-card ${!state.settings.autoServer && state.settings.selectedServerId === server.id ? 'selected':''}`)).join('')}</div>`;
}
function router() {
  const info = PLATFORMS[platform];
  return `<div class="page-heading"><div class="eyebrow">ТЕЛЕВИЗОРЫ И ПРОЕКТОРЫ</div><h1>Роутер</h1><p>Выберите систему вашего устройства.</p></div>
    <div class="platforms">${(Object.keys(PLATFORMS) as Platform[]).map(value=>button(`platform-${value}`,PLATFORMS[value].name,`platform:${value}`,`pill ${platform===value?'selected':''}`)).join('')}</div>
    <div class="router-layout"><article class="guide-card">${terminalArt('router')}<h2>${info.name}</h2><p>${info.detail}</p><div class="route-diagram"><span>ТВ / проектор</span><b>→</b><span>Роутер</span><b>→</b><span>VPN-сервер</span></div><small>Схема будущего подключения. Сейчас туннель не создан.</small></article>
    <ol class="steps">${info.steps.map((step,i)=>`<li><b>0${i+1}</b><p>${step}</p></li>`).join('')}</ol></div>`;
}
function settings() {
  const state = store.getSnapshot();
  const toggle = (id: string, title: string, description: string, checked: boolean) => button(id,`<span><strong>${title}</strong><small>${description}</small></span><span class="switch ${checked?'on':''}" aria-hidden="true"></span>`,id,'setting',`role="switch" aria-checked="${checked}"`);
  return `<div class="page-heading"><div class="eyebrow">ПАРАМЕТРЫ</div><h1>Настройки</h1><p>Настройки сохраняются на этом устройстве.</p></div><div class="settings-grid"><div class="settings-list">
    ${toggle('theme','Светлая тема','Тот же TEA VPN, больше света',state.settings.theme==='light')}
    ${toggle('auto-server','Автоматический выбор','Пример без измерения скорости',state.settings.autoServer)}
    ${button('demo-settings','<span><strong>Тестовые состояния</strong><small>Доступ, ошибка, отсутствие сети</small></span>'+icon('arrow'),'nav:subscription','setting')}
    ${button('reset','<span><strong>Сбросить настройки</strong><small>Вернуть оформление и выбор локации</small></span>'+icon('arrow'),'reset','setting')}
    </div><article class="guide-card"><span class="tile-icon">${icon('shield')}</span><h2>Только на устройстве</h2><p>Здесь не нужны пароль, ключ VPN или данные банковской карты.</p><p>Авторизация и привязка телевизора появятся после подключения серверной части.</p><small>TEA VPN TV · 0.1.0 · offline</small></article></div>`;
}
function scenarios() {
  const state=store.getSnapshot();
  return `<div class="page-heading"><div class="eyebrow">ПРОВЕРКА ЛОГИКИ</div><h1>Тестовые состояния</h1><p>Это локальные примеры. Они не подтверждают подписку или состояние интернета.</p></div><div class="scenario-columns"><section><h2>Пример доступа</h2>
    ${([['active','Активен'],['expired','Истёк'],['none','Без подписки']] as const).map(([key,label])=>button(`access-${key}`,label,`access:${key}`,`choice ${state.access===key?'selected':''}`,`aria-pressed="${state.access===key}"`)).join('')}
    </section><section><h2>Сценарий запуска</h2>${([['normal','Обычный'],['error','Ошибка подключения'],['offline','Нет сети']] as const).map(([key,label])=>button(`scenario-${key}`,label,`scenario:${key}`,`choice ${state.scenario===key?'selected':''}`,`aria-pressed="${state.scenario===key}"`)).join('')}</section></div><p class="footnote">После изменения запустите демо на главном экране. Доступ «Истёк» и «Без подписки» блокирует запуск.</p>${button('scenario-home','На главный экран '+icon('arrow'),'nav:home','primary')}`;
}
function welcome() {
  return `<div class="welcome"><span class="eyebrow">TEA VPN · TV</span>${terminalArt('globe')}<h1>TeaVPN <span>// TV</span></h1><p>Телевизоры, проекторы и домашняя сеть.<br>Один стиль. Простое управление пультом.</p><div class="welcome-actions">${button('enter','Открыть локальную демоверсию '+icon('arrow'),'enter','primary')}</div><div class="welcome-note">Без аккаунта и сервера. VPN-туннель не создаётся.</div></div>`;
}
function modal() {
  const permission=store.getSnapshot().route==='permission';
  if (!dialog && !permission) return '';
  let title='Выйти из демо?', body='Тестовый сценарий остановится. Настройки сохранятся.', action='exit-confirm', confirm='Выйти';
  if(dialog==='reset') {title='Вернуть начальные настройки?';body='Оформление и локация будут сброшены. Демо остановится.';action='reset-confirm';confirm='Сбросить';}
  if(permission) {title='Это локальная демонстрация';body='Кнопка проверяет состояния интерфейса. Сеть устройства не изменится, IP не скрывается, трафик не шифруется этим приложением.';action='accept';confirm='Понятно, запустить демо';}
  return `<div class="scrim"><section class="dialog" role="dialog" aria-modal="true" aria-labelledby="dialog-title"><span class="tile-icon">${icon('shield')}</span><h2 id="dialog-title">${title}</h2><p>${body}</p><div class="dialog-actions">${button('cancel','Отмена','cancel','secondary')}${button('confirm',confirm,action,'primary')}</div></section></div>`;
}
function render() {
  const state=store.getSnapshot();
  const active=(document.activeElement as HTMLElement | null)?.dataset.focus;
  const routeChanged=previousRoute!==state.route;
  previousRoute=state.route;
  document.documentElement.dataset.theme=state.settings.theme==='light'?'light':'dark';
  const primaryRoute=state.route==='servers'||state.route==='permission'?'home':state.route==='subscription'?'settings':state.route;
  const nav: [Route,string,string][] = [['home','VPN','home'],['help','Роутер','router'],['settings','Настройки','settings']];
  const content=state.route==='welcome'?welcome():state.route==='servers'?servers():state.route==='help'?router():state.route==='settings'?settings():state.route==='subscription'?scenarios():home();
  root.innerHTML=`<div class="shell"><header><div class="brand">${teaMark}<span>TeaVPN<small>// TV</small></span></div><div class="header-note"><span class="status-dot"></span> [ ЛОКАЛЬНОЕ ДЕМО ]</div></header>
    ${state.inDemo?`<nav aria-label="Основная навигация">${nav.map(([route,title,name])=>button(`nav-${route}`,icon(name)+title,`nav:${route}`,`nav-item ${primaryRoute===route?'active':''}`,primaryRoute===route?'aria-current="page"':'')).join('')}</nav>`:''}
    <main>${content}</main><footer><span><kbd>↑ ↓ ← →</kbd> Выбор <kbd>OK</kbd> Открыть <kbd>Назад</kbd> Вернуться</span><span>${state.storageError?'Настройки доступны только до закрытия':'TEA VPN · TV & HOME'}</span></footer></div>${modal()}`;
  const buttons=controls();
  const target = buttons.find(node=>node.dataset.focus===active && !routeChanged) ??
    (document.querySelector('.dialog [data-focus="cancel"]') as HTMLElement | null) ??
    (document.querySelector('main [data-focus="power"]') as HTMLElement | null) ??
    (document.querySelector('main button') as HTMLElement | null) ?? buttons[0];
  target?.focus({preventScroll:true});
}
function controls(): HTMLElement[] {
  return Array.from(document.querySelectorAll<HTMLElement>(document.querySelector('.dialog')?'.dialog button':'button')).filter(node=>!node.hasAttribute('disabled') && node.getBoundingClientRect().width>0);
}
function back() {
  if(dialog) {dialog=null;render();document.querySelector<HTMLElement>(`[data-focus="${beforeDialog}"]`)?.focus();return;}
  const state=store.getSnapshot();
  if(state.route==='permission') {store.back();return;}
  if(state.route==='welcome') {exitPlatform();return;}
  if(state.route!=='home') {store.navigate('home');return;}
  beforeDialog=(document.activeElement as HTMLElement)?.dataset.focus ?? 'power';
  dialog='exit';render();
}
function exitPlatform() {
  const host = window as unknown as {tizen?:{application:{getCurrentApplication():{exit():void}}};webOS?:{platformBack?:()=>void}};
  try {
    if(hostPlatform==='tizen' && host.tizen) host.tizen.application.getCurrentApplication().exit();
    else if(hostPlatform==='webos' && host.webOS?.platformBack) host.webOS.platformBack();
    else if(hostPlatform==='webos') window.close();
  } catch { /* Stay on the welcome screen when platform exit is unavailable. */ }
}
function act(action: string) {
  const [type,value]=action.split(':');
  if(type==='nav') store.navigate(value as Route);
  else if(type==='enter') store.enterDemo();
  else if(type==='power') store.requestConnection();
  else if(type==='accept') store.acceptExplanation();
  else if(type==='cancel') back();
  else if(type==='server') store.selectServer(value==='auto'?null:value!);
  else if(type==='theme') store.updateSettings({theme:store.getSnapshot().settings.theme==='light'?'dark':'light'});
  else if(type==='auto-server') store.updateSettings({autoServer:!store.getSnapshot().settings.autoServer});
  else if(type==='platform' && value && value in PLATFORMS) {platform=value as Platform;render();}
  else if(type==='access') store.setAccess(value as 'active'|'expired'|'none');
  else if(type==='scenario') store.setScenario(value as 'normal'|'error'|'offline');
  else if(type==='reset') {beforeDialog='reset';dialog='reset';render();}
  else if(type==='reset-confirm') {dialog=null;store.resetSettings();}
  else if(type==='exit-confirm') {dialog=null;store.disconnect();store.logout();exitPlatform();}
}
root.addEventListener('click', event=>{
  const target=(event.target as Element).closest<HTMLButtonElement>('button[data-action]');
  if(target && (!document.querySelector('.dialog') || target.closest('.dialog'))) act(target.dataset.action!);
});
document.addEventListener('keydown', event=>{
  // External keyboards must stay in the same modal as a remote control.
  if(event.key==='Tab' && document.querySelector('.dialog')) {
    event.preventDefault();
    const nodes=controls();
    const current=nodes.indexOf(document.activeElement as HTMLElement);
    const next=current<0 ? (event.shiftKey?nodes.length-1:0) : (current+(event.shiftKey?-1:1)+nodes.length)%nodes.length;
    nodes[next]?.focus();
    return;
  }
  const key=remoteKey(event.key,event.keyCode);
  if(!key) return;
  event.preventDefault();
  if(key==='back') {back();return;}
  if(key==='ok') {if(!event.repeat) (document.activeElement as HTMLElement)?.click();return;}
  const nodes=controls();
  const next=nextFocus(nodes.map(node=>{const rect=node.getBoundingClientRect();return{id:node.dataset.focus!,x:rect.x,y:rect.y,width:rect.width,height:rect.height};}), (document.activeElement as HTMLElement)?.dataset.focus ?? '',key);
  const node=nodes.find(item=>item.dataset.focus===next);
  node?.focus();
  node?.scrollIntoView({block:'nearest',inline:'nearest'});
});
document.addEventListener('visibilitychange',()=>{if(document.hidden) store.disconnect();});
window.addEventListener('pagehide',()=>store.disconnect());
store.subscribe(render);
setInterval(()=>{
  const state=store.getSnapshot();
  const node=document.getElementById('duration');
  if(node && state.connection.phase==='demoActive' && state.connection.startedAt!==null) node.textContent=formatDuration((Date.now()-state.connection.startedAt)/1000);
},1000);
render();
