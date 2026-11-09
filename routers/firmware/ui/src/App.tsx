import { DotGlobe, DotRouter, TeaMark } from './TerminalArt';
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { api, ApiError, isDemo, normalizeDomain, type Bootstrap, type RouterStatus, type VpnState, type WifiSecurity, type WifiUpdate } from './api';
import Advanced from './Advanced';

type Tab = 'status' | 'devices' | 'settings' | 'advanced' | 'vpn';
const tabs: { id: Tab; label: string }[] = [
  { id: 'status', label: 'Статус' }, { id: 'devices', label: 'Устройства' }, { id: 'settings', label: 'Настройки' },
  { id: 'advanced', label: 'Дополнительно' }, { id: 'vpn', label: 'TeaVPN' },
];
function Icon({ name, size = 24 }: { name: string; size?: number }) {
  const paths: Record<string, ReactNode> = {
    globe: <><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18Z"/></>,
    router: <><rect x="3" y="12" width="18" height="7" rx="1.5"/><path d="M6 12V4m12 8V4M6 16h.01M9 16h.01M18 16h.01"/></>,
    laptop: <><rect x="5" y="4" width="14" height="12" rx="1"/><path d="M2 20h20l-3-4H5Z"/></>,
    shield: <><path d="m12 2 8 3v6c0 5-3.5 8.5-8 11-4.5-2.5-8-6-8-11V5Z"/><path d="m8 12 3 3 5-6"/></>,
    wifi: <><path d="M2 8c5.5-5.4 14.5-5.4 20 0M5.5 11.5a9.2 9.2 0 0 1 13 0M9 15a4.2 4.2 0 0 1 6 0"/><circle cx="12" cy="19" r=".75"/></>,
    arrow: <path d="m9 5 7 7-7 7"/>,
    check: <path d="m5 12 4 4L19 6"/>,
    refresh: <><path d="M20 10a8 8 0 1 0 0 5M20 3v7h-7"/></>,
    close: <path d="m6 6 12 12M18 6 6 18"/>,
    phone: <><rect x="6" y="2" width="12" height="20" rx="2"/><path d="M10 18h4"/></>,
    settings: <><path d="M4 6h16M4 12h16M4 18h16"/><circle cx="8" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="10" cy="18" r="2"/></>,
    lock: <><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0v4M12 14v3"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] ?? paths.router}</svg>;
}
function formatUptime(seconds: number) {
  const days = Math.floor(seconds / 86400), hours = Math.floor(seconds % 86400 / 3600), minutes = Math.floor(seconds % 3600 / 60);
  return `${days ? `${days} д. ` : ''}${hours} ч. ${minutes} мин.`;
}
function formatDate(value?: string | null) {
  if (!value || Number.isNaN(Date.parse(value))) return null;
  return new Date(value).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' });
}
function subscriptionLabel(vpn: VpnState) {
  return ({ lifetime: 'MAX навсегда', annual: 'MAX 12 месяцев', unpaid: 'MAX не оплачен', active: vpn.subscription.label ?? 'MAX активен', unknown: 'Подписка не определена' })[vpn.subscription.status];
}
function safeTeaUrl(raw?: string): string {
  try { const url = new URL(raw ?? 'https://vpntea.store'); if (url.protocol === 'https:' && url.hostname === 'vpntea.store' && !url.username && !url.password) return url.href; } catch { /* Fall back to our fixed HTTPS URL. */ }
  return 'https://vpntea.store';
}

export function App() {
  const [bootstrap, setBootstrap] = useState<Bootstrap | null>(null);
  const [status, setStatus] = useState<RouterStatus | null>(null);
  const [vpn, setVpn] = useState<VpnState | null>(null);
  const [tab, setTab] = useState<Tab>('status');
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#050807' : '#F3F5EF');
  }, [theme]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [live, setLive] = useState(false);
  const [pending, setPending] = useState(false);
  const busy = useRef(false), generation = useRef(0), readSequence = useRef(0), mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);
  const handleError = useCallback((cause: unknown) => {
    if (!mounted.current) return;
    setError(cause instanceof Error ? cause.message : 'Не удалось выполнить действие. Повторите попытку.');
    if (cause instanceof ApiError && cause.status === 0) setLive(false);
    if (cause instanceof ApiError && cause.status === 401) {
      generation.current++; setBootstrap({ authenticated: false, setupRequired: false }); setStatus(null); setVpn(null); setLive(false);
    }
  }, []);
  const load = useCallback(async () => {
    if (busy.current) return;
    const epoch = generation.current, sequence = ++readSequence.current;
    try {
      const [nextStatus, nextVpn] = await Promise.all([api.status(), api.vpn()]);
      if (!mounted.current || epoch !== generation.current || sequence !== readSequence.current || busy.current) return;
      setStatus(nextStatus); setVpn(nextVpn); setLive(true); setError('');
    } catch (cause) {
      if (epoch !== generation.current || sequence !== readSequence.current || !mounted.current) return;
      setLive(false); handleError(cause);
    } finally { if (mounted.current && epoch === generation.current) setLoading(false); }
  }, [handleError]);
  const initialize = useCallback(async () => {
    setLoading(true); setError('');
    try { const state = await api.bootstrap(); if (mounted.current) setBootstrap(state); }
    catch (cause) { handleError(cause); }
    finally { if (mounted.current) setLoading(false); }
  }, [handleError]);
  useEffect(() => { void initialize(); }, [initialize]);
  useEffect(() => {
    if (!bootstrap?.authenticated) return;
    void load();
    const timer = window.setInterval(() => void load(), vpn?.pairing.userCode && !vpn.pairing.paired ? 5000 : 10_000);
    return () => clearInterval(timer);
  }, [bootstrap?.authenticated, load, Boolean(vpn?.pairing.userCode && !vpn.pairing.paired)]);
  async function mutate<T>(action: () => Promise<T>, success: (value: T) => void, message?: string) {
    if (busy.current) return false;
    busy.current = true; generation.current++; setPending(true); setError(''); setNotice('');
    try {
      const result = await action();
      if (mounted.current) { success(result); if (message) setNotice(message); }
      return true;
    } catch (cause) { handleError(cause); return false; }
    finally { busy.current = false; if (mounted.current) setPending(false); }
  }
  const ready = live && !pending;
  const vpnActive = ready && Boolean(vpn?.connected);
  return <>
    {isDemo && <div className="demo-banner">Демонстрация интерфейса · данные примера · управление настоящим роутером и VPN отключено</div>}
    <header className="header"><div className="header-inner">
      <a className="brand" href="./" aria-label="Главная Xiaomi Router"><span className="tea-mark"><TeaMark /></span><span>TeaVPN <b>// AX3000T</b></span></a>
      <div className="header-actions"><span className="edition">[ ROUTER ]</span><button className="theme-button" aria-label={theme === 'dark' ? 'Включить светлую тему' : 'Включить тёмную тему'} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? '[ ◐ ]' : '[ ◑ ]'}</button>{bootstrap?.authenticated && <button className="text-button logout" disabled={pending} onClick={() => void mutate(api.logout, state => { setBootstrap(state); setStatus(null); setVpn(null); setLive(false); })}>Выйти</button>}</div>
    </div></header>
    {bootstrap?.authenticated && <nav className="nav" aria-label="Основное меню"><div className="nav-inner">{tabs.map(item => <button key={item.id} className={tab === item.id ? 'nav-tab active' : 'nav-tab'} onClick={() => { setTab(item.id); setNotice(''); }} aria-current={tab === item.id ? 'page' : undefined}>{item.id === 'vpn' && <Icon name="shield" size={18}/>} {item.label}{item.id === 'vpn' && <span className={`nav-dot ${vpnActive ? 'on' : ''}`}/>}</button>)}</div></nav>}
    <main className={bootstrap?.authenticated ? 'main' : 'main auth-main'}>
      {error && <div className="message error" role="alert"><span>{error}</span><button className="text-button" disabled={pending || loading} onClick={() => void (bootstrap?.authenticated ? load() : initialize())}>Повторить</button></div>}
      {notice && <div className="message success" role="status"><Icon name="check" size={18}/>{notice}<button aria-label="Закрыть уведомление" className="icon-button" onClick={() => setNotice('')}><Icon name="close" size={16}/></button></div>}
      {!bootstrap && !error && <div className="loading-card"><span className="spinner"/>Подключаемся к роутеру…</div>}
      {bootstrap && !bootstrap.authenticated && <Login setup={bootstrap.setupRequired} pending={pending} onSubmit={(password) => mutate(() => bootstrap.setupRequired ? api.setup(password) : api.login(password), state => { setBootstrap(state); setError(''); })}/>}
      {bootstrap?.authenticated && <>
        {!live && <div className="connection-note"><span className="status-dot warning"/>{loading ? 'Получаем состояние роутера…' : 'Состояние подключения неизвестно. Управление доступно после восстановления связи.'}</div>}
        {tab === 'status' && <Dashboard status={status} vpn={vpn} live={live} onTab={setTab}/>}
        {tab === 'devices' && <Devices status={status} live={live}/>}
        {tab === 'vpn' && <VpnPage vpn={vpn} live={live} pending={pending}
          update={patch => mutate(() => api.updateVpn(patch), setVpn)}
          pair={() => mutate(api.pair, pairing => setVpn(current => current ? { ...current, pairing } : current))}
          unpair={() => mutate(api.unpair, setVpn, 'Роутер отвязан от аккаунта TeaVPN.')}
          add={domain => mutate(() => api.addBypass(domain), setVpn, 'Сайт добавлен в исключения.')}
          remove={domain => mutate(() => api.removeBypass(domain), setVpn, 'Сайт удалён из исключений.')}/>
        }
        {tab === 'settings' && <Settings status={status} disabled={!ready}
          saveWifi={values => mutate(() => api.wifi(values), () => {}, 'Настройки Wi-Fi применены. При изменении сети подключитесь к ней заново.')}
          saveWan={values => mutate(() => api.wan(values), () => {}, 'Настройки интернета применены. Подключение обновляется.')}/>}
        {tab === 'advanced' && <Advanced status={status} disabled={!ready} theme={theme} action={mutate} onError={handleError}/>}
      </>}
    </main>
    <footer className="footer"><span>Xiaomi Router AX3000T</span><span>{status?.router.firmware ?? 'TeaVPN Edition · OpenWrt'}</span><span>Управление в вашей локальной сети</span></footer>
  </>;
}

function Login({ setup, pending, onSubmit }: { setup: boolean; pending: boolean; onSubmit: (password: string) => Promise<boolean> }) {
  const [password, setPassword] = useState(''), [confirm, setConfirm] = useState(''), [localError, setLocalError] = useState('');
  async function submit(event: FormEvent) {
    event.preventDefault(); setLocalError('');
    if (setup && (password.length < 12 || password.length > 128)) { setLocalError('Используйте от 12 до 128 символов для пароля администратора.'); return; }
    if (setup && password !== confirm) { setLocalError('Пароли не совпадают.'); return; }
    if (await onSubmit(password)) { setPassword(''); setConfirm(''); }
  }
  return <section className={`auth-card ${setup ? 'setup-card' : ''}`}><div className="auth-icon"><DotRouter /></div><h1>{setup ? 'Настройка роутера' : 'Добро пожаловать'}</h1><p>{setup ? 'Задайте пароль администратора, чтобы управлять роутером.' : 'Войдите в панель управления Xiaomi Router.'}</p><form onSubmit={submit}>
    <label>Пароль администратора<input type="password" autoComplete={setup ? 'new-password' : 'current-password'} minLength={setup ? 12 : 1} maxLength={128} value={password} onChange={event => setPassword(event.target.value)} required disabled={pending}/></label>
    {setup && <label>Повторите пароль<input type="password" autoComplete="new-password" value={confirm} onChange={event => setConfirm(event.target.value)} required disabled={pending}/></label>}
    {localError && <p className="field-error" role="alert">{localError}</p>}
    <button className="button full" disabled={pending || !password}>{pending ? 'Подождите…' : setup ? 'Сохранить пароль' : 'Войти'}</button>
  </form><p className="auth-footnote"><Icon name="lock" size={14}/> Пароль используется только для входа в роутер</p></section>;
}
function Dashboard({ status, vpn, live, onTab }: { status: RouterStatus | null; vpn: VpnState | null; live: boolean; onTab: (tab: Tab) => void }) {
  const online = live && status?.router.online;
  return <>
    <div className="page-heading"><div><h1>Состояние сети</h1><p>Всё о вашем домашнем подключении</p></div><span className={`pill ${online ? 'good' : 'neutral'}`}><span className="status-dot"/>{live ? online ? 'Интернет подключён' : 'Нет интернета' : 'Нет данных'}</span></div>
    <section className={`network-card ${!live ? 'stale' : ''}`}>
      <div className="network-graph"><div className="network-node"><span className="network-icon terminal-network-globe"><DotGlobe /></span><b>Интернет</b><span>{live ? status?.router.wanIp ?? 'Нет IP-адреса' : 'Ожидаем подключение'}</span></div>
        <div className={`network-line ${online ? 'online' : ''}`}><span/><span/><span/></div>
        <div className="network-node router-node"><span className="network-icon terminal-network-router"><DotRouter /></span><b>Xiaomi AX3000T</b><span>{live ? 'Ваш роутер' : 'Статус неизвестен'}</span></div>
        <div className={`network-line ${live ? 'online' : ''}`}><span/><span/><span/></div>
        <button className="network-node device-node" onClick={() => onTab('devices')}><span className="network-icon"><Icon name="laptop" size={55}/></span><b>{live ? `${status?.devices.length ?? 0} устройства` : 'Устройства'}</b><span>Посмотреть список <Icon name="arrow" size={12}/></span></button>
      </div>
      <div className="network-bottom"><span><Icon name="wifi" size={18}/>{status?.wifi.ssid2g ?? 'Wi-Fi'}</span><span>{status?.wifi.ssid5g ?? 'Wi-Fi 5 ГГц'}</span><button className="text-button" onClick={() => onTab('settings')}>Настроить Wi-Fi <Icon name="arrow" size={13}/></button></div>
    </section>
    <div className="overview-grid"><section className="card vpn-overview"><div className="card-heading"><h2><Icon name="shield"/>TeaVPN</h2><span className={`pill ${live && vpn?.connected ? 'good' : 'neutral'}`}>{live ? vpn?.connected ? 'Подключён' : vpn?.enabled ? 'Подключается' : 'Выключен' : 'Нет данных'}</span></div><p>Одно подключение для всех устройств дома.</p><div className="vpn-overview-bottom"><div><span className="eyebrow">ПОДПИСКА</span><b>{vpn ? subscriptionLabel(vpn) : 'Ожидаем данные'}</b></div><button className="button outline" onClick={() => onTab('vpn')}>Управлять VPN <Icon name="arrow" size={15}/></button></div></section>
      <section className="card router-info"><div className="card-heading"><h2>Информация о роутере</h2><span className="tiny-label">RD23</span></div><dl><div><dt>Модель</dt><dd>AX3000T</dd></div><div><dt>Версия прошивки</dt><dd>{status?.router.firmware ?? '—'}</dd></div><div><dt>Время работы</dt><dd>{live && status ? formatUptime(status.router.uptime) : '—'}</dd></div></dl></section></div>
  </>;
}
function Devices({ status, live }: { status: RouterStatus | null; live: boolean }) {
  return <><div className="page-heading"><div><h1>Подключённые устройства</h1><p>Устройства вашей домашней сети</p></div><span className="count-label">{live ? status?.devices.length ?? 0 : '—'} всего</span></div><section className="card table-card"><table><thead><tr><th>Устройство</th><th>IP-адрес</th><th>MAC-адрес</th><th>Подключение</th></tr></thead><tbody>{live && status?.devices.map(device => <tr key={device.mac}><td><span className="device-icon"><Icon name={/phone|iphone|телефон/i.test(device.name) ? 'phone' : 'laptop'}/></span><b>{device.name || 'Неизвестное устройство'}</b></td><td>{device.ip}</td><td className="mono">{device.mac}</td><td>{device.connection}</td></tr>)}</tbody></table>{(!live || !status?.devices.length) && <div className="empty-state"><Icon name="laptop" size={44}/><p>{live ? 'Подключённых устройств пока нет' : 'Нет актуальных данных об устройствах'}</p></div>}</section></>;
}
function VpnPage({ vpn, live, pending, update, pair, unpair, add, remove }: {
  vpn: VpnState | null; live: boolean; pending: boolean;
  update: (patch: { enabled?: boolean; country?: string }) => Promise<boolean>;
  pair: () => Promise<boolean>; unpair: () => Promise<boolean>; add: (domain: string) => Promise<boolean>; remove: (domain: string) => Promise<boolean>;
}) {
  const [domain, setDomain] = useState(''), [domainError, setDomainError] = useState(''), [confirmUnpair, setConfirmUnpair] = useState(false);
  const ready = live && !pending && vpn !== null;
  const paid = vpn !== null && ['lifetime', 'annual', 'active'].includes(vpn.subscription.status);
  const country = vpn?.countries.find(item => item.id === vpn.selectedCountry);
  const canEnable = Boolean(ready && vpn?.pairing.paired && paid && country);
  const pairCode = vpn?.pairing.userCode ?? vpn?.pairing.code;
  const expiredPairing = vpn?.pairing.expiresAt ? Date.parse(vpn.pairing.expiresAt) < Date.now() : false;
  async function addDomain(event: FormEvent) {
    event.preventDefault(); setDomainError('');
    const normalized = normalizeDomain(domain);
    if (!normalized) { setDomainError('Введите домен, например example.com, без https://, пути или порта.'); return; }
    if (vpn?.bypassDomains.includes(normalized)) { setDomainError('Этот домен уже есть в исключениях.'); return; }
    if (await add(normalized)) setDomain('');
  }
  return <>
    <div className="page-heading"><div><h1>TeaVPN</h1><p>Свободный интернет для всей домашней сети</p></div><span className="tea-wordmark"><Icon name="shield" size={19}/> TeaVPN</span></div>
    <section className="card vpn-control"><div className="vpn-control-icon"><DotGlobe /></div><div className="vpn-control-text"><h2>VPN для всех устройств</h2><p role="status" data-testid="vpn-connection">{!live || !vpn ? 'Состояние неизвестно' : vpn.connected ? `Подключён · ${country?.name ?? 'Сервер TeaVPN'}` : vpn.enabled ? 'Включён · ожидаем подтверждения подключения' : 'VPN выключен'}</p></div><div className="switch-area"><span>{pending ? 'Применяем…' : !live || !vpn ? 'Нет данных' : vpn.enabled ? 'Включён' : 'Выключен'}</span><button role="switch" aria-label="Включить VPN" aria-checked={Boolean(vpn?.enabled)} disabled={vpn?.enabled ? !ready : !canEnable} className="switch" onClick={() => void update({ enabled: !vpn?.enabled })}><span/></button></div></section>
    {vpn?.error && live && <div className="inline-warning" role="alert">{vpn.error}</div>}
    <div className="vpn-grid"><section className="card country-card"><div className="card-heading"><h2>Страна подключения</h2><Icon name="globe" size={21}/></div><p>Выберите, через какую страну выходить в интернет.</p><label className="sr-only" htmlFor="country">Страна VPN</label><div className="country-select"><span className="country-code">{country?.id?.toUpperCase() ?? '--'}</span><select id="country" value={vpn?.selectedCountry ?? ''} disabled={!ready || !vpn?.pairing.paired || !paid || !vpn.countries.length} onChange={event => void update({ country: event.target.value })}>{!vpn?.selectedCountry && <option value="">Выберите страну</option>}{vpn?.countries.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></div><span className="helper">{vpn?.countries.length ? 'Смена страны применяется к VPN-подключению.' : 'Доступные страны появятся после привязки аккаунта.'}</span></section>
      <section className="card subscription-card"><div className="card-heading"><h2>Ваша подписка</h2><span className="max-badge">MAX</span></div><strong className="subscription-title">{vpn ? subscriptionLabel(vpn) : 'Состояние неизвестно'}</strong><p>{!vpn || vpn.subscription.status === 'unknown' ? 'Ожидаем данные от аккаунта TeaVPN.' : vpn.subscription.status === 'lifetime' ? 'Пожизненный доступ к TeaVPN.' : vpn.subscription.status === 'unpaid' ? 'Оплатите подписку, чтобы включить VPN.' : formatDate(vpn.subscription.expiresAt) ? `Действует до ${formatDate(vpn.subscription.expiresAt)}` : 'Срок действия доступен в личном кабинете.'}</p><a className={`button ${vpn?.subscription.status === 'unpaid' ? '' : 'outline'}`} href={safeTeaUrl(vpn?.subscription.paymentUrl)} target="_blank" rel="noopener noreferrer">{vpn?.subscription.status === 'unpaid' ? 'Оплатить на сайте TeaVPN' : 'Личный кабинет'} <span aria-hidden="true">↗</span></a></section></div>
    <section className="card pairing-card"><div><h2>Аккаунт TeaVPN</h2><p>{vpn?.pairing.paired ? 'Роутер привязан к вашему аккаунту.' : 'Привяжите роутер, чтобы загрузить подписку и страны.'}</p></div>{vpn?.pairing.paired ? <>{confirmUnpair ? <div className="unpair-confirm"><span>Отвязать роутер и выключить VPN?</span><button className="text-button danger" disabled={!ready} onClick={() => { void unpair(); setConfirmUnpair(false); }}>Отвязать</button><button className="text-button" disabled={pending} onClick={() => setConfirmUnpair(false)}>Отмена</button></div> : <button className="text-button subtle" disabled={!ready} onClick={() => setConfirmUnpair(true)}>Отвязать роутер</button>}</> : pairCode && !expiredPairing ? <div className="pair-flow"><div><span className="eyebrow">КОД ПОДТВЕРЖДЕНИЯ</span><strong className="pair-code">{pairCode}</strong></div><a className="button outline" href={safeTeaUrl(vpn?.pairing.verificationUriComplete ?? vpn?.pairing.verificationUri)} target="_blank" rel="noopener noreferrer">Подтвердить на сайте ↗</a><span className="helper">После подтверждения данные обновятся автоматически.</span></div> : <button className="button outline" disabled={!ready} onClick={() => void pair()}>{expiredPairing ? 'Получить новый код' : 'Привязать аккаунт'}</button>}</section>
    <section className="card exceptions-card"><div className="card-heading"><div><h2>Сайты без VPN</h2><p>Эти домены и их поддомены будут открываться напрямую. Для остальных сайтов VPN продолжит работать.</p></div><span className="tiny-label">{vpn?.bypassDomains.length ?? 0} правил</span></div><form className="domain-form" onSubmit={addDomain}><label className="sr-only" htmlFor="bypass-domain">Домен без VPN</label><input id="bypass-domain" placeholder="Например, example.com" value={domain} onChange={event => { setDomain(event.target.value); setDomainError(''); }} disabled={!ready} maxLength={253} autoCapitalize="none" autoComplete="off" spellCheck={false}/><button className="button" disabled={!ready || !domain.trim()}>Добавить сайт</button></form>{domainError && <p className="field-error" role="alert">{domainError}</p>}<div className="domains-list">{vpn?.bypassDomains.map(item => <div className="domain-row" key={item}><span className="domain-symbol"><Icon name="globe" size={18}/></span><span>{item}</span><span className="direct-label">Напрямую</span><button className="icon-button" aria-label={`Удалить ${item}`} disabled={!ready} onClick={() => void remove(item)}><Icon name="close" size={17}/></button></div>)}</div>{vpn && !vpn.bypassDomains.length && <p className="empty-domains">Исключений пока нет. Добавьте сайт, которому нужен прямой доступ.</p>}<p className="helper exception-note">Для отдельных страниц внутри сайта правило создать нельзя. Уже открытые соединения могут потребовать перезагрузки страницы.</p></section>
  </>;
}
function Settings({ status, disabled, saveWifi, saveWan }: {
  status: RouterStatus | null; disabled: boolean;
  saveWifi: (values: WifiUpdate) => Promise<boolean>;
  saveWan: (values: { mode: 'dhcp' | 'pppoe'; username?: string; password?: string }) => Promise<boolean>;
}) {
  type SecurityChoice = WifiSecurity | 'preserve';
  const initialSecurity = (): SecurityChoice => {
    const first = status?.wifi.security2g, second = status?.wifi.security5g;
    if (first === 'open' && second === 'open') return 'open';
    if (first === 'open' || second === 'open') return 'preserve';
    return 'protected';
  };
  const needsPassword = () => status?.wifi.security2g === 'open' || status?.wifi.security5g === 'open'
    || status?.wifi.hasPassword2g === false || status?.wifi.hasPassword5g === false;
  const [ssid2g, setSsid2g] = useState(status?.wifi.ssid2g ?? ''), [ssid5g, setSsid5g] = useState(status?.wifi.ssid5g ?? '');
  const [security, setSecurity] = useState<SecurityChoice>(initialSecurity), [securityEdited, setSecurityEdited] = useState(false);
  const [passwordRequired, setPasswordRequired] = useState(needsPassword);
  const [wifiPassword, setWifiPassword] = useState(''), [mode, setMode] = useState<'dhcp' | 'pppoe'>('dhcp'), [username, setUsername] = useState(''), [wanPassword, setWanPassword] = useState(''), [error, setError] = useState('');
  const initialized = useRef(Boolean(status));
  useEffect(() => {
    if (status && !initialized.current) {
      initialized.current = true;
      setSsid2g(status.wifi.ssid2g); setSsid5g(status.wifi.ssid5g); setSecurity(initialSecurity());
    }
    setPasswordRequired(needsPassword());
  }, [status?.wifi.security2g, status?.wifi.security5g, status?.wifi.hasPassword2g, status?.wifi.hasPassword5g, Boolean(status)]);
  async function wifiSubmit(event: FormEvent) {
    event.preventDefault(); setError('');
    const bytes = (value: string) => new TextEncoder().encode(value).length;
    if (![ssid2g, ssid5g].every(ssid => bytes(ssid) >= 1 && bytes(ssid) <= 32 && !/[\u0000-\u001f\u007f]/.test(ssid))) { setError('Имя каждой сети должно занимать от 1 до 32 байт.'); return; }
    if (security === 'protected' && ((passwordRequired && !wifiPassword) || (wifiPassword && (!/^[\x20-\x7e]{8,63}$/.test(wifiPassword) || wifiPassword.trim() !== wifiPassword)))) {
      setError('Пароль Wi-Fi: 8–63 символа латиницей, цифры и знаки, без пробелов по краям.'); return;
    }
    const values: WifiUpdate = { ssid2g, ssid5g,
      ...(security === 'open' ? { security: 'open' as const } : security === 'protected' && securityEdited ? { security: 'protected' as const } : {}),
      ...(security === 'protected' && wifiPassword ? { password: wifiPassword } : {}) };
    if (await saveWifi(values)) {
      setWifiPassword(''); setSecurityEdited(false);
      if (security !== 'preserve') setPasswordRequired(security === 'open');
    }
  }
  return <>
    <div className="page-heading"><div><h1>Настройки сети</h1><p>Wi-Fi и подключение к интернету</p></div></div>
    {error && <p role="alert" className="field-error">{error}</p>}
    <div className="settings-grid">
      <section className="card">
        <div className="card-heading"><h2><Icon name="wifi"/>Настройки Wi-Fi</h2></div>
        <form className="settings-form" onSubmit={wifiSubmit}>
          <label>Имя сети 2,4 ГГц<input value={ssid2g} onChange={event => setSsid2g(event.target.value)} required disabled={disabled}/></label>
          <label>Имя сети 5 ГГц<input value={ssid5g} onChange={event => setSsid5g(event.target.value)} required disabled={disabled}/></label>
          <label>Защита Wi-Fi<select value={security} disabled={disabled} onChange={event => {
            const choice = event.target.value as SecurityChoice;
            setSecurity(choice); setSecurityEdited(true); setError('');
            if (choice !== 'protected') setWifiPassword('');
          }}>
            {initialSecurity() === 'preserve' && <option value="preserve">Сохранить текущую защиту диапазонов</option>}
            <option value="protected">Защищённая — с паролем (WPA2)</option>
            <option value="open">Открытая — без пароля</option>
          </select></label>
          {security === 'protected' && <label>Новый пароль Wi-Fi<input type="password" autoComplete="new-password"
            placeholder={passwordRequired ? 'Не менее 8 символов' : 'Оставьте пустым, чтобы сохранить текущий'}
            value={wifiPassword} onChange={event => { setWifiPassword(event.target.value); setError(''); }}
            disabled={disabled} maxLength={63}/></label>}
          {security === 'open' && <p className="helper">Подключение к этой сети будет без пароля.</p>}
          {security === 'preserve' && <p className="helper">У диапазонов разная защита. Можно сохранить её или выбрать общий режим для обеих сетей.</p>}
          <p className="helper">После изменения имени или пароля подключитесь к сети заново.</p>
          <button className="button" disabled={disabled}>Сохранить Wi-Fi</button>
        </form>
      </section>
      <section className="card"><div className="card-heading"><h2><Icon name="globe"/>Интернет</h2></div><form className="settings-form" onSubmit={async event => { event.preventDefault(); if (await saveWan({ mode, ...(mode === 'pppoe' ? { username, password: wanPassword } : {}) })) setWanPassword(''); }}><label>Тип подключения<select value={mode} disabled={disabled} onChange={event => setMode(event.target.value as 'dhcp' | 'pppoe')}><option value="dhcp">Динамический IP (DHCP)</option><option value="pppoe">PPPoE</option></select></label>{mode === 'pppoe' && <><label>Логин провайдера<input autoComplete="off" value={username} onChange={event => setUsername(event.target.value)} required disabled={disabled} maxLength={128}/></label><label>Пароль провайдера<input type="password" autoComplete="off" value={wanPassword} onChange={event => setWanPassword(event.target.value)} required disabled={disabled} maxLength={128}/></label></>}<p className="helper">Параметры подключения выдаёт ваш интернет-провайдер.</p><button className="button" disabled={disabled}>Сохранить интернет</button></form></section>
    </div>
  </>;
}
