import { DotGlobe, DotRouter, TeaMark } from './TerminalArt';
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { api, ApiError, isDemo, normalizeDomain, type Bootstrap, type Device, type DeviceUpdate, type DeviceWifi, type RouterStatus, type VpnState, type WifiSecurity, type WifiUpdate } from './api';
import Advanced from './Advanced';
import UpdateSettings from './UpdateSettings';
import LanSettings from './LanSettings';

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
  if (vpn.subscription.expired) return 'Срок доступа истёк';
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
  const busy = useRef(false), reading = useRef(false), generation = useRef(0), readSequence = useRef(0), mounted = useRef(true);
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
    if (busy.current || reading.current) return;
    reading.current = true;
    const epoch = generation.current, sequence = ++readSequence.current;
    try {
      // Drain both reads before another poll, including when one fails early.
      const [nextStatus, nextVpn] = await Promise.allSettled([api.status(), api.vpn()]);
      if (nextStatus.status === 'rejected') throw nextStatus.reason;
      if (nextVpn.status === 'rejected') throw nextVpn.reason;
      if (!mounted.current || epoch !== generation.current || sequence !== readSequence.current || busy.current) return;
      setStatus(nextStatus.value); setVpn(nextVpn.value); setLive(true); setError('');
    } catch (cause) {
      if (epoch !== generation.current || sequence !== readSequence.current || !mounted.current) return;
      setLive(false); handleError(cause);
    } finally { reading.current = false; if (mounted.current && epoch === generation.current) setLoading(false); }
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
        {tab === 'devices' && <Devices status={status} live={live} pending={pending} error={error}
          save={values => mutate(() => api.updateDevice(values), result => setStatus(current => current ? { ...current, devices: result.devices } : current), 'Настройки устройства сохранены.')}/>}
        {tab === 'vpn' && <VpnPage vpn={vpn} wifi={status?.wifi} live={live} pending={pending}
          update={patch => mutate(() => api.updateVpn(patch), setVpn)}
          pair={() => mutate(api.pair, pairing => setVpn(current => current ? { ...current, pairing } : current))}
          unpair={() => mutate(api.unpair, setVpn, 'Роутер отвязан от аккаунта TeaVPN.')}
          add={domain => mutate(() => api.addBypass(domain), setVpn, 'Сайт добавлен в исключения.')}
          remove={domain => mutate(() => api.removeBypass(domain), setVpn, 'Сайт удалён из исключений.')}/>
        }
        {tab === 'settings' && <Settings key={String(status?.wifi.splitConfigured)} status={status} disabled={!ready}
          saveWifi={values => mutate(() => api.wifi(values), () => {}, 'Настройки Wi-Fi применены. При изменении сети подключитесь к ней заново.')}
          ensureWifi={() => mutate(async () => { await api.ensureWifi(); return api.status(); }, setStatus, 'Три сети настроены. Подключитесь к нужной сети заново.')}
          saveWan={values => mutate(() => api.wan(values), () => {}, 'Настройки интернета применены. Подключение обновляется.')}/>}
        {tab === 'settings' && <div className="settings-grid update-settings-grid"><LanSettings disabled={!ready}/><UpdateSettings disabled={!ready} action={mutate} onError={handleError}/></div>}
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
  const wanKnown = status?.router.wanKnown !== false;
  const online = live && wanKnown && status?.router.online;
  return <>
    <div className="page-heading"><div><h1>Состояние сети</h1><p>Всё о вашем домашнем подключении</p></div><span className={`pill ${online ? 'good' : 'neutral'}`}><span className="status-dot"/>{live ? !wanKnown ? 'Статус WAN недоступен' : online ? status?.router.internetVerified ? 'Интернет подключён' : 'WAN подключён' : 'Нет подключения WAN' : 'Нет данных'}</span></div>
    {live && status?.router.wanError && <div className="inline-warning" role="alert">{status.router.wanError}</div>}
    <section className={`network-card ${!live ? 'stale' : ''}`}>
      <div className="network-graph"><div className="network-node"><span className="network-icon terminal-network-globe"><DotGlobe /></span><b>Интернет</b><span>{live ? !wanKnown ? 'Нет данных об адресе' : status?.router.wanIp ?? 'Нет IP-адреса' : 'Ожидаем подключение'}</span></div>
        <div className={`network-line ${online ? 'online' : ''}`}><span/><span/><span/></div>
        <div className="network-node router-node"><span className="network-icon terminal-network-router"><DotRouter /></span><b>Xiaomi AX3000T</b><span>{live ? 'Ваш роутер' : 'Статус неизвестен'}</span></div>
        <div className={`network-line ${live ? 'online' : ''}`}><span/><span/><span/></div>
        <button className="network-node device-node" onClick={() => onTab('devices')}><span className="network-icon"><Icon name="laptop" size={55}/></span><b>{live ? `${status?.devices.length ?? 0} устройства` : 'Устройства'}</b><span>Посмотреть список <Icon name="arrow" size={12}/></span></button>
      </div>
      <Traffic status={status} live={live}/>
      <div className="network-bottom"><span><Icon name="wifi" size={18}/>{status?.wifi.splitConfigured ? 'Три сети Wi-Fi' : 'Wi-Fi'}</span><button className="text-button" onClick={() => onTab('settings')}>Настроить Wi-Fi <Icon name="arrow" size={13}/></button></div>
      <div className="wifi-network-list" aria-label="Сети Wi-Fi">
        {status?.wifi.splitConfigured && <div><b>{status.wifi.ssidVpn5g}</b><span>5 ГГц · с VPN</span><span className="wifi-network-state">{!live ? 'Нет данных' : vpn?.connected ? 'VPN подключён' : vpn?.enabled ? 'VPN не подключён' : vpn?.directAllowed ? 'VPN выключен · напрямую' : 'VPN выключен'}</span></div>}
        <div><b>{status?.wifi.ssid5g ?? '—'}</b><span>5 ГГц{status?.wifi.splitConfigured ? ' · без VPN' : ''}</span></div>
        <div><b>{status?.wifi.ssid2g ?? '—'}</b><span>2,4 ГГц{status?.wifi.splitConfigured ? ' · без VPN' : ''}</span></div>
      </div>
    </section>
    <div className="overview-grid"><section className="card vpn-overview"><div className="card-heading"><h2><Icon name="shield"/>TeaVPN</h2><span className={`pill ${live && vpn?.connected ? 'good' : 'neutral'}`}>{live ? vpn?.connected ? 'Подключён' : vpn?.enabled ? 'Подключается' : 'Выключен' : 'Нет данных'}</span></div><p>{status?.wifi.splitConfigured ? `VPN для сети ${status.wifi.ssidVpn5g}. Сети ${status.wifi.ssid5g} и ${status.wifi.ssid2g} работают напрямую и не зависят от подписки.` : 'Настройте отдельные сети с VPN и обычным интернетом в настройках Wi-Fi.'}</p><div className="vpn-overview-bottom"><div><span className="eyebrow">ПОДПИСКА</span><b>{vpn ? subscriptionLabel(vpn) : 'Ожидаем данные'}</b></div><button className="button outline" onClick={() => onTab('vpn')}>Управлять VPN <Icon name="arrow" size={15}/></button></div></section>
      <section className="card router-info"><div className="card-heading"><h2>Информация о роутере</h2><span className="tiny-label">RD23</span></div><dl><div><dt>Модель</dt><dd>AX3000T</dd></div><div><dt>Версия прошивки</dt><dd>{status?.router.firmware ?? '—'}</dd></div><div><dt>Время работы</dt><dd>{live && status ? formatUptime(status.router.uptime) : '—'}</dd></div>{status?.router.wanProtocol && <div><dt>Подключение WAN</dt><dd>{status.router.wanProtocol.toUpperCase()}</dd></div>}{status?.router.wanGateway && <div><dt>Шлюз WAN</dt><dd>{status.router.wanGateway}</dd></div>}</dl></section></div>
  </>;
}
function Traffic({ status, live }: { status: RouterStatus | null; live: boolean }) {
  const traffic = status?.router.traffic;
  const wanKnown = status?.router.wanKnown !== false;
  const available = live && wanKnown && Boolean(traffic?.available);
  const seconds = traffic ? Math.max(1, Math.round(traffic.sampleSeconds)) : 60;
  const caption = available ? `Средняя за ${seconds} с · весь трафик роутера` : live && wanKnown && traffic && status?.router.online ? 'Собираем данные · средняя за 60 с' : 'Данные скорости недоступны';
  const rate = (value: number | null | undefined) => available && typeof value === 'number' ? value.toLocaleString('ru-RU', { minimumFractionDigits: 1, maximumFractionDigits: 2 }) : '—';
  return <section className="network-traffic" aria-label="Средняя скорость соединения">
    <div className="traffic-heading"><b>Скорость соединения</b><span>{caption}</span></div>
    <div className="traffic-measurements">
      <div><span>↓ Загрузка</span><b data-testid="traffic-download">{rate(traffic?.downloadMbps)} <span>Мбит/с</span></b></div>
      <div><span>↑ Отдача</span><b data-testid="traffic-upload">{rate(traffic?.uploadMbps)} <span>Мбит/с</span></b></div>
    </div>
  </section>;
}
function Devices({ status, live, pending, error, save }: {
  status: RouterStatus | null; live: boolean; pending: boolean; error: string; save: (values: DeviceUpdate) => Promise<boolean>;
}) {
  const [editing, setEditing] = useState<Device | null>(null);
  const ready = live && !pending;
  return <><div className="page-heading"><div><h1>Подключённые устройства</h1><p>Имена и доступ устройств вашей домашней сети</p></div><span className="count-label">{live ? status?.devices.length ?? 0 : '—'} всего</span></div>
    <section className="card table-card devices-table"><table><thead><tr><th>Устройство</th><th>IP-адрес</th><th>MAC-адрес</th><th>Подключение</th><th>Доступ</th><th><span className="sr-only">Управление</span></th></tr></thead><tbody>{status?.devices.map(device => {
      const ips = device.ips?.length ? device.ips : device.ip ? [device.ip] : [];
      return <tr key={device.mac} data-device-mac={device.mac}>
        <td data-label="Устройство"><div className="device-name"><span className="device-icon"><Icon name={/phone|iphone|телефон/i.test(device.name) ? 'phone' : 'laptop'}/></span><div><b>{device.name || 'Неизвестное устройство'}</b>{device.isCurrent && <span className="device-caption">Это устройство</span>}</div></div></td>
        <td data-label="IP-адрес"><div className="device-addresses">{ips.length ? ips.map(ip => <span key={ip}>{ip}</span>) : <span>—</span>}</div></td>
        <td data-label="MAC-адрес" className="mono">{device.mac}</td>
        <td data-label="Подключение">{device.online === false ? 'Не в сети' : device.connection || '—'}</td>
        <td data-label="Доступ"><div className="device-access"><span className={`pill ${device.internetBlocked ? 'blocked' : 'good'}`}>{!live ? 'Нет данных' : device.internetBlocked ? 'Интернет запрещён' : 'Интернет разрешён'}</span>{device.allowedWifi && device.allowedWifi.length < 3 && <span className="device-caption">{device.allowedWifi.length ? `Wi-Fi: ${device.allowedWifi.length} из 3 сетей` : 'Wi-Fi запрещён'}</span>}</div></td>
        <td className="device-action"><button className="button outline" disabled={!ready} aria-label={`Управлять устройством ${device.name || device.mac}`} onClick={() => setEditing(device)}>Управлять</button></td>
      </tr>;
    })}</tbody></table>{!status?.devices.length && <div className="empty-state"><Icon name="laptop" size={44}/><p>{live ? 'Подключённых устройств пока нет' : 'Нет актуальных данных об устройствах'}</p></div>}</section>
    <p className="helper device-list-note">Сохранённые имена и ограничения действуют для указанного MAC-адреса. При смене частного адреса Wi-Fi устройство появится в списке заново.</p>
    {editing && status && <DeviceEditor key={editing.mac} device={editing} wifi={status.wifi} ready={ready} pending={pending} serverError={error} save={save} close={() => setEditing(null)}/>}
  </>;
}
function DeviceEditor({ device, wifi, ready, pending, serverError, save, close }: {
  device: Device; wifi: RouterStatus['wifi']; ready: boolean; pending: boolean; serverError: string;
  save: (values: DeviceUpdate) => Promise<boolean>; close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [name, setName] = useState(device.name), [internetBlocked, setInternetBlocked] = useState(device.internetBlocked === true);
  const [allowedWifi, setAllowedWifi] = useState<DeviceWifi[]>(() => device.allowedWifi ?? ['2g', '5g', 'Vpn5g']);
  const [localError, setLocalError] = useState('');
  useEffect(() => { const element = dialog.current; element?.showModal(); return () => element?.close(); }, []);
  async function submit(event: FormEvent) {
    event.preventDefault(); setLocalError('');
    if (!ready) return;
    const normalized = name.trim();
    if (normalized.length > 64 || /[\u0000-\u001f\u007f]/.test(normalized)) { setLocalError('Имя должно содержать не более 64 символов без управляющих знаков.'); return; }
    if (await save({ mac: device.mac, name: normalized, internetBlocked, allowedWifi })) close();
  }
  function toggleWifi(suffix: DeviceWifi, checked: boolean) {
    setAllowedWifi(current => checked ? [...current, suffix] : current.filter(item => item !== suffix));
  }
  return <dialog ref={dialog} className="device-dialog" aria-labelledby="device-editor-title" onCancel={event => { event.preventDefault(); if (!pending) close(); }}>
    <div className="device-dialog-heading"><div><h2 id="device-editor-title">Управление устройством</h2><p className="mono">{device.mac}{device.isCurrent ? ' · Это устройство' : ''}</p></div><button type="button" className="icon-button" aria-label="Закрыть карточку устройства" disabled={pending} onClick={close}><Icon name="close" size={20}/></button></div>
    <form onSubmit={submit} className="device-form">
      <div className="device-name-field"><label htmlFor="device-name">Имя устройства<input id="device-name" aria-describedby="device-name-help" value={name} maxLength={64} placeholder="Имя из устройства" autoComplete="off" disabled={!ready} onChange={event => setName(event.target.value)}/></label><p id="device-name-help" className="helper">Пустое поле возвращает имя, которое сообщает устройство.</p></div>
      <div className="device-internet"><div><b>Доступ в интернет</b><p>{internetBlocked ? 'Запрещён во всех сетях роутера' : 'Разрешён в доступных сетях'}</p></div><button type="button" role="switch" aria-label="Доступ в интернет" aria-checked={!internetBlocked} disabled={!ready} className="switch" onClick={() => setInternetBlocked(current => !current)}><span/></button></div>
      <p className="helper">Блокировка интернета сохраняет доступ к локальной панели роутера.</p>
      <fieldset className="device-wifi"><legend>Разрешённые сети Wi-Fi</legend><p className="helper">Устройство сможет подключаться только к отмеченным сетям. Настройка не ограничивает подключение кабелем.</p>
        {wifiNetworks.filter(network => wifi.splitConfigured || network.suffix !== 'Vpn5g').map(network => <label className="device-wifi-choice" key={network.suffix}><input type="checkbox" checked={allowedWifi.includes(network.suffix)} disabled={!ready || Boolean(device.isCurrent && device.currentWifi === network.suffix)} onChange={event => toggleWifi(network.suffix, event.target.checked)}/><span><b>{wifi[`ssid${network.suffix}`] ?? network.defaultSsid}</b><span>{network.label}{device.isCurrent && device.currentWifi === network.suffix ? ' · ваше подключение' : ''}</span></span></label>)}
      </fieldset>
      {device.isCurrent && device.currentWifi && <p className="helper">Для запрета своей текущей сети Wi-Fi откройте панель с другого устройства.</p>}
      <p className="helper">Если запретить текущую сеть Wi-Fi, устройство будет отключено от неё после сохранения. Панель сохранит ограничения и для устройств не в сети.</p>
      {(localError || serverError || !ready && !pending) && <p className="field-error" role="alert">{localError || serverError || 'Нет актуальных данных. Дождитесь восстановления связи с роутером.'}</p>}
      <div className="device-form-actions"><button className="button outline" type="button" disabled={pending} onClick={close}>Отмена</button><button className="button" disabled={!ready}>{pending ? 'Сохраняем…' : 'Сохранить устройство'}</button></div>
    </form>
  </dialog>;
}
function VpnPage({ vpn, wifi, live, pending, update, pair, unpair, add, remove }: {
  vpn: VpnState | null; wifi?: RouterStatus['wifi']; live: boolean; pending: boolean;
  update: (patch: { enabled?: boolean; country?: string }) => Promise<boolean>;
  pair: () => Promise<boolean>; unpair: () => Promise<boolean>; add: (domain: string) => Promise<boolean>; remove: (domain: string) => Promise<boolean>;
}) {
  const [domain, setDomain] = useState(''), [domainError, setDomainError] = useState(''), [confirmUnpair, setConfirmUnpair] = useState(false);
  const ready = live && !pending && vpn !== null;
  const paid = vpn !== null && !vpn.subscription.expired && ['lifetime', 'annual', 'active'].includes(vpn.subscription.status);
  const country = vpn?.countries.find(item => item.id === vpn.selectedCountry);
  const effectiveCountry = vpn?.countries.find(item => item.id === vpn.effectiveCountry);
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
    <div className="page-heading"><div><h1>TeaVPN</h1><p>{wifi?.splitConfigured ? `Защищённое подключение для сети ${wifi.ssidVpn5g}` : 'VPN-подключение роутера'}</p></div><span className="tea-wordmark"><Icon name="shield" size={19}/> TeaVPN</span></div>
    <section className="card vpn-control"><div className="vpn-control-icon"><DotGlobe /></div><div className="vpn-control-text"><h2>VPN для сети 5 ГГц</h2><p role="status" data-testid="vpn-connection">{!live || !vpn ? 'Состояние неизвестно' : vpn.connected ? `Подключён · ${effectiveCountry?.name ?? (country ? `основная страна ${country.name}` : 'Сервер TeaVPN')}` : vpn.enabled ? 'Включён · ожидаем подтверждения подключения' : 'VPN выключен'}</p></div><div className="switch-area"><span>{pending ? 'Применяем…' : !live || !vpn ? 'Нет данных' : vpn.enabled ? 'Включён' : 'Выключен'}</span><button role="switch" aria-label="Включить VPN" aria-checked={Boolean(vpn?.enabled)} disabled={vpn?.enabled ? !ready : !canEnable} className="switch" onClick={() => void update({ enabled: !vpn?.enabled })}><span/></button></div></section>
    {wifi?.splitConfigured && <p className="helper vpn-network-note">Сети {wifi.ssid5g} (5 ГГц) и {wifi.ssid2g} (2,4 ГГц) используют обычный интернет без VPN. Их работа не зависит от VPN и подписки; необходимо подключение к провайдеру.</p>}
    {wifi?.splitConfigured && live && vpn && !vpn.enabled && <p className="helper vpn-network-note">{vpn.directAllowed ? `VPN выключен вручную: сеть ${wifi.ssidVpn5g} использует обычный интернет.` : `Для доступа в интернет через сеть ${wifi.ssidVpn5g} привяжите аккаунт и включите VPN. Обычный интернет доступен в двух сетях без VPN.`}</p>}
    {live && vpn?.connected && vpn.failoverActive && <p className="helper" role="status">Сейчас используется резерв: {effectiveCountry?.name ?? vpn.effectiveCountry}. Основная страна — {country?.name ?? vpn.selectedCountry}; вернёмся к ней после восстановления.</p>}
    {vpn?.error && live && <div className="inline-warning" role="alert">{vpn.error}</div>}
    {live && vpn?.directFallbackActive && <div className="inline-warning" role="alert">Резервный VPN: российские серверы недоступны. Сайты из списка «без VPN» временно недоступны. Остальные сайты работают через зарубежные серверы; обычный режим восстановится автоматически.</div>}
    {vpn?.strictPolicy?.enrolled && <section className="card" role="status"><h2>Строгий российский маршрут</h2><p>{vpn.strictPolicy.routing_scope === 'pinned_ru_split' ? 'Обязательные сервисы используют российский выход или блокируются. Остальные распознанные сайты используют выбранную страну. Зарубежные HTTP/2, HTTP/3, ECH и непроверяемые соединения блокируются; некоторые сайты и приложения могут не работать.' : 'Весь публичный трафик использует российский выход или блокируется.'} Сохранённые исключения «Сайты без VPN» не действуют.</p><p>Политика: {vpn.strictPolicy.applied_policy_version ?? 'ещё не применена'} · {vpn.strictPolicy.policy_application_status ?? 'проверяется'}. Проверка совместимости устройства выполняется отдельно.</p></section>}
    <div className="vpn-grid"><section className="card country-card"><div className="card-heading"><h2>Страна подключения</h2><Icon name="globe" size={21}/></div><p>Выберите, через какую страну выходить в интернет.</p><label className="sr-only" htmlFor="country">Страна VPN</label><div className="country-select"><span className="country-code">{country?.id?.toUpperCase() ?? '--'}</span><select id="country" value={vpn?.selectedCountry ?? ''} disabled={!ready || !vpn?.pairing.paired || !paid || !vpn.countries.length} onChange={event => void update({ country: event.target.value })}>{!vpn?.selectedCountry && <option value="">Выберите страну</option>}{vpn?.countries.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></div><span className="helper">{vpn?.countries.length ? 'Смена страны применяется к VPN-подключению.' : 'Доступные страны появятся после привязки аккаунта.'}</span></section>
      <section className="card subscription-card"><div className="card-heading"><h2>Ваша подписка</h2><span className="max-badge">MAX</span></div><strong className="subscription-title">{vpn ? subscriptionLabel(vpn) : 'Состояние неизвестно'}</strong><p>{!vpn || vpn.subscription.status === 'unknown' ? 'Ожидаем данные от аккаунта TeaVPN.' : vpn.subscription.expired ? `Срок доступа${formatDate(vpn.subscription.expiresAt) ? ` завершился ${formatDate(vpn.subscription.expiresAt)}` : ' истёк'}. Продлите подписку в личном кабинете. Привязка роутера к аккаунту сохранена.` : vpn.subscription.status === 'lifetime' ? 'Пожизненный доступ к TeaVPN.' : vpn.subscription.status === 'unpaid' ? 'Оплатите подписку, чтобы включить VPN.' : formatDate(vpn.subscription.expiresAt) ? `Действует до ${formatDate(vpn.subscription.expiresAt)}` : 'Срок действия доступен в личном кабинете.'}</p><a className={`button ${vpn?.subscription.status === 'unpaid' ? '' : 'outline'}`} href={safeTeaUrl(vpn?.subscription.paymentUrl)} target="_blank" rel="noopener noreferrer">{vpn?.subscription.expired ? 'Продлить подписку TeaVPN' : vpn?.subscription.status === 'unpaid' ? 'Оплатить на сайте TeaVPN' : 'Личный кабинет'} <span aria-hidden="true">↗</span></a></section></div>
    <section className="card pairing-card"><div><h2>Аккаунт TeaVPN</h2><p>{vpn?.pairing.paired ? 'Роутер привязан к вашему аккаунту.' : 'Привяжите роутер, чтобы загрузить подписку и страны.'}</p></div>{vpn?.pairing.paired ? <>{confirmUnpair ? <div className="unpair-confirm"><span>Отвязать роутер и выключить VPN?</span><button className="text-button danger" disabled={!ready} onClick={() => { void unpair(); setConfirmUnpair(false); }}>Отвязать</button><button className="text-button" disabled={pending} onClick={() => setConfirmUnpair(false)}>Отмена</button></div> : <button className="text-button subtle" disabled={!ready} onClick={() => setConfirmUnpair(true)}>Отвязать роутер</button>}</> : pairCode && !expiredPairing ? <div className="pair-flow"><div><span className="eyebrow">КОД ПОДТВЕРЖДЕНИЯ</span><strong className="pair-code">{pairCode}</strong></div><a className="button outline" href={safeTeaUrl(vpn?.pairing.verificationUriComplete ?? vpn?.pairing.verificationUri)} target="_blank" rel="noopener noreferrer">Подтвердить на сайте ↗</a><span className="helper">После подтверждения данные обновятся автоматически.</span></div> : <button className="button outline" disabled={!ready} onClick={() => void pair()}>{expiredPairing ? 'Получить новый код' : 'Привязать аккаунт'}</button>}</section>
    <section className="card exceptions-card"><div className="card-heading"><div><h2>Сайты без VPN</h2><p>Эти домены и их поддомены будут открываться напрямую. Для остальных сайтов VPN продолжит работать.</p></div><span className="tiny-label">{vpn?.bypassDomains.length ?? 0} правил</span></div><form className="domain-form" onSubmit={addDomain}><label className="sr-only" htmlFor="bypass-domain">Домен без VPN</label><input id="bypass-domain" placeholder="Например, example.com" value={domain} onChange={event => { setDomain(event.target.value); setDomainError(''); }} disabled={!ready} maxLength={253} autoCapitalize="none" autoComplete="off" spellCheck={false}/><button className="button" disabled={!ready || !domain.trim()}>Добавить сайт</button></form>{domainError && <p className="field-error" role="alert">{domainError}</p>}<div className="domains-list">{vpn?.bypassDomains.map(item => <div className="domain-row" key={item}><span className="domain-symbol"><Icon name="globe" size={18}/></span><span>{item}</span><span className="direct-label">Напрямую</span><button className="icon-button" aria-label={`Удалить ${item}`} disabled={!ready} onClick={() => void remove(item)}><Icon name="close" size={17}/></button></div>)}</div>{vpn && !vpn.bypassDomains.length && <p className="empty-domains">Исключений пока нет. Добавьте сайт, которому нужен прямой доступ.</p>}<p className="helper exception-note">Для отдельных страниц внутри сайта правило создать нельзя. Уже открытые соединения могут потребовать перезагрузки страницы.</p></section>
  </>;
}
const wifiNetworks = [
  { suffix: 'Vpn5g', label: '5 ГГц с VPN', defaultSsid: 'teavpn_5' },
  { suffix: '5g', label: '5 ГГц без VPN', defaultSsid: 'tea_5' },
  { suffix: '2g', label: '2,4 ГГц без VPN', defaultSsid: 'tea_2.4' },
] as const;
type WifiSuffix = typeof wifiNetworks[number]['suffix'];
type WifiDraft = { ssid: string; security: WifiSecurity; securityEdited: boolean; password: string; passwordRequired: boolean };
function wifiDrafts(status: RouterStatus | null): Record<WifiSuffix, WifiDraft> {
  return Object.fromEntries(wifiNetworks.map(({ suffix, defaultSsid }) => [suffix, {
    ssid: status?.wifi[`ssid${suffix}`] ?? defaultSsid,
    security: status?.wifi[`security${suffix}`] ?? 'protected', securityEdited: false, password: '',
    passwordRequired: status?.wifi[`security${suffix}`] === 'open' || status?.wifi[`hasPassword${suffix}`] === false,
  }])) as Record<WifiSuffix, WifiDraft>;
}
function Settings({ status, disabled, saveWifi, ensureWifi, saveWan }: {
  status: RouterStatus | null; disabled: boolean;
  saveWifi: (values: WifiUpdate) => Promise<boolean>; ensureWifi: () => Promise<boolean>;
  saveWan: (values: { mode: 'dhcp' | 'pppoe'; username?: string; password?: string }) => Promise<boolean>;
}) {
  const [networks, setNetworks] = useState(() => wifiDrafts(status));
  const [mode, setMode] = useState<'dhcp' | 'pppoe'>(status?.router.wanProtocol === 'pppoe' ? 'pppoe' : 'dhcp'), [username, setUsername] = useState(''), [wanPassword, setWanPassword] = useState(''), [error, setError] = useState('');
  const initialized = useRef(Boolean(status));
  useEffect(() => {
    if (status && !initialized.current) { initialized.current = true; setNetworks(wifiDrafts(status)); setMode(status.router.wanProtocol === 'pppoe' ? 'pppoe' : 'dhcp'); }
  }, [status]);
  const split = status?.wifi.splitConfigured === true;
  const visibleNetworks = wifiNetworks.filter(network => split || network.suffix !== 'Vpn5g');
  function editNetwork(suffix: WifiSuffix, patch: Partial<WifiDraft>) {
    setNetworks(current => ({ ...current, [suffix]: { ...current[suffix], ...patch } })); setError('');
  }
  async function wifiSubmit(event: FormEvent) {
    event.preventDefault(); setError('');
    const bytes = (value: string) => new TextEncoder().encode(value).length;
    for (const { suffix, label } of visibleNetworks) {
      const { ssid, security, password, passwordRequired } = networks[suffix];
      if (!(bytes(ssid) >= 1 && bytes(ssid) <= 32) || /[\u0000-\u001f\u007f]/.test(ssid)) { setError(`Имя сети ${label}: от 1 до 32 байт без управляющих символов.`); return; }
      if (security === 'protected' && ((passwordRequired && !password) || (password && (!/^[\x20-\x7e]{8,63}$/.test(password) || password.trim() !== password)))) {
        setError(`Пароль сети ${label}: 8–63 символа латиницей, цифры и знаки, без пробелов по краям.`); return;
      }
    }
    if (split && [networks['2g'].ssid, networks['5g'].ssid].includes(networks.Vpn5g.ssid)) {
      setError('Задайте отдельное имя для сети с VPN, чтобы отличать её от сетей с обычным интернетом.'); return;
    }
    const values: WifiUpdate = { ssid2g: networks['2g'].ssid, ssid5g: networks['5g'].ssid, ...(split ? { ssidVpn5g: networks.Vpn5g.ssid } : {}) };
    for (const { suffix } of visibleNetworks) {
      const { security, securityEdited, password } = networks[suffix];
      if (security === 'open' || securityEdited) values[`security${suffix}`] = security;
      if (security === 'protected' && password) values[`password${suffix}`] = password;
    }
    if (await saveWifi(values)) {
      setNetworks(current => Object.fromEntries(wifiNetworks.map(({ suffix }) => [suffix, {
        ...current[suffix], password: '', securityEdited: false, passwordRequired: current[suffix].security === 'open',
      }])) as Record<WifiSuffix, WifiDraft>);
    }
  }
  return <>
    <div className="page-heading"><div><h1>Настройки сети</h1><p>Wi-Fi и подключение к интернету</p></div></div>
    {error && <p role="alert" className="field-error">{error}</p>}
    {status?.wifi.splitConfigured === false && <section className="card wifi-setup-card"><h2>Три сети Wi-Fi</h2><p>Создайте teavpn_5 с VPN, tea_5 и tea_2.4 с обычным интернетом. Имена будут заменены на стандартные; после настройки подключитесь к нужной сети заново. Текущая защита Wi-Fi сохранится.</p><button className="button" disabled={disabled} onClick={() => void ensureWifi()}>Настроить три сети</button></section>}
    <div className="settings-grid">
      <section className="card">
        <div className="card-heading"><h2><Icon name="wifi"/>Настройки Wi-Fi</h2></div>
        {split && <p className="helper">Три сети работают одновременно. VPN и подписка относятся к сети {status.wifi.ssidVpn5g}; две другие сети используют обычный интернет.</p>}
        <form className="settings-form" onSubmit={wifiSubmit}>
          {visibleNetworks.map(({ suffix, label }) => {
            const network = networks[suffix];
            const networkLabel = split ? label : label.replace(' без VPN', '');
            return <fieldset className="wifi-network-editor" disabled={disabled} key={suffix}>
              <legend>{networkLabel}</legend>
              <label>Имя сети {networkLabel}<input value={network.ssid} onChange={event => editNetwork(suffix, { ssid: event.target.value })} required/></label>
              <label>Защита сети {networkLabel}<select value={network.security} onChange={event => {
                const security = event.target.value as WifiSecurity;
                editNetwork(suffix, { security, securityEdited: true, ...(security === 'open' ? { password: '' } : {}) });
              }}><option value="protected">Защищённая — с паролем (WPA2)</option><option value="open">Открытая — без пароля</option></select></label>
              {network.security === 'protected' && <label>Новый пароль сети {networkLabel}<input type="password" autoComplete="new-password"
                placeholder={network.passwordRequired ? 'Не менее 8 символов' : 'Оставьте пустым, чтобы сохранить текущий'}
                value={network.password} onChange={event => editNetwork(suffix, { password: event.target.value })} maxLength={63}/></label>}
              {network.security === 'open' && <p className="helper">Подключение к этой сети будет без пароля.</p>}
              {split && <p className="helper">{suffix === 'Vpn5g' ? 'VPN применяется к устройствам, подключённым к этой сети.' : 'Обычный интернет без VPN, независимо от состояния подписки.'}</p>}
            </fieldset>;
          })}
          <p className="helper">После изменения имени или пароля подключитесь к сети заново. Пустой пароль сохраняет текущий пароль соответствующей сети.</p>
          <button className="button" disabled={disabled}>Сохранить Wi-Fi</button>
        </form>
      </section>
      <section className="card"><div className="card-heading"><h2><Icon name="globe"/>Интернет</h2></div><form className="settings-form" onSubmit={async event => { event.preventDefault(); if (await saveWan({ mode, ...(mode === 'pppoe' ? { username, password: wanPassword } : {}) })) setWanPassword(''); }}><label>Тип подключения<select value={mode} disabled={disabled} onChange={event => setMode(event.target.value as 'dhcp' | 'pppoe')}><option value="dhcp">Динамический IP (DHCP)</option><option value="pppoe">PPPoE</option></select></label>{mode === 'pppoe' && <><label>Логин провайдера<input autoComplete="off" value={username} onChange={event => setUsername(event.target.value)} required disabled={disabled} maxLength={128}/></label><label>Пароль провайдера<input type="password" autoComplete="off" value={wanPassword} onChange={event => setWanPassword(event.target.value)} required disabled={disabled} maxLength={128}/></label></>}<p className="helper">Кабель от основного роутера обычно использует DHCP. При прямом подключении кабеля провайдера выберите выданные им параметры. Для VLAN, статического IP и других вариантов откройте «Дополнительно».</p><button className="button" disabled={disabled}>Сохранить интернет</button></form></section>
    </div>
  </>;
}
