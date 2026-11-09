import { useCallback, useEffect, useRef, useState, type SyntheticEvent } from 'react';
import { api, isDemo, type RouterStatus } from './api';
import './advanced.css';
import { nativeTheme } from './nativeTheme';

type Action = <T>(action: () => Promise<T>, success: (value: T) => void, message?: string) => Promise<boolean>;
interface Props { status: RouterStatus | null; disabled: boolean; theme: 'dark' | 'light'; action: Action; onError: (cause: unknown) => void }

// Native routing, RPC, forms, menus and confirmation dialogs remain in LuCI.

function safeEntry(raw: string): string {
  const url = new URL(raw, window.location.origin);
  if (url.origin !== window.location.origin || url.username || url.password || !(url.pathname === '/cgi-bin/luci/admin' || url.pathname.startsWith('/cgi-bin/luci/admin/'))) throw new Error('Роутер вернул неверный адрес панели настроек.');
  return url.pathname + url.search + url.hash;
}

export default function Advanced({ status, disabled, theme, action, onError }: Props) {
  const [entry, setEntry] = useState<string | null>(null), [connecting, setConnecting] = useState(!isDemo), [loaded, setLoaded] = useState(false), [error, setError] = useState('');
  const [errorRole, setErrorRole] = useState<'alert' | 'status'>('alert');
  const [height, setHeight] = useState(820);
  const nativeDocument = useRef<Document | null>(null);
  useEffect(() => { if (nativeDocument.current) nativeDocument.current.documentElement.dataset.teaTheme = theme; }, [theme]);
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
      nativeDocument.current = doc; doc.documentElement.dataset.teaTheme = theme;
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
