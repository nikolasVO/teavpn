import { useCallback, useEffect, useRef, useState, type SyntheticEvent } from 'react';
import { api, isDemo, type RouterStatus } from './api';
import './advanced.css';

type Action = <T>(action: () => Promise<T>, success: (value: T) => void, message?: string) => Promise<boolean>;
interface Props { status: RouterStatus | null; disabled: boolean; action: Action; onError: (cause: unknown) => void }

// The native LuCI application keeps its routing, RPC, forms, plug-ins and dialogs.
// This stylesheet changes appearance only; it deliberately leaves all menus,
// commit controls, reconnect dialogs, notifications and the session overlay intact.
const nativeTheme = `
:root { color-scheme: light; --tea-blue: #2e9de9; --tea-border: #e7ebf0; }
html, body { background: #fff !important; color: #4c5765; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; font-size: 14px; min-height: 0 !important; height: auto !important; }
body { margin: 0; padding: 0 0 22px; }
*, *::before, *::after { box-sizing: border-box; }
a { color: var(--tea-blue); }
a:hover { color: #188bd8; }
header { background: #fff !important; border: 0 !important; border-bottom: 1px solid var(--tea-border) !important; box-shadow: none !important; padding: 12px 20px !important; min-height: 50px; }
header .brand { display: none !important; }
header .fill { background: #fff !important; background-image: none !important; box-shadow: none !important; }
header .container { width: 100%; max-width: none; margin: 0; padding-left: 0; padding-right: 0; background: transparent !important; }
header .nav { margin-left: 0 !important; }
header .nav > li > a { font-size: 13px; color: #737e8d; text-shadow: none !important; border-radius: 4px; }
header .nav > li.active > a, header .nav > li > a:hover { color: var(--tea-blue); background: #eff8fe; box-shadow: none; }
header .dropdown-menu { border: 1px solid var(--tea-border); border-radius: 5px; box-shadow: 0 8px 26px #26395016; }
header .dropdown-menu a { font-size: 13px; }
#maincontent.container, body > .container { width: 100%; max-width: none; margin: 0; padding: 22px 24px; }
#maincontent h2 { color: #354252; font-size: 22px; font-weight: 500; line-height: 1.4; margin-top: 4px; margin-bottom: 20px; letter-spacing: -.3px; }
h3, .cbi-section > legend { color: #485666; font-size: 16px; font-weight: 500; }
h4 { color: #516173; font-weight: 500; }
#tabmenu { margin-bottom: 22px; }
.tabs, .cbi-tabmenu { border-color: var(--tea-border); }
.tabs > li > a, .cbi-tabmenu > li > a { color: #8993a0; font-size: 13px; text-shadow: none; }
.tabs > li.active > a, .cbi-tabmenu > li.cbi-tab > a { color: var(--tea-blue); border-color: var(--tea-border); }
.cbi-section, .cbi-section-node { border-radius: 5px; box-shadow: none; }
.cbi-section { border-color: var(--tea-border); }
.cbi-section-descr, .cbi-value-description { color: #8c97a4; font-size: 12px; line-height: 1.7; }
.cbi-value-title { color: #718094; font-weight: 400; font-size: 13px; }
input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]), select, textarea { min-height: 40px; border: 1px solid #dfe5ed; border-radius: 4px; background: #fff; color: #425063; font-family: inherit; box-shadow: none; }
input:focus, select:focus, textarea:focus { border-color: var(--tea-blue); outline-color: var(--tea-blue); }
input[type=checkbox], input[type=radio] { accent-color: var(--tea-blue); }
button, .btn, .cbi-button { font-family: inherit; border-radius: 4px; min-height: 34px; text-shadow: none; box-shadow: none; }
.cbi-button-apply, .cbi-button-save, .cbi-button-positive, .btn-primary { color: #fff; border-color: var(--tea-blue); background: var(--tea-blue); }
.cbi-button-apply:hover, .cbi-button-save:hover, .cbi-button-positive:hover, .btn-primary:hover { background: #188bd8; border-color: #188bd8; }
.cbi-button-negative, .cbi-button-remove, .btn-danger { color: #bc6d63; background: #fff6f4; border-color: #efdad5; }
.table .tr, table tr { border-color: var(--tea-border); }
.table .th, table th { background: #f8fafc; color: #8491a2; font-size: 12px; font-weight: 400; }
.table .td, table td { font-size: 13px; color: #65758a; }
.cbi-page-actions { border-color: var(--tea-border); padding-top: 20px; }
#maincontent > footer, body > footer, body > .container > footer { color: #a2abb7; border-color: var(--tea-border); font-size: 11px; }
@media (max-width: 800px) {
  #maincontent.container, body > .container { padding: 18px 14px; }
  header { padding: 9px 12px !important; }
  #maincontent h2 { font-size: 20px; }
  input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]), select, textarea { font-size: 16px; }
  header .nav > li > a { font-size: 12px; }
  .table .td, table td { font-size: 12px; }
}
@media (prefers-color-scheme: dark) {
  :root { color-scheme: dark; --tea-blue: #79acff; --tea-border: #343d50; }
  html, body { background: #1d2131 !important; color: #c4cedf; }
  header { background: #1d2131 !important; }
  header .fill { background: #1d2131 !important; }
  header .nav > li > a { color: #a3aec0; }
  header .nav > li.active > a, header .nav > li > a:hover { color: #8cbaff; background: #29384e; }
  header .dropdown-menu { background: #242c3d; }
  header .dropdown-menu a { color: #b6c9e1; }
  #maincontent h2, h3, h4, .cbi-section > legend { color: #e1e9f8; }
  .cbi-section, .cbi-section-node, .cbi-section-table { background-color: #1d2131; border-color: var(--tea-border); }
  .cbi-section-descr, .cbi-value-description, .cbi-value-title { color: #a0aec2; }
  input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]), select, textarea { background: #191e2b; color: #dce6f6; border-color: #4c5970; }
  .table .th, table th { background: #242c3d; color: #a3b4cc; }
  .table .td, table td { color: #bdcbe1; }
  .tabs > li > a, .cbi-tabmenu > li > a { color: #9faec4; }
  .tabs > li.active > a, .cbi-tabmenu > li.cbi-tab > a { background: #1d2131; color: #8cbaff; }
  .cbi-button-apply, .cbi-button-save, .cbi-button-positive, .btn-primary { color: #fff; background: #2e7cf6; border-color: #2e7cf6; }
  .cbi-button-negative, .cbi-button-remove, .btn-danger { color: #e3ad9e; background: #392b2e; border-color: #6c4b45; }
}
`;

function safeEntry(raw: string): string {
  const url = new URL(raw, window.location.origin);
  if (url.origin !== window.location.origin || url.username || url.password || !(url.pathname === '/cgi-bin/luci/admin' || url.pathname.startsWith('/cgi-bin/luci/admin/'))) throw new Error('Роутер вернул неверный адрес панели настроек.');
  return url.pathname + url.search + url.hash;
}

export default function Advanced({ status, disabled, action, onError }: Props) {
  const [entry, setEntry] = useState<string | null>(null), [connecting, setConnecting] = useState(!isDemo), [loaded, setLoaded] = useState(false), [error, setError] = useState('');
  const [errorRole, setErrorRole] = useState<'alert' | 'status'>('alert');
  const [height, setHeight] = useState(820);
  const started = useRef(false), alive = useRef(true), cleanupFrame = useRef<() => void>(() => {}), handlers = useRef({ action, onError });
  handlers.current = { action, onError };
  const connect = useCallback(async () => {
    if (isDemo) return;
    cleanupFrame.current(); setConnecting(true); setLoaded(false); setError(''); setErrorRole('alert'); setEntry(null);
    const ok = await handlers.current.action(async () => {
      const result = await api.luciSession();
      if (!result.authenticated) throw new Error('Не удалось открыть сеанс настроек роутера.');
      return safeEntry(result.url);
    }, value => { if (alive.current) setEntry(value); });
    // The shared action already announces the actual API error in App's alert.
    if (alive.current) { setConnecting(false); if (!ok) { setErrorRole('status'); setError('Не удалось подключить панель настроек. Проверьте связь с роутером и повторите попытку.'); } }
  }, []);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; cleanupFrame.current(); };
  }, []);
  useEffect(() => {
    if (!isDemo && !disabled && !started.current) { started.current = true; void connect(); }
  }, [connect, disabled]);

  function frameLoaded(event: SyntheticEvent<HTMLIFrameElement>) {
    cleanupFrame.current();
    setHeight(760);
    const frame = event.currentTarget;
    try {
      const doc = frame.contentDocument, frameWindow = frame.contentWindow;
      if (!doc || !frameWindow || frameWindow.location.origin !== window.location.origin) throw new Error('Не удалось открыть локальную панель роутера.');
      const style = doc.createElement('style'); style.id = 'teavpn-native-theme'; style.textContent = nativeTheme;
      doc.getElementById(style.id)?.remove(); (doc.head || doc.documentElement).appendChild(style);
      let expired = false, sizingReady = false;
      const inspect = () => {
        if (expired || !alive.current) return;
        if (doc.querySelector('input[name="luci_password"], input[name="luci_username"]')) {
          expired = true; cleanupFrame.current(); setLoaded(false); setEntry(null); setError('Подключите панель заново. Если сеанс завершён, потребуется вход.');
          return;
        }
        if (!sizingReady) return;
        // documentElement.scrollHeight includes the old iframe viewport and
        // cannot shrink after a long page. The unconstrained body's own size can.
        const pixels = Math.ceil(Math.max(doc.body?.scrollHeight || 0, doc.body?.getBoundingClientRect().height || 0));
        if (pixels > 0) setHeight(current => { const next = Math.max(760, Math.min(12000, pixels + 8)); return Math.abs(next - current) > 12 ? next : current; });
      };
      const resize = new ResizeObserver(inspect); resize.observe(doc.documentElement); if (doc.body) resize.observe(doc.body);
      const mutations = new MutationObserver(inspect); mutations.observe(doc.documentElement, { childList: true, subtree: true });
      const initialSize = window.requestAnimationFrame(() => { sizingReady = true; inspect(); });
      const timer = window.setTimeout(inspect, 300);
      cleanupFrame.current = () => { resize.disconnect(); mutations.disconnect(); clearTimeout(timer); window.cancelAnimationFrame(initialSize); };
      setLoaded(true); inspect();
    } catch (cause) {
      setLoaded(false); setEntry(null); setError('Не удалось показать настройки внутри панели. Попробуйте подключить панель заново.'); handlers.current.onError(cause);
    }
  }

  return <div className="router-admin-page">
    <div className="page-heading"><div><h1>Все настройки роутера</h1><p>Сеть, Wi-Fi, устройства и система в одной панели</p></div>{status?.router.firmware && <span className="tiny-label">{status.router.firmware}</span>}</div>
    {isDemo ? <section className="card router-admin-preview"><div className="router-admin-preview-icon" aria-hidden="true">⌘</div><h2>Полные настройки доступны при подключении к роутеру</h2><p>Здесь откроются все разделы установленной системы: сеть и VLAN, IPv6, Wi-Fi, DHCP, порты, диагностика, пакеты и системные настройки.</p><p className="helper">В демонстрации управление устройством отключено.</p></section> : <>
      <section className="card router-admin-shell" aria-label="Полная панель настроек">
        <div className="router-admin-toolbar"><div><span className={`status-dot ${loaded ? 'router-admin-online' : 'warning'}`}/><span>{loaded ? 'Настройки роутера' : connecting ? 'Подключаем настройки…' : error ? 'Панель не подключена' : 'Открываем настройки…'}</span></div><div className="router-admin-tools">{entry && loaded && <a href={entry} target="_blank" rel="noopener noreferrer" className="text-button">Развернуть ↗</a>}<button className="text-button" disabled={disabled || connecting} onClick={() => void connect()}>Подключить панель заново</button></div></div>
        {error && <div className="router-admin-error" role={errorRole}><strong>Настройки пока недоступны</strong><p>{error}</p></div>}
        {!error && !loaded && <div className="router-admin-loading" role="status"><span className="spinner"/><span>{connecting ? 'Открываем защищённый сеанс роутера…' : 'Загружаем все разделы настроек…'}</span></div>}
        {entry && <iframe key={entry} src={entry} title="Расширенные настройки роутера" data-testid="luci-frame" className={`router-admin-frame${loaded ? ' is-loaded' : ''}`} style={{ height }} onLoad={frameLoaded} onError={() => { setLoaded(false); setError('Роутер не ответил при загрузке настроек. Проверьте подключение к его Wi-Fi.'); }} referrerPolicy="same-origin"/>}
      </section>
      <p className="router-admin-footnote">Здесь доступны все разделы LuCI и установленных расширений. Изменение сети может временно прервать соединение с роутером.</p>
    </>}
  </div>;
}
