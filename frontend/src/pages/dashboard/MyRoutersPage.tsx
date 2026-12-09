import { useEffect, useRef, useState } from 'react';
import { AccountLink as Link } from "@/lib/accountNavigation";
import { getAccountRouter, getAccountRouters, getRouterCommand, setRouterLan, type AccountRouter, type LanAction } from '@/services/routerAccount';
import { readSession, SESSION_EVENT } from '@/services/api/session';
import { ApiError } from '@/services/errors';
import { useDemoMode } from '@/contexts/DemoModeContext';
import { formatDate } from '@/lib/utils';

type PendingLan = { action: LanAction; key: string; id?: string; uncertain?: boolean };

function RouterCard({ initial }: { initial: AccountRouter }) {
  const [router, setRouter] = useState(initial);
  const [pending, setPending] = useState<PendingLan | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const session = readSession(false);
  const journalKey = `teavpn:router-lan:${session?.user.id}:${router.id}`;
  const alive = useRef(false), inFlight = useRef(false);
  useEffect(() => { setRouter(initial); }, [initial]);
  useEffect(() => {
    alive.current = true;
    try {
      const raw = sessionStorage.getItem(journalKey);
      if (raw) {
        const saved = JSON.parse(raw) as PendingLan;
        if (['lan_vpn_enable', 'lan_vpn_disable'].includes(saved.action) && /^[0-9a-f-]{36}$/i.test(saved.key)) setPending(saved);
      }
    } catch { setMessage('Не удалось восстановить команду. Обновите состояние роутера.'); }
    const changed = () => { alive.current = false; };
    window.addEventListener(SESSION_EVENT, changed);
    return () => { alive.current = false; window.removeEventListener(SESSION_EVENT, changed); };
  }, [journalKey]);
  const current = () => alive.current && readSession(false)?.token === session?.token;
  function save(value: PendingLan | null) {
    if (value) sessionStorage.setItem(journalKey, JSON.stringify(value));
    else sessionStorage.removeItem(journalKey);
    setPending(value);
  }
  useEffect(() => {
    if (!pending || pending.uncertain) return;
    let cancelled = false;
    async function observe() {
      if (inFlight.current || !current()) return;
      inFlight.current = true;
      try {
        const command = pending!.id ? await getRouterCommand(router.id, pending!.id) : await setRouterLan(router.id, pending!.action, pending!.key);
        if (cancelled || !current()) return;
        if (command.action !== pending!.action) throw new Error('Роутер вернул другую команду');
        if (['queued', 'leased', 'running', 'awaiting_reconnect'].includes(command.status)) {
          if (pending!.id !== command.id) save({ ...pending!, id: command.id });
          return;
        }
        const actual = await getAccountRouter(router.id);
        if (cancelled || !current()) return;
        setRouter(actual);
        if (command.status === 'succeeded' && actual.networks?.lan_vpn === (pending!.action === 'lan_vpn_enable')) {
          save(null); setMessage('Режим LAN подтверждён роутером. Переподключите проводные устройства.');
        } else if (command.status === 'failed') {
          save(null); setMessage('Роутер не применил настройку. Получено последнее состояние.');
        } else {
          save({ ...pending!, id: command.id, uncertain: true });
          setMessage('Результат не подтверждён. Проверьте состояние перед следующей командой.');
        }
      } catch (error) {
        if (cancelled || !current()) return;
        if (!pending!.id && error instanceof ApiError && [400, 403, 404, 409, 422].includes(error.status)) save(null);
        setMessage(error instanceof Error ? error.message : 'Нет связи с сервером. Команда сохранена для повторной проверки.');
      } finally { inFlight.current = false; }
    }
    void observe();
    const timer = window.setInterval(() => void observe(), 2500);
    return () => { cancelled = true; window.clearInterval(timer); };
    // The durable command is retried with the same key after a lost response.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending, router.id, journalKey]);
  async function refresh() {
    if (inFlight.current || busy || !current()) return;
    setBusy(true);
    try {
      const actual = await getAccountRouter(router.id);
      if (!current()) return;
      setRouter(actual);
      if (pending?.uncertain) save(null);
      setMessage('Получено последнее состояние роутера.');
    } catch (error) { if (current()) setMessage(error instanceof Error ? error.message : 'Нет связи с сервером'); }
    finally { if (current()) setBusy(false); }
  }
  const networks = router.networks;
  const canChange = router.online && router.management_available && router.can_set_lan_vpn && router.observed_at && !pending && !busy;
  return <article className="terminal-panel account-router-card">
    <span className="terminal-kicker">TEAVPN ROUTER / {router.online ? 'ONLINE' : 'OFFLINE'}</span>
    <h2>{router.name || 'TeaVPN Router'}</h2>
    <dl>
      <div><dt>Связь с устройством</dt><dd>{router.online ? 'Устройство на связи' : 'Нет актуальной связи'}</dd></div>
      <div><dt>VPN по последнему отчёту</dt><dd>{router.connected ? 'Подключён' : router.enabled ? 'Включён, подключения нет' : 'Выключен'}</dd></div>
      <div><dt>Страна</dt><dd>{router.countries.find(item => item.id === router.country)?.name || router.country || 'Не указана'}</dd></div>
      <div><dt>Отчёт получен</dt><dd>{router.observed_at ? formatDate(router.observed_at) : 'Нет данных'}</dd></div>
    </dl>
    <h3>Три сети Wi-Fi</h3>
    {networks?.split_configured ? <>
      <dl>
        <div><dt>{networks.ssid_vpn}</dt><dd>5 ГГц · через VPN</dd></div>
        <div><dt>{networks.ssid_5g}</dt><dd>5 ГГц · без VPN</dd></div>
        <div><dt>{networks.ssid_2g}</dt><dd>2,4 ГГц · без VPN</dd></div>
      </dl>
      <p className="terminal-muted">Две обычные сети работают независимо от VPN и подписки. Для сети с VPN требуется активный доступ TeaVPN.</p>
    </> : <p className="terminal-muted">Нет данных о трёх сетях. Обновите прошивку и состояние роутера.</p>}
    <h3>Проводные LAN-порты</h3>
    <p>{networks?.lan_vpn == null ? 'Режим не получен' : networks.lan_vpn ? 'Через VPN' : 'Напрямую, без VPN'}</p>
    <button type="button" className="terminal-button terminal-button--secondary" disabled={!canChange || networks?.lan_vpn == null}
      onClick={() => { if (!canChange || !current()) return; try { save({ action: networks?.lan_vpn ? 'lan_vpn_disable' : 'lan_vpn_enable', key: crypto.randomUUID() }); setMessage('Ожидаем подтверждения роутера…'); } catch { setMessage('Не удалось сохранить команду. Разрешите хранилище браузера и повторите.'); } }}>
      {pending ? 'ОЖИДАЕМ ПОДТВЕРЖДЕНИЯ…' : networks?.lan_vpn ? 'ПЕРЕКЛЮЧИТЬ LAN БЕЗ VPN' : 'НАПРАВИТЬ LAN ЧЕРЕЗ VPN'}
    </button>
    <p className="terminal-muted">Режим применяется ко всем проводным LAN-портам. После переключения переподключите устройства для получения нового IP. В режиме VPN доступ зависит от состояния VPN роутера и подписки.</p>
    {!router.can_set_lan_vpn && <p className="terminal-muted">Переключение доступно после обновления прошивки и получения актуального отчёта роутера.</p>}
    {message && <p role="status">{message}</p>}
    <div className="terminal-actions"><button className="terminal-button terminal-button--secondary" disabled={busy || Boolean(pending && !pending.uncertain)} onClick={() => void refresh()}>ОБНОВИТЬ СОСТОЯНИЕ</button><Link className="terminal-link" to="/connect/router">Инструкция подключения ↗</Link></div>
  </article>;
}

export default function MyRoutersPage() {
  const { demoMode } = useDemoMode();
  const [routers, setRouters] = useState<AccountRouter[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    let live = true; setLoading(true); setError('');
    if (demoMode) { setRouters([]); setLoading(false); return; }
    getAccountRouters().then(rows => live && setRouters(rows)).catch(error => live && setError(error instanceof Error ? error.message : 'Не удалось получить данные роутеров')).finally(() => live && setLoading(false));
    return () => { live = false; };
  }, [demoMode, nonce]);
  return <>
    <span className="terminal-kicker">MY_ROUTERS_</span><h1 className="dashboard-heading">Домашняя сеть.<br /><span>Ваши устройства.</span></h1>
    <p className="terminal-muted">Три сети Wi-Fi и выбор VPN для проводных LAN-устройств.</p>
    {loading ? <div className="terminal-loading" role="status">&gt; ЗАГРУЖАЕМ УСТРОЙСТВА_</div> : error ? <div className="terminal-error" role="alert">{error}<button className="terminal-button terminal-button--secondary" onClick={() => setNonce(n => n + 1)}>ПОВТОРИТЬ ↗</button></div> : routers.length ?
      <div className="dashboard-router-list">{routers.map(router => <RouterCard key={router.id} initial={router}/>)}</div> :
      <div className="terminal-panel dashboard-empty"><h2>Пока нет привязанных роутеров.</h2><p>{demoMode ? 'В превью не создаём фиктивные роутеры и заказы.' : 'После привязки устройства к аккаунту оно появится здесь.'}</p><div className="terminal-actions"><Link to="/routers" className="terminal-button">КАТАЛОГ РОУТЕРОВ ↗</Link><Link to="/connect/router" className="terminal-button terminal-button--secondary">У МЕНЯ УЖЕ ЕСТЬ РОУТЕР ↗</Link></div></div>}
  </>;
}
