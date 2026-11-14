import { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { AlertTriangle, Loader2, RefreshCw } from "lucide-react";
import { API, useAdminAuth } from "../../App";
import { Button } from "../../components/ui/button";

const LABELS = {
  VERIFIED: "Профиль проверен", UNVERIFIED: "Профиль не проверен", UNKNOWN: "Нет результата",
  FRESH_AVAILABLE: "Сценарий работает", STALE_AVAILABLE: "Успешная проверка устарела",
  CONFIRMED_SERVICE_DENY: "Подтверждено ограничение сервиса", ADMIN_DENY: "Запрет администратора",
  AVAILABLE: "Доступен", EXPLICIT_VPN_RESTRICTION: "Явное ограничение VPN",
  ACCESS_DENIED_UNCLASSIFIED: "Отказ без установленной причины", GEO_RESTRICTION_SUSPECTED: "Предположение о геоограничении",
  CAPTCHA_OR_BOT_CHALLENGE: "CAPTCHA / защита от ботов", RATE_LIMITED: "Ограничение частоты",
  AUTH_REQUIRED: "Нужен вход", PARTIAL_FAILURE: "Частичный отказ", NETWORK_ERROR: "Сетевая ошибка",
  INCONCLUSIVE: "Недостаточно данных", PINNED_RU: "Обязательный RU", CANDIDATE: "Кандидат", AUTO_RU: "Дополнительное правило",
};
const label = value => LABELS[value] || value || "—";
const items = value => Array.isArray(value) ? value : [];
const date = value => {
  if (!value) return "—";
  const time = new Date(typeof value === "number" && value < 1e12 ? value * 1000 : value);
  return Number.isNaN(time.getTime()) ? "—" : time.toLocaleString("ru-RU", { timeZone: "Europe/Moscow" }) + " МСК";
};
const errorText = cause => {
  const detail = cause?.response?.data?.detail;
  return (typeof detail === "string" ? detail : typeof detail?.code === "string" ? detail.code : cause?.response?.status === 403 ? "Недостаточно прав." : "Не удалось выполнить запрос мониторинга.").slice(0, 300);
};

export default function PinnedRuMonitoring() {
  const { adminToken, adminLogout } = useAdminAuth();
  const [data, setData] = useState({ overview: null, health: [], results: [], audit: [], candidates: [] });
  const [loading, setLoading] = useState(true), [busy, setBusy] = useState(false), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const [selected, setSelected] = useState(""), [tab, setTab] = useState("services");
  const [candidate, setCandidate] = useState({ domain: "", service_id: "", reason: "" });
  const [reason, setReason] = useState("");
  const [settings, setSettings] = useState(null);
  const sequence = useRef(0), pending = useRef(null);
  const request = useCallback(async (path, method = "GET", body, signal) => {
    if (!adminToken) throw new Error("Missing admin session");
    const response = await axios.request({ url: `${API}/admin/pinned-ru-monitor${path}`, method, data: body, signal, timeout: 20000,
      headers: { Authorization: `Bearer ${adminToken}`, Accept: "application/json", "Cache-Control": "no-store" } });
    return response.data;
  }, [adminToken]);
  const load = useCallback(async () => {
    pending.current?.abort(); const controller = new AbortController(); pending.current = controller;
    const own = ++sequence.current; setLoading(true);
    const filter = selected ? `&service_id=${encodeURIComponent(selected)}` : "";
    const paths = ["/overview", `/health?limit=100${filter}`, `/results?limit=50${filter}`, "/audit?limit=30", "/candidates"];
    const keys = ["overview", "health", "results", "audit", "candidates"];
    const results = await Promise.allSettled(paths.map(path => request(path, "GET", undefined, controller.signal)));
    if (controller.signal.aborted || own !== sequence.current) return;
    const fresh = {}, failures = [];
    results.forEach((result, index) => {
      if (result.status === "fulfilled") fresh[keys[index]] = index === 0 ? result.value : items(result.value?.items);
      else { failures.push(errorText(result.reason)); if (result.reason?.response?.status === 401) adminLogout(); }
    });
    setData(previous => ({ ...previous, ...fresh }));
    if (fresh.overview?.settings) setSettings(fresh.overview.settings);
    setError([...new Set(failures)].join(" · ")); setLoading(false);
  }, [request, selected, adminLogout]);
  useEffect(() => {
    void load(); const timer = setInterval(() => void load(), 60000);
    return () => { clearInterval(timer); pending.current?.abort(); };
  }, [load]);
  const mutate = async (path, method, body, message) => {
    setBusy(true); setError(""); setNotice("");
    try { await request(path, method, body); setNotice(message); await load(); }
    catch (cause) { setError(errorText(cause)); if (cause?.response?.status === 401) adminLogout(); }
    finally { setBusy(false); }
  };
  const overview = data.overview, services = items(overview?.services);
  const canWrite = overview?.permissions?.write === true;
  const serviceName = id => services.find(value => value.id === id)?.name || id || "—";
  const displayed = selected ? services.filter(value => value.id === selected) : services;
  return <div className="infra-form">
    <section className="infra-section">
      <div className="infra-section-title"><div><h2>Доступность сервисов через выходные IP</h2><p>Результат относится к конкретному сценарию и адресу. Обязательные домены всегда остаются RU/BLOCK.</p></div>
        <Button variant="outline" onClick={() => void load()} disabled={loading || busy}><RefreshCw size={16} className={loading ? "animate-spin" : ""}/>Обновить</Button></div>
      {error && <div className="infra-note infra-error" role="alert"><AlertTriangle size={16}/>{error}</div>}
      {notice && <p role="status">{notice}</p>}
      {loading && !overview && <p role="status"><Loader2 size={16} className="animate-spin"/>Загрузка мониторинга…</p>}
      {overview && <><dl className="infra-metrics">
        <div><dt>Browser worker</dt><dd>{overview.worker?.online ? "На связи" : "Нет свежего heartbeat"}</dd></div>
        <div><dt>Последняя связь</dt><dd>{date(overview.worker?.last_seen_at)}</dd></div>
        <div><dt>Проверенных профилей</dt><dd>{overview.counts?.verified_profiles ?? "—"} / {overview.counts?.services ?? "—"}</dd></div>
        <div><dt>В очереди / выполняется</dt><dd>{overview.counts?.queued ?? "—"} / {overview.counts?.running ?? "—"}</dd></div>
      </dl><p className="infra-subtle">CAPTCHA, 403, требование входа и 429 не доказывают VPN-блокировку. Старый успешный результат сам по себе не запрещает здоровый RU-маршрут.</p></>}
      {items(overview?.alerts).length > 0 && <div className="infra-note" role="status"><ul>{overview.alerts.map((value, index) => <li key={index}>{value.code} · {serviceName(value.service_id)} {value.egress_id || ""} {value.exit_ip || value.expected_exit_ip || ""}</li>)}</ul></div>}
      <label className="infra-field"><span>Сервис</span><select value={selected} onChange={event => setSelected(event.target.value)}><option value="">Все сервисы</option>{services.map(value => <option key={value.id} value={value.id}>{value.name}</option>)}</select></label>
    </section>
    <div className="infra-tabs" role="tablist" aria-label="Мониторинг сервисов">{Object.entries({ services: "Сервисы", health: "Выходные IP", results: "Проверки", candidates: "Зависимости", settings: "Расписание", audit: "История" }).map(([id, name]) => <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{name}</button>)}</div>
    {tab === "services" && <section className="infra-section"><div className="infra-table-wrap"><table><thead><tr>{["Сервис / домены", "Политика", "Профиль", "Результат", "Проверить"].map(value => <th key={value}>{value}</th>)}</tr></thead><tbody>{displayed.map(value => <tr key={value.id}>
      <td><strong>{value.name}</strong><small>{items(value.domains).join(", ")}</small></td><td>{label(value.policy)}{value.policy === "AUTO_RU" && <small>{value.auto_ru?.mode || "observe"}</small>}</td>
      <td>{label(value.profile?.status)}<small>{value.profile?.scenario_id || "Сценарий ещё не подтверждён"}</small></td><td>{label(value.health?.status)}<small>{label(value.health?.last_outcome)}</small><small>Последний успех: {date(value.health?.last_success_at)}</small></td>
      <td><Button size="sm" variant="outline" disabled={!canWrite || busy || value.profile?.enabled !== true} title={value.profile?.enabled === true ? undefined : "Безопасный сценарий ещё не подготовлен"} onClick={() => void mutate(`/services/${encodeURIComponent(value.id)}/check`, "POST", {}, "Проверка поставлена в очередь; одинаковые задачи объединяются.")}>Поставить в очередь</Button></td>
    </tr>)}</tbody></table>{!displayed.length && <p className="infra-empty">Данные сервисов ещё не получены.</p>}</div></section>}
    {tab === "health" && <section className="infra-section"><p>Административное исключение меняет только связку «сервис — точный IP». Оно не меняет страну обязательного маршрута.</p>
      <label className="infra-field"><span>Причина административного изменения</span><input value={reason} onChange={event => setReason(event.target.value)} maxLength={500}/></label>
      <div className="infra-table-wrap"><table><thead><tr>{["Сервис", "Узел / IP", "Состояние", "Последний успех", "Управление"].map(value => <th key={value}>{value}</th>)}</tr></thead><tbody>{data.health.map((value, index) => <tr key={value.id || index}><td>{serviceName(value.service_id)}</td><td>{value.egress_id}<small>{value.exit_ip || value.expected_exit_ip}</small></td><td>{label(value.status || value.state)}<small>{label(value.last_outcome)}</small></td><td>{date(value.last_success_at)}</td><td><Button size="sm" variant="outline" disabled={!canWrite || busy || !reason.trim()} onClick={() => void mutate("/health/admin", "POST", { service_id: value.service_id, egress_id: value.egress_id, exit_ip: value.exit_ip || value.expected_exit_ip, denied: (value.status || value.state) !== "ADMIN_DENY", reason: reason.trim() }, "Административное решение сохранено.")}>{(value.status || value.state) === "ADMIN_DENY" ? "Снять запрет" : "Исключить этот IP"}</Button></td></tr>)}</tbody></table>{!data.health.length && <p className="infra-empty">Проверенных сочетаний пока нет.</p>}</div></section>}
    {tab === "results" && <section className="infra-section"><div className="infra-table-wrap"><table><thead><tr>{["Время", "Сервис / сценарий", "Узел / фактический IP", "Результат", "Причина / уверенность"].map(value => <th key={value}>{value}</th>)}</tr></thead><tbody>{data.results.map((value, index) => <tr key={value.id || index}><td>{date(value.checked_at || value.created_at)}</td><td>{serviceName(value.service_id)}<small>{value.scenario_id}</small></td><td>{value.egress_id}<small>{value.exit_ip}</small></td><td>{label(value.outcome || value.status)}</td><td>{value.reason || "—"}<small>{value.confidence || "—"}</small></td></tr>)}</tbody></table>{!data.results.length && <p className="infra-empty">Результаты ещё не поступили. Отсутствие данных не считается успехом.</p>}</div></section>}
    {tab === "candidates" && <section className="infra-section"><h3>Кандидаты зависимостей</h3><p>Домены ресурсов страницы не становятся обязательными автоматически. Одобрение требует назначения сервисной группы и новой подписанной политики.</p>
      <form className="infra-form" onSubmit={event => { event.preventDefault(); void mutate("/candidates", "POST", { ...candidate, domain: candidate.domain.trim(), service_id: candidate.service_id || undefined, reason: candidate.reason.trim() }, "Кандидат сохранён для проверки."); }}>
        <div className="infra-form-grid"><label className="infra-field"><span>Домен</span><input required value={candidate.domain} onChange={event => setCandidate({ ...candidate, domain: event.target.value })} placeholder="api.example.com" maxLength={253}/></label>
          <label className="infra-field"><span>Сервисная группа</span><select value={candidate.service_id} onChange={event => setCandidate({ ...candidate, service_id: event.target.value })}><option value="">Дополнительный сервис</option>{services.filter(value => value.policy === "PINNED_RU").map(value => <option key={value.id} value={value.id}>{value.name}</option>)}</select></label>
          <label className="infra-field"><span>Основание</span><input required value={candidate.reason} onChange={event => setCandidate({ ...candidate, reason: event.target.value })} maxLength={500}/></label></div>
        <Button type="submit" disabled={!canWrite || busy}>Добавить кандидата</Button>
      </form><div className="infra-table-wrap"><table><thead><tr><th>Домен / группа</th><th>Основание</th><th>Состояние</th><th>Одобрение</th></tr></thead><tbody>{data.candidates.map(value => <tr key={value.id}><td>{value.domain}<small>{serviceName(value.service_id)}</small></td><td>{value.reason}</td><td>{label(value.status)}</td><td><Button size="sm" variant="outline" disabled={!canWrite || busy || !value.service_id || value.status === "APPROVED"} onClick={() => void mutate(`/dependencies/${encodeURIComponent(value.id)}/approve`, "POST", { reason: `Проверенная зависимость: ${value.reason}` }, "Решение об одобрении сохранено.")}>Одобрить зависимость</Button></td></tr>)}</tbody></table></div>
    </section>}
    {tab === "settings" && settings && <section className="infra-section"><h3>Расписание и дополнительные правила</h3><p>Браузерные проверки выполняются централизованно. AUTO_RU начинается с наблюдения; обязательные 50 доменов этим переключателем не управляются.</p>
      <form className="infra-form" onSubmit={event => { event.preventDefault(); void mutate("/settings", "PATCH", { browser_enabled: settings.browser_enabled, auto_ru_mode: settings.auto_ru_mode, browser_interval_seconds: settings.browser_interval_seconds, confirmation_interval_seconds: settings.confirmation_interval_seconds }, "Настройки мониторинга сохранены."); }}>
        <label className="infra-check"><input type="checkbox" checked={settings.browser_enabled === true} disabled={!canWrite || busy} onChange={event => setSettings({ ...settings, browser_enabled: event.target.checked })}/>Браузерный мониторинг</label>
        <label className="infra-field"><span>AUTO_RU</span><select value={settings.auto_ru_mode || "observe"} disabled={!canWrite || busy} onChange={event => setSettings({ ...settings, auto_ru_mode: event.target.value })}><option value="observe">Наблюдение</option><option value="enforce" disabled={settings.auto_ru_enforce_ready !== true}>Применение после проверки подписанной политики</option></select></label>
        <div className="infra-form-grid"><label className="infra-field"><span>Период браузерной проверки, секунды</span><input type="number" min={300} max={86400} required value={settings.browser_interval_seconds ?? ""} disabled={!canWrite || busy} onChange={event => setSettings({ ...settings, browser_interval_seconds: Number(event.target.value) })}/></label><label className="infra-field"><span>Интервал подтверждения, секунды</span><input type="number" min={60} max={3600} required value={settings.confirmation_interval_seconds ?? ""} disabled={!canWrite || busy} onChange={event => setSettings({ ...settings, confirmation_interval_seconds: Number(event.target.value) })}/></label></div>
        <Button type="submit" disabled={!canWrite || busy}>Сохранить настройки</Button>
      </form>
    </section>}
    {tab === "audit" && <section className="infra-section"><p>Откат создаёт новую возрастающую ревизию. Обязательный список сохраняется.</p><label className="infra-field"><span>Причина отката</span><input value={reason} onChange={event => setReason(event.target.value)} maxLength={500}/></label><div className="infra-table-wrap"><table><thead><tr><th>Время</th><th>Действие / ревизия</th><th>Причина</th><th>Восстановить содержание</th></tr></thead><tbody>{data.audit.map((value, index) => <tr key={value.id || index}><td>{date(value.created_at || value.at)}</td><td>{value.action}<small>{value.revision ?? "—"}</small></td><td>{value.reason || value.detail?.reason || "—"}</td><td><Button size="sm" variant="outline" disabled={!canWrite || busy || !reason.trim() || !Number.isInteger(value.revision) || value.action !== "settings_updated"} onClick={() => void mutate("/rollback", "POST", { revision: value.revision, reason: reason.trim() }, "Создана новая ревизия с предыдущим содержанием.")}>Восстановить ревизию</Button></td></tr>)}</tbody></table></div></section>}
  </div>;
}
