import { useEffect, useRef, useState } from "react";
import { fleetError } from "./routerFleetApi";

const presets = [
  ["Состояние WAN", "ubus call network.interface.wan status"],
  ["Журнал VPN", "logread -e teavpn | tail -n 80"],
  ["Процессы и память", "free; ps"],
  ["Маршруты", "ip route show; ip rule show"],
  ["Перезапустить VPN", "/etc/init.d/teavpn restart"],
];
const uid = () => crypto.randomUUID();

export default function RouterServiceConsole({ api, router }) {
  const [reason, setReason] = useState("Диагностика неисправности VPN"), [session, setSession] = useState(null);
  const [commands, setCommands] = useState([]), [command, setCommand] = useState(""), [error, setError] = useState("");
  const [busy, setBusy] = useState(false), [now, setNow] = useState(Date.now());
  const [history, setHistory] = useState([]);
  const pendingOpen = useRef(null), pendingCommand = useRef(null), mounted = useRef(true);
  const active = session?.status === "active" && Date.parse(session.expires_at) > now;
  const running = commands.some(c => ["queued", "leased"].includes(c.status) && Date.parse(c.expires_at || session?.expires_at) > now);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    let cancelled = false;
    api.supportSessions(router.id).then(value => { if (!cancelled) { setHistory(value.sessions); setSession(current => current || value.sessions[0] || null); } }).catch(cause => { if (!cancelled) setError(fleetError(cause)); });
    return () => { cancelled = true; };
  }, [api, router.id]);
  useEffect(() => {
    if (!session?.id) return;
    let cancelled = false;
    const refresh = async () => {
      try {
        const value = await api.supportSession(router.id, session.id);
        if (!cancelled && mounted.current) { setSession(value.session); setCommands(value.commands); setNow(Date.now()); }
      } catch (cause) { if (!cancelled && mounted.current) setError(fleetError(cause)); }
    };
    void refresh(); const timer = setInterval(refresh, 2500);
    return () => { cancelled = true; clearInterval(timer); };
  }, [api, router.id, session?.id]);
  async function open() {
    setBusy(true); setError("");
    const request = pendingOpen.current || { reason, minutes: 15, idempotency_key: uid() };
    pendingOpen.current = request;
    try { const opened = await api.openSupport(router.id, request); setSession(opened); setHistory(items => [opened, ...items.filter(s => s.id !== opened.id)]); pendingOpen.current = null; pendingCommand.current = null; setCommands([]); setNow(Date.now()); }
    catch (cause) { setError(fleetError(cause)); }
    finally { setBusy(false); }
  }
  async function close() {
    setBusy(true); setError("");
    try { await api.closeSupport(router.id, session.id); setSession(s => ({ ...s, status: "closed" })); }
    catch (cause) { setError(fleetError(cause)); }
    finally { setBusy(false); }
  }
  async function send(event) {
    event.preventDefault(); setBusy(true); setError("");
    const request = pendingCommand.current || { command, idempotency_key: uid() };
    pendingCommand.current = request;
    try {
      const value = await api.supportCommand(router.id, session.id, request);
      setCommands(items => [...items.filter(c => c.id !== value.id), value]); setCommand(""); pendingCommand.current = null;
    } catch (cause) { setError(fleetError(cause)); }
    finally { setBusy(false); }
  }
  return <section className="router-service-console">
    <p>Сервисный доступ с правами root. Команды выполняются до 15 секунд; сеанс действует 15 минут. Причина и результаты сохраняются. Долгие интерактивные программы не поддерживаются.</p>
    {error && <p className="fleet-error" role="alert">{error}</p>}
    {history.length > 0 && <label className="fleet-field">История подключений<select value={session?.id || ""} onChange={e => { setSession(history.find(s => s.id === e.target.value)); setCommands([]); }}><option value="" disabled>Выберите сеанс</option>{history.map(s => <option key={s.id} value={s.id}>{new Date(s.created_at || s.expires_at).toLocaleString("ru-RU", { timeZone: "Europe/Moscow" })} · {s.reason}</option>)}</select></label>}
    {!active ? <div className="fleet-field"><label htmlFor="support-reason">Причина подключения</label><input id="support-reason" value={reason} maxLength={240} onChange={e => { setReason(e.target.value); pendingOpen.current = null; }}/><button type="button" disabled={busy || !router.online || !router.service_console_ready || reason.trim().length < 5} onClick={open}>Открыть сервисный сеанс</button>{!router.service_console_ready && <small>Требуется прошивка с поддержкой сервисной консоли.</small>}</div> : <><p>Сеанс открыт до {new Date(session.expires_at).toLocaleTimeString("ru-RU", { timeZone: "Europe/Moscow" })} МСК. <button type="button" onClick={close} disabled={busy}>Закрыть доступ</button></p>
      <div className="fleet-detail-tabs">{presets.map(([title, text]) => <button type="button" key={title} disabled={busy || running} onClick={() => { setCommand(text); pendingCommand.current = null; }}>{title}</button>)}</div>
      <form onSubmit={send}><label className="fleet-field">Команда<textarea aria-label="Команда сервисной консоли" value={command} maxLength={2048} disabled={busy || running} onChange={e => { setCommand(e.target.value); pendingCommand.current = null; }}/></label><button type="submit" disabled={busy || running || !command.trim()}>Выполнить</button></form></>}
    <div className="fleet-result" role="log" aria-live="polite">{commands.map(c => <div key={c.id}><pre>{"$ " + c.command}</pre><small>{c.status === "finished" ? `Код завершения: ${c.exit_code}${c.timed_out ? " · превышено время" : ""}${c.truncated ? " · вывод сокращён" : ""}` : c.status === "queued" ? "Ожидает связи с роутером…" : c.status === "leased" ? "Выполняется…" : c.status}</small>{c.output != null && <pre>{c.output || "Команда завершена без вывода"}</pre>}</div>)}</div>
  </section>;
}
