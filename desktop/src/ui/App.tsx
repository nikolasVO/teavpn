import { useEffect, useRef, useState, useSyncExternalStore, type CSSProperties, type FormEvent, type ReactNode } from 'react';
import { createAppStore, SERVERS, formatDuration, resolveLanguage, validateAuth, validateEmail } from '../core/model';

type Store = ReturnType<typeof createAppStore>;
type Snapshot = ReturnType<Store['getSnapshot']>;
type Route = Snapshot['route'];
type Settings = Snapshot['settings'];
type DialogContent = { title: string; body: string; confirm?: string; action?: () => void; destructive?: boolean };
type ExternalKey = 'website' | 'support' | 'privacy' | 'terms';
const asset = (name: string) => `/assets/${name}.svg`;

function Icon({ name, size = 22, className = '' }: { name: string; size?: number; className?: string }) {
  return <span aria-hidden="true" className={`icon ${className}`} style={{ '--icon': `url("${asset(name)}")`, width: size, height: size } as CSSProperties} />;
}
function Flag({ id, className = '' }: { id: string; className?: string }) {
  return <img className={`flag ${className}`} src={asset(`flag_${id}`)} alt="" />;
}
function Button({ children, onClick, kind = 'primary', icon, className = '', disabled, type = 'button', testId }: {
  children: ReactNode; onClick?: () => void; kind?: 'primary' | 'secondary' | 'quiet' | 'danger'; icon?: string; className?: string; disabled?: boolean; type?: 'button' | 'submit'; testId?: string;
}) {
  return <button type={type} data-testid={testId} className={`button button-${kind} ${className}`} onClick={onClick} disabled={disabled}>{icon && <Icon name={icon} size={19} />}{children}</button>;
}
function Card({ children, className = '' }: { children: ReactNode; className?: string }) { return <section className={`card ${className}`}>{children}</section>; }
function Notice({ children, title, warning = false }: { children: ReactNode; title?: string; warning?: boolean }) {
  return <div className={`notice ${warning ? 'notice-warning' : ''}`}><Icon name={warning ? 'info' : 'shield'} size={20} /><div>{title && <strong>{title}</strong>}<p>{children}</p></div></div>;
}
function Toggle({ title, subtitle, checked, onChange }: { title: string; subtitle: string; checked: boolean; onChange: (value: boolean) => void }) {
  return <label className="setting-row"><span><strong>{title}</strong><small>{subtitle}</small></span><input type="checkbox" role="switch" checked={checked} onChange={e => onChange(e.target.checked)} /><span className="toggle-track" aria-hidden="true" /></label>;
}
function MenuRow({ title, subtitle, icon, onClick, trailing }: { title: string; subtitle?: string; icon: string; onClick: () => void; trailing?: string }) {
  return <button className="menu-row" onClick={onClick}><span className="menu-icon"><Icon name={icon} /></span><span className="menu-label"><strong>{title}</strong>{subtitle && <small>{subtitle}</small>}</span>{trailing && <span className="row-trailing">{trailing}</span>}<Icon name="chevron" size={16} /></button>;
}
function Modal({ content, close, cancelLabel, okLabel }: { content: DialogContent | null; close: () => void; cancelLabel: string; okLabel: string }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (content && !ref.current?.open) ref.current?.showModal();
    if (!content && ref.current?.open) ref.current?.close();
  }, [content]);
  return <dialog ref={ref} className="modal" aria-labelledby="dialog-title" onCancel={e => { e.preventDefault(); close(); }} onClick={e => { if (e.target === ref.current) close(); }}>
    {content && <div className="modal-inner"><span className="modal-symbol"><Icon name={content.destructive ? 'power' : 'info'} size={26} /></span><h2 id="dialog-title">{content.title}</h2><p>{content.body}</p><div className="modal-actions">{content.action && <Button kind="secondary" onClick={close}>{cancelLabel}</Button>}<Button testId="dialog.confirm" kind={content.destructive ? 'danger' : 'primary'} onClick={() => { const action = content.action; close(); action?.(); }}>{content.confirm || okLabel}</Button></div></div>}
  </dialog>;
}

export default function App() {
  const [store] = useState(() => createAppStore({
    getItem: key => window.localStorage.getItem(key),
    setItem: (key, value) => window.localStorage.setItem(key, value),
    removeItem: key => window.localStorage.removeItem(key),
  }));
  const state = useSyncExternalStore(store.subscribe, store.getSnapshot);
  const [systemLanguage, setSystemLanguage] = useState(navigator.language);
  const interactionEpoch = useRef(0);
  const [systemDark, setSystemDark] = useState(() => window.matchMedia('(prefers-color-scheme: dark)').matches);
  const [dialog, setDialog] = useState<DialogContent | null>(null);
  const [toast, setToast] = useState('');
  const [search, setSearch] = useState('');
  const [now, setNow] = useState(Date.now());
  const [info, setInfo] = useState({ version: '—', platform: '', arch: '' });
  const [faq, setFaq] = useState<number | null>(0);
  const viewRef = useRef<HTMLDivElement>(null);
  const lang = resolveLanguage(state.settings.language, systemLanguage);
  const t = (ru: string, en: string) => lang === 'ru' ? ru : en;
  const theme = state.settings.theme === 'system' ? (systemDark ? 'dark' : 'light') : state.settings.theme;
  const selectedServer = SERVERS.find(server => server.id === (state.settings.autoServer ? 'nl' : state.settings.selectedServerId)) || SERVERS[0];
  const country = (server: typeof selectedServer) => lang === 'ru' ? server.countryRu : server.countryEn;
  const city = (server: typeof selectedServer) => lang === 'ru' ? server.cityRu : server.cityEn;
  const accessText = state.access === 'active' ? t('Активен · Демо', 'Active · Demo') : state.access === 'expired' ? t('Срок истёк', 'Expired') : t('Нет подписки', 'No subscription');
  const phase = state.connection.phase;
  const active = phase === 'demoActive';
  const connecting = phase === 'connecting';
  const statusText = active ? t('Демо включено', 'Demo is running') : connecting ? t('Демо-подключение…', 'Demo connecting…') : phase === 'error' ? t('Ошибка подключения', 'Connection error') : phase === 'offline' ? t('Нет интернета', 'No internet') : t('Не подключено', 'Not connected');
  const deviceCount = state.devicesRemoved ? 1 : 2;
  const platformName = info.platform === 'darwin' ? 'macOS' : info.platform === 'win32' ? 'Windows' : info.platform === 'linux' ? 'Linux' : t('Компьютер', 'Desktop');
  const architectureName = info.platform === 'darwin' ? (info.arch === 'arm64' ? 'Apple Silicon' : info.arch === 'x64' ? 'Intel' : '') : info.arch;
  const expiry = new Intl.DateTimeFormat(lang === 'ru' ? 'ru-RU' : 'en-GB', { day: 'numeric', month: 'long', year: 'numeric' }).format(state.exampleExpiry);
  const navigate = (route: Route) => { store.navigate(route); setToast(''); };
  const notify = (message: string) => setToast(message);
  const openExternal = async (key: ExternalKey) => {
    const epoch = interactionEpoch.current;
    if (!window.teaDesktop) { notify(t('Открытие внешних ссылок доступно в настольном приложении.', 'External links are available in the desktop app.')); return; }
    try {
      const result = await window.teaDesktop.openExternal(key);
      if (epoch !== interactionEpoch.current) return;
      if (!result.ok) notify(t('Ссылка пока не настроена или её не удалось открыть.', 'The link is not configured yet or could not be opened.'));
    } catch { if (epoch !== interactionEpoch.current) return; notify(t('Не удалось открыть ссылку.', 'Could not open the link.')); }
  };
  const requestLogout = () => setDialog({ title: t('Завершить демосеанс?', 'Leave the demo?'), body: t('Подключение остановится, тестовый доступ и список устройств сбросятся. Тема, язык и настройки сохранятся.', 'The connection will stop and demo access and devices will reset. Your theme, language and preferences will be kept.'), confirm: t('Выйти', 'Leave'), destructive: true, action: () => { store.logout(); setToast(''); } });
  const requestReset = () => setDialog({ title: t('Сбросить настройки?', 'Reset preferences?'), body: t('Тема, язык, сервер и параметры подключения вернутся к исходным. Демоподключение остановится. Статус тестовой подписки сохранится.', 'Theme, language, server and connection settings will return to defaults. The demo connection will stop. Demo access will be kept.'), confirm: t('Сбросить', 'Reset'), destructive: true, action: () => { store.resetSettings(); notify(t('Настройки сброшены.', 'Preferences reset.')); } });

  useEffect(() => { const media = window.matchMedia('(prefers-color-scheme: dark)'); const handler = () => setSystemDark(media.matches); media.addEventListener('change', handler); return () => media.removeEventListener('change', handler); }, []);
  useEffect(() => { const onLanguageChange = () => setSystemLanguage(navigator.language); window.addEventListener('languagechange', onLanguageChange); return () => window.removeEventListener('languagechange', onLanguageChange); }, []);
  useEffect(() => { document.documentElement.dataset.theme = theme; document.documentElement.lang = lang; }, [theme, lang]);
  useEffect(() => { if (!toast) return; const id = window.setTimeout(() => setToast(''), 4800); return () => clearTimeout(id); }, [toast]);
  useEffect(() => { setNow(Date.now()); if (!active) return; const id = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(id); }, [active]);
  useEffect(() => { interactionEpoch.current++; viewRef.current?.scrollTo({ top: 0 }); setDialog(null); setToast(''); }, [state.route, state.inDemo]);
  useEffect(() => { let live = true; window.teaDesktop?.getInfo().then(value => { if (live) setInfo(value); }).catch(() => {}); return () => { live = false; store.disconnect(); }; }, [store]);

  const navItems: { route: Route; label: string; icon: string }[] = [
    { route: 'home', label: t('Главная', 'Home'), icon: 'home' },
    { route: 'servers', label: t('Серверы', 'Servers'), icon: 'globe' },
    { route: 'subscription', label: t('Подписка', 'Access'), icon: 'card' },
    { route: 'profile', label: t('Профиль', 'Profile'), icon: 'user' },
    { route: 'settings', label: t('Настройки', 'Settings'), icon: 'settings' },
  ];
  const titles: Partial<Record<Route, [string, string]>> = {
    home: [t('Ваше соединение', 'Your connection'), t('Всё важное — в одном месте.', 'Everything you need, in one place.')],
    servers: [t('Выберите сервер', 'Choose a server'), t('Знакомые страны. Один простой выбор.', 'Familiar locations. One simple choice.')],
    subscription: [t('Моя подписка', 'My access'), t('Ваш доступ и подключённые устройства.', 'Your access and connected devices.')],
    profile: [t('Ваш профиль', 'Your profile'), t('Аккаунт, устройства и поддержка.', 'Account, devices and support.')],
    settings: [t('Настройки', 'Settings'), t('Пусть приложение работает по-вашему.', 'Make TEA VPN feel like yours.')],
    appearance: [t('Тема оформления', 'Appearance'), t('Комфортно в любое время суток.', 'Comfortable at any time of day.')],
    language: [t('Язык приложения', 'App language'), t('Изменения применяются сразу.', 'Changes take effect immediately.')],
    vpn: [t('Настройки подключения', 'Connection settings'), t('Простое управление демосеансом.', 'Simple controls for your demo session.')],
    notifications: [t('Уведомления', 'Notifications'), t('Только то, что важно для вас.', 'Only what matters to you.')],
    devices: [t('Мои устройства', 'My devices'), t('Управляйте локальным списком демоустройств.', 'Manage your local list of demo devices.')],
    help: [t('Помощь рядом', 'Here to help'), t('Ответы на частые вопросы о приложении.', 'Answers to common questions about the app.')],
    about: [t('О приложении', 'About TEA VPN'), t('Один знакомый интерфейс на всех устройствах.', 'One familiar experience on every device.')],
    demo: [t('Тестовые состояния', 'Demo scenarios'), t('Попробуйте разные сценарии без сервера.', 'Explore different scenarios without a server.')],
    permission: [t('Пробное подключение', 'Try a demo connection'), t('Посмотрите, как работает интерфейс.', 'See how the connection interface works.')],
    activated: [t('Демодоступ активирован', 'Demo access activated'), t('Можно продолжить знакомство с приложением.', 'You can continue exploring the app.')],
  };

  function ServerButton({ automatic = false, server = selectedServer }: { automatic?: boolean; server?: typeof selectedServer }) {
    const checked = automatic ? state.settings.autoServer : !state.settings.autoServer && state.settings.selectedServerId === server.id;
    return <button data-testid={automatic ? 'server.auto' : `server.${server.id}`} className={`server-tile ${checked ? 'is-selected' : ''}`} onClick={() => store.selectServer(automatic ? null : server.id)} aria-pressed={checked}>
      <span className={`server-flag ${automatic ? 'server-auto' : ''}`}>{automatic ? <Icon name="spark" size={26} /> : <Flag id={server.id} />}</span>
      <span className="server-label"><strong>{automatic ? t('Автоматически', 'Automatic') : country(server)}</strong><small>{automatic ? t('Нидерланды · демосервер', 'Netherlands · demo server') : city(server)}</small></span>
      <span className={`selection-circle ${checked ? 'checked' : ''}`}>{checked && <Icon name="check" size={13} />}</span>
    </button>;
  }
  function Home() {
    return <div className="dashboard-grid">
      <Card className={`connection-card ${active ? 'connection-active' : ''}`}>
        <div className="card-topline"><span className={`status-dot ${active ? 'status-dot-active' : connecting ? 'status-dot-busy' : ''}`} /><span data-testid="connection.status">{statusText}</span><span className="tag">{t('ДЕМО', 'DEMO')}</span></div>
        <div className="power-area"><div className="orb-ring ring-outer" /><div className="orb-ring ring-inner" /><button data-testid="connection.power" className={`power-button ${connecting ? 'is-connecting' : ''}`} onClick={() => store.requestConnection()} aria-label={active || connecting ? t('Остановить демоподключение', 'Stop demo connection') : t('Запустить демоподключение', 'Start demo connection')}>
          {connecting ? <span className="spinner" /> : <Icon name={active ? 'check' : 'power'} size={60} />}
        </button></div>
        <h2 className="connection-heading">{active ? t('Демо работает', 'Demo is running') : connecting ? t('Подключаем…', 'Connecting…') : t('Готовы начать?', 'Ready to begin?')}</h2>
        <p className="connection-caption">{active ? t('Демо-сеанс', 'Demo session') + ' · ' + formatDuration(Math.max(0, (now - (state.connection.startedAt || now)) / 1000)) : connecting ? t('Нажмите ещё раз, чтобы отменить.', 'Click again to cancel.') : t('Нажмите кнопку и посмотрите демоподключение.', 'Press the button to try a demo connection.')}</p>
        {(phase === 'error' || phase === 'offline') && <div className="connection-error"><Icon name="info" size={18} /><span>{t('Включён тестовый сценарий. ', 'A test scenario is enabled. ')}<button onClick={() => navigate('demo')}>{t('Изменить', 'Change')}</button></span></div>}
        <div className="connection-disclaimer"><Icon name="shield" size={17} /><span>{t('Деморежим · Трафик не защищён', 'Demo mode · Traffic is not protected')}</span></div>
      </Card>
      <div className="dashboard-side">
        <Card className="current-server"><div className="section-heading"><span>{t('ВАША ЛОКАЦИЯ', 'YOUR LOCATION')}</span><span className="tag tag-muted">{state.settings.autoServer ? t('АВТО', 'AUTO') : t('ВЫБРАНО', 'SELECTED')}</span></div><div className="location-title"><Flag id={selectedServer.id} /><div><h3>{country(selectedServer)}</h3><p>{city(selectedServer)}</p></div></div><div className="detail-line"><span>{t('Сервер', 'Server')}</span><strong>{t('Локальный пример', 'Local example')}</strong></div><Button kind="secondary" icon="globe" onClick={() => navigate('servers')}>{t('Изменить локацию', 'Change location')}</Button></Card>
        <Card className="access-mini"><div className="section-heading"><span>TEA PLUS</span><Icon name="spark" size={20} /></div><h3>{accessText}</h3><p>{state.access === 'active' ? t('Тестовый срок до ', 'Example expiry: ') + expiry : t('Выберите тестовый статус во вкладке подписки.', 'Choose a test status in the Access tab.')}</p><button className="text-link" onClick={() => navigate('subscription')}>{t('Управление доступом', 'Manage access')}<Icon name="chevron" size={15} /></button></Card>
      </div>
      <Card className="traffic-card"><div><span className="metric-icon">↓</span><span><small>{t('Получено', 'Downloaded')}</small><strong>— <em>MB</em></strong></span></div><div><span className="metric-icon">↑</span><span><small>{t('Отправлено', 'Uploaded')}</small><strong>— <em>MB</em></strong></span></div><p>{t('Статистика появится после подключения настоящего VPN.', 'Statistics will be available with a real VPN connection.')}</p></Card>
    </div>;
  }
  function Servers() {
    const query = search.trim().toLocaleLowerCase();
    const found = SERVERS.filter(server => [server.countryRu, server.countryEn, server.cityRu, server.cityEn].some(value => value.toLocaleLowerCase().includes(query)));
    return <><div className="server-toolbar"><label className="search-field"><Icon name="globe" size={19} /><input data-testid="server.search" aria-label={t('Поиск страны или города', 'Search country or city')} value={search} onChange={e => setSearch(e.target.value)} placeholder={t('Найти страну или город', 'Find a country or city')} />{search && <button onClick={() => setSearch('')} aria-label={t('Очистить поиск', 'Clear search')}>×</button>}</label><span className="muted small">{t('5 локаций · демонстрационный список', '5 locations · demo catalogue')}</span></div>{ServerButton({ automatic: true })}<div className="section-heading list-heading"><span>{t('ВСЕ ЛОКАЦИИ', 'ALL LOCATIONS')}</span><span>{found.length}</span></div><div className="server-grid">{found.map(server => <div key={server.id}>{ServerButton({ server })}</div>)}</div>{found.length === 0 && <Card className="empty-state"><Icon name="globe" size={32} /><h3>{t('Локация не найдена', 'Location not found')}</h3><p>{t('Попробуйте название другой страны или города.', 'Try another country or city name.')}</p><Button kind="secondary" onClick={() => setSearch('')}>{t('Показать все', 'Show all')}</Button></Card>}<Notice>{t('Выбор сохранится на этом компьютере. В демоверсии IP-адрес не меняется.', 'Your selection is saved on this computer. Demo mode does not change your IP address.')}</Notice></>;
  }
  function Subscription() {
    return <div className="two-column"><div><Card className="plan-card"><div className="plan-top"><span className="plan-icon"><Icon name="spark" size={26} /></span><span>TEA PLUS</span><span className="tag">{t('ДЕМО', 'DEMO')}</span></div><h2>{accessText}</h2><p>{state.access === 'active' ? t('Пример доступа до ', 'Example access until ') + expiry : t('Это выбранное тестовое состояние.', 'This is the selected test state.')}</p><div className="plan-features"><span><Icon name="check" size={17} />{t('Пять локаций', 'Five locations')}</span><span><Icon name="monitor" size={17} />{t('Устройства: ', 'Devices: ') + deviceCount + ' / 5'}</span></div><Button kind="secondary" onClick={() => navigate('demo')}>{t('Тестовые состояния доступа', 'Try access scenarios')}</Button></Card><Notice warning title={t('Это демонстрационный доступ', 'This is demo access')}>{t('Статус не связан с оплатой. Реальные подписки будут доступны после подключения сервера.', 'This status is not linked to payment. Real access requires a server integration.')}</Notice></div><div><Card className="padded"><h3>{t('Ваши устройства', 'Your devices')}</h3><p className="muted">{t('Знакомый TEA VPN на телефоне и компьютере.', 'The same TEA VPN on your phone and computer.')}</p><MenuRow icon="monitor" title={t('Мои устройства', 'My devices')} subtitle={t('Локальный демонстрационный список', 'Local demo device list')} onClick={() => navigate('devices')} /><Button kind="secondary" className="full-width" icon="external" onClick={() => void openExternal('website')}>{t('Открыть сайт TEA VPN', 'Open TEA VPN website')}</Button><p className="fine-print">{t('Переход на сайт не меняет статус доступа.', 'Opening the website does not change your access status.')}</p></Card></div></div>;
  }
  function Profile() {
    return <div className="two-column"><div><Card className="profile-card"><div className="avatar"><Icon name="user" size={38} /></div><div><span className="eyebrow">{t('ЛОКАЛЬНЫЙ ПРОФИЛЬ', 'LOCAL PROFILE')}</span><h2>demo@teavpn.example</h2><p>{t('Демонстрация без авторизации', 'Explore without signing in')}</p></div></Card><Card className="menu-card"><MenuRow icon="monitor" title={t('Мои устройства', 'My devices')} subtitle={t('Локальный список · ', 'Local list · ') + deviceCount + ' / 5'} onClick={() => navigate('devices')} /><MenuRow icon="card" title={t('Моя подписка', 'My access')} subtitle={accessText} onClick={() => navigate('subscription')} /><MenuRow icon="settings" title={t('Настройки приложения', 'App preferences')} subtitle={t('Тема, язык и подключение', 'Appearance, language and connection')} onClick={() => navigate('settings')} /></Card><Button testId="profile.logout" kind="danger" icon="power" onClick={requestLogout}>{t('Выйти из демоверсии', 'Leave the demo')}</Button></div><Card className="padded support-card"><span className="support-symbol"><Icon name="support_telegram" size={32} /></span><h3>{t('Мы рядом', 'Here when you need us')}</h3><p>{t('Поможем разобраться с приложением и подключением.', 'Get help with the app and connection.')}</p><Button kind="secondary" onClick={() => void openExternal('support')}>{t('Поддержка в Telegram', 'Telegram support')}</Button><button className="text-link" onClick={() => navigate('help')}>{t('Частые вопросы', 'Common questions')}<Icon name="chevron" size={15} /></button></Card></div>;
  }
  function Devices() {
    return <div className="narrow-content"><div className="section-heading"><span>{t('ЛОКАЛЬНЫЙ СПИСОК', 'LOCAL DEVICE LIST')}</span><span>{deviceCount} / 5</span></div><Card className="device-card"><span className="device-icon"><Icon name="monitor" size={30} /></span><div><h3>{platformName}{architectureName ? ` · ${architectureName}` : ''}</h3><p>{t('Этот компьютер', 'This computer')}</p></div><span className="tag tag-green">{t('ТЕКУЩЕЕ', 'CURRENT')}</span></Card>{!state.devicesRemoved && <Card className="device-card"><span className="device-icon"><Icon name="phone" size={30} /></span><div><h3>{t('Мобильное приложение', 'Mobile app')}</h3><p>{t('Пример другого демоустройства', 'Example of another demo device')}</p></div><span className="tag tag-muted">{t('ДЕМО', 'DEMO')}</span></Card>}<Notice>{t('Список хранится только на этом компьютере. Удаление не завершает реальные сеансы на других устройствах.', 'This list is stored only on this computer. Removing a demo device does not end any real sessions.')}</Notice><Button kind="secondary" disabled={state.devicesRemoved} onClick={() => setDialog({ title: t('Убрать другие демоустройства?', 'Remove other demo devices?'), body: t('В локальном списке останется только этот компьютер.', 'Only this computer will remain in the local list.'), confirm: t('Убрать устройства', 'Remove devices'), action: () => store.removeOtherDevices() })}>{t('Убрать другие демоустройства', 'Remove other demo devices')}</Button></div>;
  }
  const themeLabel = state.settings.theme === 'dark' ? t('Тёмная', 'Dark') : state.settings.theme === 'light' ? t('Светлая', 'Light') : t('Как в системе', 'System');
  function SettingsPage() {
    return <div className="two-column settings-columns"><div><span className="eyebrow section-eyebrow">{t('ПРИЛОЖЕНИЕ', 'APPLICATION')}</span><Card className="menu-card"><MenuRow icon="moon" title={t('Тема оформления', 'Appearance')} trailing={themeLabel} onClick={() => navigate('appearance')} /><MenuRow icon="globe" title={t('Язык приложения', 'App language')} trailing={state.settings.language === 'system' ? t('Системный', 'System') : state.settings.language === 'ru' ? 'Русский' : 'English'} onClick={() => navigate('language')} /><MenuRow icon="bell" title={t('Уведомления', 'Notifications')} onClick={() => navigate('notifications')} /></Card><span className="eyebrow section-eyebrow">{t('ПОДКЛЮЧЕНИЕ', 'CONNECTION')}</span><Card className="menu-card"><MenuRow icon="shield" title={t('Настройки VPN', 'VPN preferences')} subtitle={t('Автоподключение и выбор сервера', 'Auto-connect and server selection')} onClick={() => navigate('vpn')} /><MenuRow icon="settings" title={t('Тестовые состояния', 'Demo scenarios')} subtitle={t('Доступ, ошибки и отсутствие сети', 'Access, errors and offline mode')} onClick={() => navigate('demo')} /></Card><Button kind="quiet" onClick={requestReset}>{t('Сбросить настройки', 'Reset preferences')}</Button></div><Card className="settings-tip"><span className="tip-symbol"><Icon name="settings" size={30} /></span><h3>{t('Всё под рукой', 'Make yourself at home')}</h3><p>{t('Настройки применяются сразу и сохраняются на этом компьютере.', 'Preferences apply immediately and are saved on this computer.')}</p><div className="tip-rule" /><p className="small">{t('Один интерфейс. Windows, Linux и macOS.', 'One experience. Windows, Linux and macOS.')}</p></Card></div>;
  }
  function Appearance() {
    return <div className="narrow-content"><div className="theme-grid">{(['light', 'dark', 'system'] as const).map(mode => <button data-testid={`theme.${mode}`} key={mode} className={`theme-choice ${state.settings.theme === mode ? 'selected' : ''}`} onClick={() => store.updateSettings({ theme: mode })} aria-pressed={state.settings.theme === mode}><div className={`theme-preview preview-${mode}`}><div className="preview-sidebar"><b>T</b><i /><i /><i /></div><div className="preview-main"><i /><div className="preview-orb"><Icon name="power" size={23} /></div><span /></div></div><span className="theme-choice-label">{mode === 'dark' ? t('Тёмная', 'Dark') : mode === 'light' ? t('Светлая', 'Light') : t('Как в системе', 'System')}<span className={`selection-circle ${state.settings.theme === mode ? 'checked' : ''}`}>{state.settings.theme === mode && <Icon name="check" size={12} />}</span></span></button>)}</div><Notice>{t('Тема меняется без перезапуска. В системном режиме приложение следует настройкам компьютера.', 'No restart needed. System mode follows your computer’s appearance settings.')}</Notice></div>;
  }
  function Language() {
    return <div className="narrow-content"><Card className="choice-list">{(['system', 'ru', 'en'] as const).map(language => <button data-testid={`language.${language}`} className="choice-row" key={language} onClick={() => store.updateSettings({ language })} aria-pressed={state.settings.language === language}><span><strong>{language === 'system' ? t('Язык системы', 'System language') : language === 'ru' ? 'Русский' : 'English'}</strong><small>{language === 'system' ? t('Следовать настройкам компьютера', 'Follow your computer settings') : language === 'ru' ? 'Russian' : 'Английский'}</small></span><span className={`selection-circle ${state.settings.language === language ? 'checked' : ''}`}>{state.settings.language === language && <Icon name="check" size={12} />}</span></button>)}</Card></div>;
  }
  function ConnectionSettings() {
    return <div className="narrow-content"><Card className="toggle-card"><Toggle title={t('Подключаться при входе', 'Connect when entering')} subtitle={t('Запускать демо при входе в демоверсию', 'Start a connection when entering the demo')} checked={state.settings.autoConnect} onChange={autoConnect => store.updateSettings({ autoConnect })} /><Toggle title={t('Автовыбор сервера', 'Automatic server')} subtitle={t('Сейчас выбирает демосервер в Нидерландах', 'Currently chooses the Netherlands demo server')} checked={state.settings.autoServer} onChange={autoServer => store.updateSettings(autoServer ? { autoServer, selectedServerId: "nl" } : { autoServer })} /><Toggle title={t('Переподключаться', 'Reconnect')} subtitle={t('Сохранённое предпочтение для будущего VPN', 'Saved preference for the future VPN engine')} checked={state.settings.reconnect} onChange={reconnect => store.updateSettings({ reconnect })} /></Card><Notice warning>{t('Демоверсия показывает состояния подключения. Она не запускает системный VPN, автозагрузку приложения или фоновый сервис.', 'Demo mode shows connection states. It does not start a system VPN, launch at login or run a background service.')}</Notice></div>;
  }
  function Notifications() {
    const update = (key: keyof Settings, value: boolean) => store.updateSettings({ [key]: value });
    return <div className="narrow-content"><Card className="toggle-card"><Toggle title={t('Окончание подписки', 'Access expiry')} subtitle={t('Напоминания о сроке доступа', 'Reminders about access expiry')} checked={state.settings.notifyExpiry} onChange={value => update('notifyExpiry', value)} /><Toggle title={t('Проблемы подключения', 'Connection problems')} subtitle={t('Сообщения об ошибках и отключениях', 'Messages about errors and disconnections')} checked={state.settings.notifyErrors} onChange={value => update('notifyErrors', value)} /><Toggle title={t('Состояние VPN', 'VPN status')} subtitle={t('Подключение и отключение', 'Connection and disconnection')} checked={state.settings.notifyStatus} onChange={value => update('notifyStatus', value)} /></Card><Notice>{t('Предпочтения сохраняются локально. Системные уведомления появятся вместе с настоящим VPN.', 'Preferences are saved locally. System notifications will be available with the real VPN.')}</Notice></div>;
  }
  function Demo() {
    return <div className="two-column"><Card className="padded"><span className="eyebrow">{t('ДОСТУП', 'ACCESS')}</span><h3>{t('Статус подписки', 'Access status')}</h3><div className="choice-list">{(['active', 'expired', 'none'] as const).map(access => <button data-testid={`scenario.access.${access}`} key={access} className="choice-row" onClick={() => store.setAccess(access)} aria-pressed={state.access === access}><strong>{access === 'active' ? t('Активен', 'Active') : access === 'expired' ? t('Срок истёк', 'Expired') : t('Нет подписки', 'No subscription')}</strong><span className={`selection-circle ${state.access === access ? 'checked' : ''}`}>{state.access === access && <Icon name="check" size={12} />}</span></button>)}</div></Card><Card className="padded"><span className="eyebrow">{t('ПОДКЛЮЧЕНИЕ', 'CONNECTION')}</span><h3>{t('Как пройдёт следующий сеанс', 'The next connection attempt')}</h3><div className="choice-list">{(['normal', 'error', 'offline'] as const).map(scenario => <button data-testid={`scenario.${scenario}`} key={scenario} className="choice-row" onClick={() => store.setScenario(scenario)} aria-pressed={state.scenario === scenario}><strong>{scenario === 'normal' ? t('Обычный демосеанс', 'Normal demo session') : scenario === 'error' ? t('Ошибка подключения', 'Connection error') : t('Нет интернета', 'No internet')}</strong><span className={`selection-circle ${state.scenario === scenario ? 'checked' : ''}`}>{state.scenario === scenario && <Icon name="check" size={12} />}</span></button>)}</div></Card><div className="span-all"><Notice>{t('Смена состояния остановит текущий демосеанс. Это локальные примеры, которые не меняют оплату и настоящую сеть.', 'Changing a scenario stops the current demo session. These local examples do not change payments or your real network.')}</Notice><div className="button-row"><Button onClick={() => navigate('home')}>{t('Перейти на главную', 'Go to home')}</Button><Button testId="activation.preview" kind="secondary" onClick={() => { store.setAccess('active'); navigate('activated'); }}>{t('Показать активацию', 'Preview activation')}</Button></div></div></div>;
  }
  function Permission() {
    return <Card className="permission-card"><div className="permission-symbol"><Icon name="shield" size={44} /></div><h2>{t('Сейчас — только демонстрация', 'For now, a demonstration')}</h2><p>{t('Кнопка покажет анимацию и таймер подключения. IP-адрес не изменится, VPN-конфигурация не установится, трафик не будет защищён.', 'The button shows a connection animation and timer. Your IP address will not change, no VPN configuration will be installed and traffic will not be protected.')}</p><div className="button-row"><Button testId="permission.accept" icon="power" onClick={() => store.acceptExplanation()}>{t('Запустить демо', 'Start the demo')}</Button><Button kind="secondary" onClick={() => store.back()}>{t('Назад', 'Back')}</Button></div></Card>;
  }
  function Activated() {
    return <Card className="permission-card"><div className="permission-symbol"><Icon name="check" size={44} /></div><h2>{t('Всё готово для демо', 'Ready for the demo')}</h2><p>{t('Тестовый доступ активен. Покупка не выполнялась — здесь показано, как будет выглядеть успешная активация.', 'Demo access is active. No purchase was made — this is a preview of a successful activation.')}</p><Button testId="activation.home" onClick={() => navigate('home')}>{t('Перейти к подключению', 'Go to connection')}</Button></Card>;
  }
  function Help() {
    const items = [
      [t('Почему IP-адрес не меняется?', 'Why is my IP address unchanged?'), t('Пока приложение работает в автономном деморежиме. Оно не создаёт VPN-туннель. Все экраны и настройки можно посмотреть без сервера.', 'The app currently runs in offline demo mode and does not create a VPN tunnel. You can explore its screens and preferences without a server.')],
      [t('Как выбрать другую страну?', 'How do I choose another country?'), t('Откройте «Серверы» в боковом меню и выберите страну. Выбор сохранится на этом компьютере. При смене страны текущий демосеанс остановится.', 'Open Servers in the sidebar and choose a country. Your selection is saved on this computer. Changing location stops the current demo session.')],
      [t('Где моя оплаченная подписка?', 'Where is my paid subscription?'), t('Локальный тестовый статус не связан с оплатой. Доступ вашего аккаунта появится после подключения серверной части.', 'Local demo status is not linked to payment. Your account access will appear once the server integration is connected.')],
      [t('Что сохранится после закрытия приложения?', 'What is saved when I close the app?'), t('Тема, язык, настройки подключения, выбранный сервер, демодоступ и список демоустройств. Демоподключение и выбранная ошибка при новом запуске сбрасываются.', 'Theme, language, connection preferences, selected server, demo access and demo devices are saved. The connection and simulated errors reset on a new launch.')],
      [t('Работает ли вход через Google и Telegram?', 'Does Google or Telegram sign-in work?'), t('Пока это экраны для знакомства с интерфейсом. Аккаунты не создаются, пароли и адреса не отправляются. Для просмотра выберите «Посмотреть демоверсию».', 'These screens currently demonstrate the interface. No accounts are created and no passwords or addresses are sent. Choose Explore demo to continue.')],
    ];
    return <div className="two-column"><div className="faq-list">{items.map(([question, answer], index) => <section className={`faq-item ${faq === index ? 'expanded' : ''}`} key={question}><button aria-expanded={faq === index} aria-controls={`faq-${index}`} onClick={() => setFaq(faq === index ? null : index)}><strong>{question}</strong><span aria-hidden="true">{faq === index ? '−' : '+'}</span></button><div id={`faq-${index}`} hidden={faq !== index}><p>{answer}</p></div></section>)}</div><Card className="padded support-card"><span className="support-symbol"><Icon name="support_telegram" size={30} /></span><h3>{t('Остались вопросы?', 'Still have a question?')}</h3><p>{t('Поддержка будет доступна в Telegram после настройки адреса чата.', 'Telegram support will be available once the support chat is configured.')}</p><Button kind="secondary" onClick={() => void openExternal('support')}>{t('Открыть поддержку', 'Open support')}</Button></Card></div>;
  }
  function About() {
    return <div className="narrow-content"><Card className="about-brand"><div className="brand-symbol brand-symbol-large">T</div><div><h2>TEA VPN</h2><p>{t('Для ваших устройств. В вашем стиле.', 'For your devices. In your style.')}</p><span className="tag tag-muted">{t('Версия ', 'Version ') + info.version}{info.platform ? ` · ${platformName} ${architectureName}` : ''}</span></div></Card><Card className="menu-card"><MenuRow icon="external" title={t('Сайт TEA VPN', 'TEA VPN website')} onClick={() => void openExternal('website')} /><MenuRow icon="shield" title={t('Политика конфиденциальности', 'Privacy policy')} onClick={() => void openExternal('privacy')} /><MenuRow icon="info" title={t('Условия использования', 'Terms of use')} onClick={() => void openExternal('terms')} /></Card><Notice title={t('Автономная версия', 'Offline version')}>{t('Приложение для Windows, Linux и macOS. Данные демопрофиля хранятся на этом компьютере. Серверные функции и VPN ещё не подключены.', 'A desktop app for Windows, Linux and macOS. Demo profile data is stored on this computer. Server features and VPN are not connected yet.')}</Notice></div>;
  }
  const screen = () => { switch (state.route) {
    case 'home': return Home(); case 'servers': return Servers(); case 'subscription': return Subscription(); case 'profile': return Profile(); case 'devices': return Devices();
    case 'settings': return SettingsPage(); case 'appearance': return Appearance(); case 'language': return Language(); case 'vpn': return ConnectionSettings(); case 'notifications': return Notifications();
    case 'demo': return Demo(); case 'permission': return Permission(); case 'activated': return Activated(); case 'help': return Help(); case 'about': return About(); default: return Home();
  } };
  const title = titles[state.route] || titles.home!;
  const isRoot = ['home', 'servers', 'subscription', 'profile', 'settings', 'help'].includes(state.route);
  return <div className="app-shell">
    <aside className="sidebar"><button className="brand" onClick={() => state.inDemo ? navigate('home') : navigate('welcome')} aria-label="TEA VPN"><span className="brand-symbol">T</span><span>TEA VPN<small>DESKTOP</small></span></button>
      <div className="sidebar-body">{state.inDemo ? <><span className="sidebar-label">{t('ПРОСТРАНСТВО', 'WORKSPACE')}</span><nav aria-label={t('Основная навигация', 'Main navigation')}>{navItems.map(item => <button data-testid={`nav.${item.route}`} key={item.route} className={`nav-item ${state.route !== 'about' && state.activeTab === item.route ? 'active' : ''}`} aria-current={state.route !== 'about' && state.activeTab === item.route ? 'page' : undefined} onClick={() => navigate(item.route)}><Icon name={item.icon} size={21} /><span>{item.label}</span>{state.route !== 'about' && state.activeTab === item.route && <span className="nav-active-dot" />}</button>)}</nav><div className="sidebar-divider" /><button className={`nav-item ${state.route !== 'about' && state.activeTab === 'help' ? 'active' : ''}`} onClick={() => navigate('help')}><Icon name="help" size={21} /><span>{t('Помощь', 'Help')}</span></button><button className={`nav-item ${state.route === 'about' ? 'active' : ''}`} onClick={() => navigate('about')}><Icon name="info" size={21} /><span>{t('О приложении', 'About')}</span></button></> : <div className="sidebar-welcome"><span className="sidebar-label">{t('ПРОСТО. ПРИВЫЧНО. ВЕЗДЕ.', 'SIMPLE. FAMILIAR. EVERYWHERE.')}</span><p>{t('Ваш TEA VPN — теперь и на компьютере.', 'Your TEA VPN, now on your computer.')}</p><div className="platform-icons"><Icon name="monitor" size={24} /><span>Windows<br />Linux · macOS</span></div></div>}</div>
      <div className="sidebar-bottom"><div className="offline-badge"><span className="status-dot" /><strong>{t('Автономный режим', 'Offline mode')}</strong></div><p>{t('Демо · Трафик не защищён', 'Demo · Traffic is not protected')}</p>{state.inDemo && <button className="sidebar-account" onClick={() => navigate('profile')}><span className="small-avatar"><Icon name="user" size={18} /></span><span>{t('Демопрофиль', 'Demo profile')}<small>{platformName}</small></span><Icon name="chevron" size={15} /></button>}</div>
    </aside>
    <main className="workspace"><div className="window-bar"><span>{t('Личное пространство', 'Your personal space')}</span><span className="window-mode"><Icon name="monitor" size={14} />{platformName}</span></div><div ref={viewRef} className={`workspace-scroll ${!state.inDemo ? 'auth-scroll' : ''}`}>{state.storageError && <div className="storage-warning" role="status">{t('Не удалось сохранить настройки. Они могут потеряться после закрытия приложения.', 'Preferences could not be saved and may be lost when the app closes.')}</div>}
      {!state.inDemo ? <AuthArea route={state.route} language={lang} navigate={navigate} enter={() => store.enterDemo()} notice={setDialog} /> : <><header className="page-header"><div>{!isRoot && <button className="back-link" onClick={() => store.back()}><Icon name="back" size={17} />{t('Назад', 'Back')}</button>}<span className="eyebrow">TEA VPN / {t('ДЕМОПРОСТРАНСТВО', 'DEMO WORKSPACE')}</span><h1>{title[0]}</h1><p>{title[1]}</p></div><span className="local-pill"><span />{t('Без сервера', 'Local only')}</span></header>{screen()}</>}
      <footer className="workspace-footer"><span>TEA VPN</span><span>{t('Знакомый комфорт на каждом устройстве.', 'Familiar comfort on every device.')}</span></footer>
    </div></main>
    <Modal content={dialog} close={() => setDialog(null)} cancelLabel={t('Отмена', 'Cancel')} okLabel={t('Понятно', 'Got it')} />
    {toast && <div className="toast" role="status"><Icon name="info" size={19} /><span>{toast}</span><button onClick={() => setToast('')} aria-label={t('Закрыть сообщение', 'Dismiss message')}>×</button></div>}
  </div>;
}

function AuthArea({ route, language, navigate, enter, notice }: { route: Route; language: 'ru' | 'en'; navigate: (route: Route) => void; enter: () => void; notice: (content: DialogContent) => void }) {
  const t = (ru: string, en: string) => language === 'ru' ? ru : en;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState('');
  const [invalidField, setInvalidField] = useState<'email' | 'password' | 'confirmation' | null>(null);
  useEffect(() => { setPassword(''); setConfirmation(''); setError(''); setInvalidField(null); setVisible(false); }, [route]);
  const registering = route === 'register';
  const recovery = route === 'forgot';
  const welcome = route === 'welcome';
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (recovery) {
      if (!validateEmail(email)) { setInvalidField('email'); setError(t('Введите корректный email.', 'Enter a valid email address.')); return; }
      setEmail(''); setError(''); setInvalidField(null); notice({ title: t('Письмо не отправлено', 'No email was sent'), body: t('Восстановление пароля появится после подключения аккаунтов. Адрес не сохраняется и никуда не отправляется.', 'Password recovery will be available with accounts. The address is not saved or sent.') }); return;
    }
    const issue = validateAuth(email, password, registering ? confirmation : undefined);
    if (issue) { setInvalidField(issue === 'passwordMismatch' ? 'confirmation' : issue); setError(issue === 'email' ? t('Введите корректный email.', 'Enter a valid email address.') : issue === 'password' ? t('Пароль должен содержать от 8 до 128 символов.', 'Password must contain 8 to 128 characters.') : t('Пароли не совпадают.', 'Passwords do not match.')); return; }
    setPassword(''); setConfirmation(''); setError(''); setInvalidField(null); notice({ title: t('Вход пока не подключён', 'Sign-in is not connected yet'), body: t('Аккаунт не создан, данные никуда не отправлены. Можно продолжить знакомство с приложением без аккаунта.', 'No account was created and no data was sent. You can continue exploring the app without an account.'), confirm: t('Открыть демо', 'Open demo'), action: enter });
  };
  const social = (provider: string) => notice({ title: t('Вход пока не подключён', 'Sign-in is not connected yet'), body: `${provider}: ` + t('авторизация появится после подключения сервера. Сейчас доступна демоверсия без аккаунта.', 'sign-in requires the server integration. You can explore the demo without an account.'), confirm: t('Открыть демо', 'Open demo'), action: enter });
  return <div className={`auth-layout ${welcome ? 'auth-welcome' : ''}`}><section className="auth-story"><span className="eyebrow">TEA VPN · DESKTOP</span><h1>{t('Ваш интернет.\nВаш ритм.', 'Your internet.\nYour rhythm.')}</h1><p>{t('Знакомый интерфейс, простое управление и всё нужное на большом экране.', 'A familiar interface, simple controls, and everything you need on a bigger screen.')}</p><div className="welcome-orbit"><div className="welcome-orbit-line orbit-one" /><div className="welcome-orbit-line orbit-two" /><span className="orbit-dot dot-one" /><span className="orbit-dot dot-two" /><div className="welcome-orb">T</div><span className="orbit-tag"><Icon name="monitor" size={16} />{t('НА ВСЕХ УСТРОЙСТВАХ', 'ON EVERY DEVICE')}</span></div><div className="platform-line"><span>Windows</span><i /> <span>Linux</span><i /><span>macOS</span></div></section>
    <section className="auth-panel">{welcome ? <><span className="welcome-chip"><Icon name="spark" size={16} />{t('НАЧНИТЕ ЗНАКОМСТВО', 'MAKE YOURSELF AT HOME')}</span><h2>{t('Добро пожаловать\nв TEA VPN', 'Welcome to\nTEA VPN')}</h2><p className="auth-lead">{t('Настольное приложение в привычном стиле. Всё начинается с одного нажатия.', 'The desktop app with a familiar feel. It all starts with one click.')}</p><Button testId="welcome.demo" className="full-width" icon="power" onClick={enter}>{t('Посмотреть демоверсию', 'Explore demo')}</Button><Button className="full-width" kind="secondary" onClick={() => navigate('register')}>{t('Создать аккаунт', 'Create an account')}</Button><button className="text-link auth-link" onClick={() => navigate('login')}>{t('Уже есть аккаунт? Войти', 'Already have an account? Sign in')}</button><Notice warning>{t('Сейчас доступна демонстрация интерфейса. VPN-туннель не создаётся, трафик не защищён.', 'This is an interface demonstration. No VPN tunnel is created and traffic is not protected.')}</Notice></> : <><button className="back-link" onClick={() => navigate(recovery ? 'login' : 'welcome')}><Icon name="back" size={17} />{t('Назад', 'Back')}</button><h2>{recovery ? t('Восстановить доступ', 'Recover access') : registering ? t('Создать аккаунт', 'Create an account') : t('С возвращением', 'Welcome back')}</h2><p className="auth-lead">{recovery ? t('Восстановление по email', 'Password recovery by email') : t('Один аккаунт для всех ваших устройств.', 'One account for all your devices.')}</p>{!recovery && <><div className="social-buttons"><Button kind="secondary" icon="brand_google" onClick={() => social('Google')}>Google</Button><Button kind="secondary" icon="brand_telegram" onClick={() => social('Telegram')}>Telegram</Button></div><div className="auth-divider"><span>{t('или через email', 'or with email')}</span></div></>}
      <form onSubmit={submit} noValidate><label className="form-field"><span>Email</span><input value={email} onChange={e => { setEmail(e.target.value); setError(''); setInvalidField(null); }} type="email" name="email" autoComplete="off" placeholder="you@example.com" aria-invalid={invalidField === 'email'} aria-describedby={invalidField === 'email' ? 'auth-error' : undefined} /></label>{!recovery && <><label className="form-field"><span>{t('Пароль', 'Password')}</span><span className="password-input"><input value={password} onChange={e => { setPassword(e.target.value); setError(''); setInvalidField(null); }} type={visible ? 'text' : 'password'} name="password" aria-invalid={invalidField === 'password'} aria-describedby={invalidField === 'password' ? 'auth-error' : undefined} autoComplete="new-password" placeholder={t('От 8 до 128 символов', '8 to 128 characters')} /><button type="button" onClick={() => setVisible(!visible)} aria-label={visible ? t('Скрыть пароль', 'Hide password') : t('Показать пароль', 'Show password')}><Icon name="eye" size={19} /></button></span></label>{registering && <label className="form-field"><span>{t('Повторите пароль', 'Confirm password')}</span><input value={confirmation} onChange={e => { setConfirmation(e.target.value); setError(''); setInvalidField(null); }} type={visible ? 'text' : 'password'} name="confirmation" aria-invalid={invalidField === 'confirmation'} aria-describedby={invalidField === 'confirmation' ? 'auth-error' : undefined} autoComplete="new-password" placeholder="••••••••" /></label>}{!registering && <button className="text-link forgot-link" type="button" onClick={() => navigate('forgot')}>{t('Забыли пароль?', 'Forgot password?')}</button>}</>}{error && <p id="auth-error" className="form-error" role="alert">{error}</p>}<Button type="submit" className="full-width">{recovery ? t('Отправить ссылку', 'Send reset link') : registering ? t('Создать аккаунт', 'Create account') : t('Войти', 'Sign in')}</Button></form>
      <p className="fine-print auth-warning">{t('Вход пока не подключён. Не вводите настоящий пароль в демоверсию.', 'Sign-in is not connected. Do not enter a real password in the demo.')}</p>{!recovery && <button className="text-link auth-link" onClick={() => navigate(registering ? 'login' : 'register')}>{registering ? t('Уже есть аккаунт? Войти', 'Already have an account? Sign in') : t('Нет аккаунта? Зарегистрироваться', 'No account? Register')}</button>}<button className="text-link auth-link" onClick={enter}>{t('Посмотреть демоверсию', 'Explore demo')}<Icon name="chevron" size={15} /></button></>}
    </section></div>;
}
