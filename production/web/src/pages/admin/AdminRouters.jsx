import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, AlertTriangle, ArrowRight, CheckCircle2, ChevronRight, Clock3, Copy, Download, FileText, Globe2, Laptop, Loader2, Plus, RefreshCw, Router, Search, Shield, Terminal, Wifi, X } from "lucide-react";
import { toast } from "sonner";
import { API, useAdminAuth } from "../../App";
import { AdminLayout } from "./AdminDashboard";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../../components/ui/dialog";
import { createFleetApi, fleetError, parseRouterCsv, safeResult, validateRouter, validateStationManifest } from "./routerFleetApi";
import RouterUpdates from "./RouterUpdates";
import RouterServiceConsole from "./RouterServiceConsole";
import "./AdminRouters.css";

const VIEW_LABELS = { routers: "Устройства", updates: "Обновления", stations: "Станции подготовки", jobs: "Операции", audit: "Журнал" };
const STATE_LABELS = { stock: "Заводской", prepared: "Подготовлен", managed: "Под управлением" };
const JOB_LABELS = { queued: "В очереди", leased: "Выполняется", awaiting_reconnect: "Ожидает подключения", succeeded: "Завершено", failed: "Ошибка", unknown: "Результат неизвестен", cancelled: "Отменено" };
const ACTIONS = {
  diagnostics: { label: "Диагностика", help: "Получить состояние и диагностические данные без изменения настроек.", icon: Activity },
  refresh: { label: "Обновить состояние", help: "Запросить актуальное состояние у агента роутера.", icon: RefreshCw },
  vpn_enable: { label: "Включить VPN", help: "Включить VPN с текущими настройками и подпиской клиента.", icon: Shield },
  vpn_disable: { label: "Выключить VPN", help: "Трафик выбранных устройств пойдёт напрямую. Действующие соединения могут прерваться.", icon: Wifi, danger: true },
  set_country: { label: "Изменить страну VPN", help: "Изменить страну выхода. Соединение VPN может быть кратковременно прервано.", icon: Globe2 },
  reboot: { label: "Перезагрузить", help: "Wi-Fi и интернет на выбранных роутерах временно отключатся.", icon: RefreshCw, danger: true },
  inspect: { label: "Проверить на станции", help: "Станция проверит подключённое устройство. Проверка не устанавливает прошивку.", icon: Terminal, station: true },
  prepare: { label: "Подготовить локально", help: "Проверить готовность станции и устройства к ручному этапу. Задание не записывает заводскую прошивку автоматически.", icon: Laptop, station: true },
};
const activeJobs = new Set(["queued", "leased", "awaiting_reconnect"]);
const date = value => {
  if (!value || Number.isNaN(Date.parse(value))) return "Нет данных";
  return new Intl.DateTimeFormat("ru-RU", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Moscow" }).format(new Date(value));
};
const fullDate = value => !value || Number.isNaN(Date.parse(value)) ? "Нет данных" : new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Europe/Moscow" }).format(new Date(value)) + " МСК";
const newKey = () => globalThis.crypto?.randomUUID?.() || `fleet-${Date.now()}-${Math.random().toString(36).slice(2)}`;
const array = value => Array.isArray(value) ? value : [];

function Pill({ children, tone = "neutral" }) { return <span className={`fleet-pill fleet-${tone}`}>{children}</span>; }
function Empty({ icon: Icon = Router, title, children, action }) { return <div className="fleet-empty"><span><Icon size={29}/></span><h3>{title}</h3><p>{children}</p>{action}</div>; }
function ErrorNote({ children }) { return children ? <div className="fleet-error" role="alert"><AlertTriangle size={17}/><span>{children}</span></div> : null; }
function FormField({ label, children, hint }) { return <label className="fleet-field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>; }
function JobPill({ status, job }) {
  if (job?.action === "prepare" && job.result?.manual_required) return <Pill tone="pending">Нужен ручной этап</Pill>;
  return <Pill tone={status === "succeeded" ? "good" : ["failed", "unknown"].includes(status) ? "bad" : activeJobs.has(status) ? "pending" : "neutral"}>{JOB_LABELS[status] || status || "Нет данных"}</Pill>;
}
function VpnLabel({ router }) {
  const vpn = router.telemetry?.vpn;
  if (!vpn || typeof vpn.enabled !== "boolean") return <span className="fleet-muted">Нет данных</span>;
  return <div className="fleet-vpn"><Pill tone={vpn.connected ? "good" : vpn.enabled ? "pending" : "neutral"}>{vpn.connected ? "Подключён" : vpn.enabled ? "Включён, нет туннеля" : "Выключен"}</Pill>{vpn.country && <small>{String(vpn.country).toUpperCase()}</small>}</div>;
}

export default function AdminRouters() {
  const { adminToken, adminLogout } = useAdminAuth();
  const api = useMemo(() => createFleetApi(API, adminToken), [adminToken]);
  const [view, setView] = useState("routers"), [routers, setRouters] = useState(null), [stations, setStations] = useState(null), [jobs, setJobs] = useState(null), [audit, setAudit] = useState(null);
  const [permissions, setPermissions] = useState({ write: false, diagnostics: false }), [capabilities, setCapabilities] = useState({}), [stats, setStats] = useState(null);
  const [accessKnown, setAccessKnown] = useState(false);
  const [loading, setLoading] = useState(true), [refreshing, setRefreshing] = useState(false), [error, setError] = useState(""), [lastUpdated, setLastUpdated] = useState(null);
  const [search, setSearch] = useState(""), [stateFilter, setStateFilter] = useState("all"), [batchFilter, setBatchFilter] = useState("all"), [tagFilter, setTagFilter] = useState("all");
  const [selected, setSelected] = useState([]), [addOpen, setAddOpen] = useState(false), [enrollment, setEnrollment] = useState(null), [operation, setOperation] = useState(null), [detailId, setDetailId] = useState(null), [jobDetail, setJobDetail] = useState(null);
  const sequence = useRef(0), mounted = useRef(true), activeLoad = useRef(null);
  const report = useCallback(cause => {
    if (cause?.response?.status === 401) { toast.error("Сеанс администратора завершён. Войдите заново."); adminLogout(); }
    else toast.error(fleetError(cause));
  }, [adminLogout]);
  const load = useCallback(async (quiet = false) => {
    if (!adminToken) return;
    activeLoad.current?.abort(); const controller = new AbortController(); activeLoad.current = controller;
    const request = ++sequence.current;
    if (!quiet) setRefreshing(true);
    const results = await Promise.allSettled([api.routers(controller.signal), api.stations(controller.signal), api.jobs(controller.signal), api.audit(controller.signal)]);
    if (!mounted.current || request !== sequence.current || controller.signal.aborted) return;
    const missing = [];
    const names = ["устройства", "станции", "операции", "журнал"];
    results.forEach((result, index) => {
      if (result.status === "rejected") {
        if (index === 0) { setPermissions({ write: false, diagnostics: false }); setCapabilities({}); setAccessKnown(false); }
        if (result.reason?.response?.status === 401) report(result.reason);
        missing.push(names[index]); return;
      }
      const value = result.value;
      if (index === 0 && Array.isArray(value?.routers)) { setRouters(value.routers); setStats(value.stats || null); setPermissions(value.permissions || { write: false, diagnostics: false }); setCapabilities(value.capabilities || {}); setAccessKnown(Boolean(value.permissions)); }
      else if (index === 1 && Array.isArray(value?.stations)) setStations(value.stations);
      else if (index === 2 && Array.isArray(value?.jobs)) setJobs(value.jobs);
      else if (index === 3 && Array.isArray(value?.audit || value?.events)) setAudit(value.audit || value.events);
      else { missing.push(names[index]); if (index === 0) { setPermissions({ write: false, diagnostics: false }); setCapabilities({}); setAccessKnown(false); } }
    });
    setError(missing.length ? `Не обновлены: ${missing.join(", ")}. Если ниже есть данные, они могут быть устаревшими.` : "");
    if (!missing.length) setLastUpdated(new Date().toISOString());
    setLoading(false); setRefreshing(false);
  }, [adminToken, api, report]);
  const loadRef = useRef(load); loadRef.current = load;
  useEffect(() => {
    mounted.current = true; void loadRef.current();
    const timer = setInterval(() => { if (document.visibilityState === "visible") void loadRef.current(true); }, 15000);
    return () => { mounted.current = false; sequence.current++; activeLoad.current?.abort(); clearInterval(timer); };
  }, [adminToken]);
  const list = array(routers), jobList = array(jobs), stationList = array(stations);
  const maxBatch = Math.min(100, capabilities.max_batch || 100);
  const filtered = useMemo(() => list.filter(item => {
    const haystack = [item.asset_tag, item.serial, item.mac, item.name, item.client_email, item.batch, ...array(item.tags)].filter(Boolean).join(" ").toLowerCase();
    return (!search.trim() || haystack.includes(search.trim().toLowerCase())) && (stateFilter === "all" || (stateFilter === "online" ? item.online === true : stateFilter === "offline" ? !item.online : item.state === stateFilter)) && (batchFilter === "all" || item.batch === batchFilter) && (tagFilter === "all" || array(item.tags).includes(tagFilter));
  }), [list, search, stateFilter, batchFilter, tagFilter]);
  const pendingCount = jobs ? jobList.filter(item => activeJobs.has(item.status)).length : null;
  const latestJobs = new Map(); [...jobList].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))).forEach(item => { if (!latestJobs.has(item.router_id)) latestJobs.set(item.router_id, item); });
  const attentionCount = jobs && routers ? list.filter(item => ["failed", "unknown"].includes(latestJobs.get(item.id)?.status)).length : null;
  const toggle = id => setSelected(current => current.includes(id) ? current.filter(value => value !== id) : current.length >= maxBatch ? (toast.error(`Выберите не больше ${maxBatch} устройств.`), current) : [...current, id]);
  const selectVisible = () => {
    const ids = filtered.map(item => item.id);
    if (ids.every(id => selected.includes(id))) setSelected(current => current.filter(id => !ids.includes(id)));
    else { const next = [...new Set([...selected, ...ids])]; if (next.length > maxBatch) toast.error(`Для одной операции можно выбрать до ${maxBatch} устройств. Уточните фильтр.`); else setSelected(next); }
  };
  const openOperation = (action, ids = selected) => { if (!ids.length) return; setOperation({ action, ids, key: newKey() }); };
  const canAction = action => action === "diagnostics" ? permissions.diagnostics : permissions.write;
  const actionAvailable = action => ACTIONS[action]?.station ? array(capabilities.station_actions).includes(action) : array(capabilities.actions).includes(action);

  return <AdminLayout title="Роутеры"><div className="fleet-page">
    <div className="fleet-heading"><div><span className="fleet-eyebrow">TEAVPN · УПРАВЛЕНИЕ УСТРОЙСТВАМИ</span><p>От регистрации партии до удалённой поддержки клиентов.</p><small>{lastUpdated ? `Обновлено ${date(lastUpdated)} МСК` : "Ожидаем данные сервера"}</small></div><div className="fleet-heading-actions"><Button variant="outline" onClick={() => void load()} disabled={refreshing} aria-label="Обновить реестр"><RefreshCw size={16} className={refreshing ? "animate-spin" : ""}/><span>Обновить</span></Button><Button disabled={!permissions.write} onClick={() => setAddOpen(true)} data-testid="fleet-add-router"><Plus size={17}/>Добавить роутеры</Button></div></div>
    <ErrorNote>{error}</ErrorNote>
    {accessKnown && !permissions.write && !loading && <div className="fleet-readonly"><Shield size={16}/><span>Режим поддержки: доступны просмотр и диагностика. Изменения выполняет суперадминистратор.</span></div>}
    <div className="fleet-stats">{[[Router, "Всего устройств", stats?.total ?? (routers ? list.length : null), "neutral"], [Wifi, "На связи", stats?.online ?? (routers ? list.filter(item => item.online).length : null), "good"], [AlertTriangle, "Требуют внимания", stats?.attention ?? attentionCount, "bad"], [Clock3, "Активных операций", stats?.queued ?? pendingCount, "pending"]].map(([Icon, label, value, tone]) => <div className="fleet-stat" key={label}><div><span>{label}</span><Icon size={18}/></div><strong className={`fleet-stat-${tone}`}>{value === null ? "—" : value}</strong>{label === "Требуют внимания" && <small>Последняя операция завершилась ошибкой</small>}</div>)}</div>
    <div className="fleet-tabs" role="tablist" aria-label="Управление роутерами">{Object.entries(VIEW_LABELS).map(([id, label]) => <button key={id} role="tab" aria-selected={view === id} onClick={() => setView(id)}>{label}{id === "jobs" && pendingCount > 0 && <span>{pendingCount}</span>}</button>)}</div>
    {view === "routers" && <>
      <div className="fleet-filters"><label className="fleet-search"><Search size={17}/><input value={search} onChange={event => setSearch(event.target.value)} placeholder="Номер, MAC, клиент или тег" aria-label="Поиск роутеров"/></label><select aria-label="Состояние роутера" value={stateFilter} onChange={event => setStateFilter(event.target.value)}><option value="all">Все состояния</option><option value="online">На связи</option><option value="offline">Не на связи</option>{Object.entries(STATE_LABELS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select><select aria-label="Партия" value={batchFilter} onChange={event => setBatchFilter(event.target.value)}><option value="all">Все партии</option>{[...new Set(list.map(item => item.batch).filter(Boolean))].map(value => <option key={value}>{value}</option>)}</select><select aria-label="Тег" value={tagFilter} onChange={event => setTagFilter(event.target.value)}><option value="all">Все теги</option>{[...new Set(list.flatMap(item => array(item.tags)))].map(value => <option key={value}>{value}</option>)}</select></div>
      {selected.length > 0 && <div className="fleet-selection"><span><CheckCircle2 size={17}/><strong>Выбрано: {selected.length}</strong></span><div>{["diagnostics", "refresh", "vpn_enable", "vpn_disable", "set_country", "reboot", "inspect", "prepare"].filter(action => actionAvailable(action) && canAction(action)).map(action => <button key={action} onClick={() => openOperation(action)}>{ACTIONS[action].label}</button>)}<button onClick={() => setSelected([])} aria-label="Снять выделение"><X size={17}/></button></div></div>}
      <div className="fleet-card fleet-inventory"><div className="fleet-table-heading"><h2>Реестр устройств</h2><span>{routers ? `${filtered.length} из ${list.length}` : "Загрузка…"}</span></div><p className="fleet-table-hint">Все столбцы доступны при прокрутке таблицы в сторону.</p><div className="fleet-table-scroll"><table><thead><tr><th><input type="checkbox" aria-label="Выбрать все видимые роутеры" checked={filtered.length > 0 && filtered.every(item => selected.includes(item.id))} disabled={!filtered.length} onChange={selectVisible}/></th><th>Устройство</th><th>Клиент</th><th>Прошивка</th><th>VPN</th><th>Связь</th><th><span className="sr-only">Действия</span></th></tr></thead><tbody>{filtered.map(item => <tr key={item.id} className={selected.includes(item.id) ? "fleet-row-selected" : ""}><td><input type="checkbox" checked={selected.includes(item.id)} onChange={() => toggle(item.id)} aria-label={`Выбрать ${item.asset_tag}`}/></td><td><button className="fleet-device-name" onClick={() => setDetailId(item.id)}><span className="fleet-device-icon"><Router size={20}/></span><span><strong>{item.asset_tag}</strong><small>{item.model === "xiaomi-rd23" ? "Xiaomi AX3000T · RD23" : item.model}</small></span></button><div className="fleet-device-ids">{item.serial && <span>SN {item.serial}</span>}{item.mac && <span>{item.mac}</span>}</div><div className="fleet-row-tags"><Pill>{STATE_LABELS[item.state] || item.state}</Pill>{item.batch && <span>{item.batch}</span>}{array(item.tags).slice(0, 2).map(tag => <span key={tag}>#{tag}</span>)}</div></td><td>{item.client_email ? <span className="fleet-client">{item.client_email}</span> : <span className="fleet-muted">Не назначен</span>}</td><td><span className="fleet-firmware">{item.firmware_version || item.telemetry?.firmware_version || "Нет данных"}</span></td><td><VpnLabel router={item}/></td><td><div className="fleet-connection"><span className={`fleet-online-dot ${item.online ? "is-online" : ""}`}/>{item.online ? "На связи" : "Не на связи"}</div><small className="fleet-lastseen" title={fullDate(item.last_seen_at)}>{date(item.last_seen_at)}</small></td><td><button className="fleet-row-open" aria-label={`Открыть ${item.asset_tag}`} onClick={() => setDetailId(item.id)}><ChevronRight size={20}/></button></td></tr>)}</tbody></table></div>{loading && !routers && <div className="fleet-loading"><Loader2 size={22} className="animate-spin"/>Загружаем реестр…</div>}{routers && !filtered.length && <Empty title={list.length ? "Устройства не найдены" : "Первый роутер начинается здесь"} action={!list.length && permissions.write ? <Button onClick={() => setAddOpen(true)}><Plus size={16}/>Добавить устройство</Button> : null}>{list.length ? "Попробуйте другой запрос или сбросьте фильтры." : "Добавьте один роутер или вставьте CSV партии. После регистрации подключите агент или локальную станцию."}</Empty>}</div>
      <div className="fleet-info-grid"><div className="fleet-info-card"><Laptop size={22}/><div><h3>Подготовка на macOS и Windows</h3><p>Станция работает рядом с роутером. Первая установка требует проверки модели, preflight, резервной копии и модельного установщика.</p><button onClick={() => setView("stations")}>Перейти к станциям <ArrowRight size={14}/></button></div></div><div className="fleet-info-card"><Shield size={22}/><div><h3>Удалённое управление</h3><p>Диагностика, VPN и перезагрузка доступны после подключения агента. Добавление записи в реестр само по себе не изменяет устройство.</p>{capabilities.runtime_update && <button onClick={() => setView("updates")}>Обновления TeaVPN <ArrowRight size={14}/></button>}{!capabilities.firmware_update && <small>Полная замена прошивки по воздуху пока недоступна.</small>}</div></div></div>
    </>}
    {view === "stations" && <Stations stations={stations} canWrite={permissions.write} onEnroll={() => setEnrollment({ kind: "station" })}/ >}
    {view === "updates" && <RouterUpdates api={api} routers={list} selected={selected} setSelected={setSelected} canWrite={permissions.write} available={capabilities.runtime_update === true} report={report}/ >}
    {view === "jobs" && <Operations jobs={jobs} routers={list} onOpen={setJobDetail}/ >}
    {view === "audit" && <Audit events={audit}/ >}
    <AddRouters open={addOpen} onClose={() => setAddOpen(false)} api={api} onCreated={() => { setAddOpen(false); void load(); }} report={report}/>
    <Enrollment config={enrollment} onClose={() => setEnrollment(null)} api={api} routers={list} report={report}/>
    <Operation config={operation} onClose={() => setOperation(null)} routers={list} stations={stationList} capabilities={capabilities} api={api} report={report} onQueued={() => { setOperation(null); setSelected([]); setView("jobs"); void load(); }}/>
    <RouterDetail id={detailId} onClose={() => setDetailId(null)} api={api} canWrite={permissions.write} canDiagnostics={permissions.diagnostics} report={report} onChanged={() => void load()} onEnroll={id => setEnrollment({ kind: "router", router_id: id })} onAction={(action, id) => openOperation(action, [id])} onJob={setJobDetail} capabilities={capabilities}/>
    <JobDetail job={jobDetail && (jobList.find(item => item.id === jobDetail.id) || jobDetail)} onClose={() => setJobDetail(null)} routers={list}/>
  </div></AdminLayout>;
}

function AddRouters({ open, onClose, api, onCreated, report }) {
  const [mode, setMode] = useState("single"), [form, setForm] = useState({ asset_tag: "", serial: "", mac: "", client_email: "", batch: "", notes: "" }), [csv, setCsv] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  useEffect(() => { if (open) { setError(""); setCsv(""); setForm({ asset_tag: "", serial: "", mac: "", client_email: "", batch: "", notes: "" }); } }, [open]);
  let preview = null; if (mode === "csv" && csv.trim()) { try { preview = parseRouterCsv(csv); } catch { /* Validation is reported on submit. */ } }
  async function submit(event) {
    event.preventDefault(); setError(""); let values;
    try { values = mode === "csv" ? parseRouterCsv(csv) : [{ ...Object.fromEntries(Object.entries(form).map(([key, value]) => [key, value.trim()]).filter(([, value]) => value)), model: "xiaomi-rd23" }]; values.forEach(item => validateRouter(item)); if (!values.length) throw new Error("Добавьте хотя бы одно устройство."); }
    catch (cause) { setError(cause.message); return; }
    setBusy(true);
    try { await api.bulk(values); toast.success(`Добавлено записей в реестр: ${values.length}. Настройки устройств не изменены.`); onCreated(); }
    catch (cause) { setError(fleetError(cause)); if (cause?.response?.status === 401) report(cause); }
    finally { setBusy(false); }
  }
  return <Dialog open={open} onOpenChange={value => { if (!value && !busy) onClose(); }}><DialogContent className="fleet-dialog fleet-dialog-wide"><DialogHeader><DialogTitle>Добавить роутеры</DialogTitle><DialogDescription>Регистрация оборудования в реестре. Прошивка и подключение к клиенту выполняются отдельно.</DialogDescription></DialogHeader><div className="fleet-mode"><button className={mode === "single" ? "is-active" : ""} onClick={() => { setMode("single"); setError(""); }}>Один роутер</button><button className={mode === "csv" ? "is-active" : ""} onClick={() => { setMode("csv"); setError(""); }}>Партия из CSV</button></div><form onSubmit={submit} className="fleet-form"><ErrorNote>{error}</ErrorNote>{mode === "single" ? <><div className="fleet-form-grid">{[["asset_tag", "Инвентарный номер *", "TEA-0001"], ["batch", "Партия", "Ноябрь 2026"], ["serial", "Серийный номер", "С наклейки на корпусе"], ["mac", "MAC-адрес", "AA:BB:CC:DD:EE:FF"], ["client_email", "Email клиента", "client@example.com"]].map(([id, label, placeholder]) => <FormField key={id} label={label}><input value={form[id]} onChange={event => setForm(current => ({ ...current, [id]: event.target.value }))} placeholder={placeholder} required={id === "asset_tag"} maxLength={id === "asset_tag" || id === "batch" ? 80 : 128} disabled={busy} type={id === "client_email" ? "email" : "text"}/></FormField>)}<FormField label="Модель"><input readOnly value="Xiaomi AX3000T · RD23 (MediaTek)"/></FormField></div><FormField label="Заметка"><textarea value={form.notes} onChange={event => setForm(current => ({ ...current, notes: event.target.value }))} maxLength={2000} rows={3} disabled={busy}/></FormField></> : <><FormField label="CSV с заголовком" hint="До 100 устройств. Разделитель — запятая. Поля с запятыми заключайте в двойные кавычки."><textarea className="fleet-csv" value={csv} onChange={event => setCsv(event.target.value)} rows={8} disabled={busy} spellCheck={false} placeholder={'asset_tag,serial,mac,client_email,batch\nTEA-0001,SN123,AA:BB:CC:DD:EE:FF,client@example.com,Ноябрь'} maxLength={120000} required/></FormField><div className="fleet-csv-preview"><FileText size={17}/>{preview ? `Готово к добавлению: ${preview.length}` : "Обязательное поле: asset_tag. Модель по умолчанию — xiaomi-rd23."}</div></>}<div className="fleet-dialog-actions"><Button type="button" variant="outline" onClick={onClose} disabled={busy}>Отмена</Button><Button type="submit" disabled={busy || (mode === "csv" && !csv.trim()) || (mode === "single" && !form.asset_tag.trim())}>{busy && <Loader2 size={16} className="animate-spin"/>}Добавить в реестр</Button></div></form></DialogContent></Dialog>;
}

function StationPackage({ open }) {
  const [file, setFile] = useState(null), [loading, setLoading] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController(); let alive = true;
    const timeout = setTimeout(() => controller.abort(), 12000);
    setFile(null); setLoading(true);
    fetch("/router-tools/station-package.json", { credentials: "omit", cache: "no-store", signal: controller.signal })
      .then(response => { if (!response.ok) throw new Error("Package unavailable"); return response.json(); })
      .then(value => { const manifest = validateStationManifest(value, window.location.origin); if (alive) setFile(manifest); })
      .catch(() => { /* An absent or invalid public manifest must never create a download link. */ })
      .finally(() => { clearTimeout(timeout); if (alive) setLoading(false); });
    return () => { alive = false; clearTimeout(timeout); controller.abort(); };
  }, [open]);
  if (!open) return null;
  async function copyHash() { try { await navigator.clipboard.writeText(file.sha256); toast.success("Полный SHA256 скопирован."); } catch { toast.error("Выделите SHA256 и скопируйте вручную."); } }
  return <div className="fleet-package"><div><Download size={20}/><strong>Помощник для macOS и Windows</strong></div>{loading ? <p>Проверяем доступность пакета…</p> : file ? <><a href={file.url} download={file.filename}><Download size={15}/>Скачать помощник · {Math.ceil(file.size / 1024)} КБ</a><p>Распакуйте ZIP. Требуется Python 3.10 или новее. В архиве есть инструкция и файлы запуска для обеих систем.</p><div className="fleet-package-hash"><span title={file.sha256}>SHA256 <code>{file.sha256.slice(0, 16)}…</code></span><button type="button" onClick={copyHash} aria-label="Скопировать полный SHA256 помощника"><Copy size={14}/></button></div><details><summary>Полная контрольная сумма</summary><code>{file.sha256}</code></details></> : <p>Пакет пока недоступен для загрузки. Можно использовать помощник из локальной копии проекта: <code>routers/station/</code>.</p>}</div>;
}

function Enrollment({ config, onClose, api, routers, report }) {
  const [name, setName] = useState(""), [platform, setPlatform] = useState("macos"), [code, setCode] = useState(null), [busy, setBusy] = useState(false), [error, setError] = useState(""), [now, setNow] = useState(Date.now());
  const epoch = useRef(0);
  useEffect(() => { epoch.current++; setCode(null); setError(""); setName(""); setPlatform("macos"); setBusy(false); return () => { epoch.current++; }; }, [config]);
  useEffect(() => { if (!code) return; const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, [code]);
  const station = config?.kind === "station", device = routers.find(item => item.id === config?.router_id), expired = code && Date.parse(code.expires_at) <= now;
  async function create(event) {
    event.preventDefault(); setBusy(true); setError(""); const request = epoch.current;
    try { const result = await api.enrollment(station ? { kind: "station", name: name.trim(), platform } : { kind: "router", router_id: config.router_id }); if (!result?.enrollment_code || !result.expires_at || Number.isNaN(Date.parse(result.expires_at))) throw new Error("Сервер не вернул код и срок действия."); if (request === epoch.current) { setCode(result); setNow(Date.now()); } }
    catch (cause) { if (request === epoch.current) setError(cause.response ? fleetError(cause) : cause.message); if (cause?.response?.status === 401) report(cause); }
    finally { if (request === epoch.current) setBusy(false); }
  }
  async function copy() { try { await navigator.clipboard.writeText(code.enrollment_code); toast.success("Код скопирован."); } catch { toast.error("Не удалось скопировать. Выделите код и скопируйте вручную."); } }
  return <Dialog open={Boolean(config)} onOpenChange={value => { if (!value) onClose(); }}><DialogContent className="fleet-dialog"><DialogHeader><DialogTitle>{station ? "Подключить станцию подготовки" : `Подключить ${device?.asset_tag || "роутер"}`}</DialogTitle><DialogDescription>{station ? "Локальный помощник на компьютере с macOS или Windows." : "Одноразовый код для агента управления TeaVPN на этом устройстве."}</DialogDescription></DialogHeader><StationPackage open={Boolean(config) && station}/><ErrorNote>{error}</ErrorNote>{!code ? <form className="fleet-form" onSubmit={create}>{station && <><FormField label="Название станции"><input value={name} onChange={event => setName(event.target.value)} placeholder="Например, Рабочее место 1" maxLength={96} required disabled={busy}/></FormField><FormField label="Операционная система"><select value={platform} onChange={event => setPlatform(event.target.value)} disabled={busy}><option value="macos">macOS</option><option value="windows">Windows</option></select></FormField></>}<div className="fleet-notice"><Shield size={18}/><p>Код даёт доступ к управлению. Он будет показан только здесь и не сохраняется в браузере. Передавайте его только своему агенту.</p></div><Button type="submit" disabled={busy || (station && !name.trim())}>{busy && <Loader2 size={16} className="animate-spin"/>}Создать одноразовый код</Button></form> : <div className="fleet-enrollment"><div className={`fleet-enrollment-code ${expired ? "is-expired" : ""}`}><span>ОДНОРАЗОВЫЙ КОД</span><code>{code.enrollment_code}</code><button onClick={copy} disabled={expired} aria-label="Скопировать код подключения"><Copy size={18}/></button></div><p className="fleet-code-expiry" role="status">{expired ? "Срок кода истёк. Закройте окно и создайте новый." : `Действует до ${fullDate(code.expires_at)}`}</p><ol className="fleet-steps">{station ? <><li><span>1</span><div><strong>Запустите локальный помощник</strong><p>На компьютере с {platform === "macos" ? "macOS" : "Windows"}, который подключён к сети подготавливаемого роутера. Требуется Python 3.10 или новее.</p><p>В локальной копии проекта откройте <code>{platform === "macos" ? "routers/station/Start-Station.command" : "routers\\station\\Start-Station.cmd"}</code>.</p></div></li><li><span>2</span><div><strong>Введите одноразовый код</strong><p>Используйте режим подключения станции. После регистрации она появится в разделе «Станции подготовки».</p></div></li><li><span>3</span><div><strong>Проверьте устройство перед установкой</strong><p>Первая прошивка требует preflight, проверенной резервной копии и установщика для точной аппаратной модели. Запись задания «Проверить» сама прошивку не устанавливает.</p></div></li></> : <><li><span>1</span><div><strong>Откройте агент на роутере</strong><p>В SSH-терминале роутера выполните:</p><pre className="fleet-command">python3 /usr/lib/teavpn/fleet_agent.py enroll</pre><p>Команда запросит код скрытым вводом. Код не заменяет пароль Wi-Fi или администратора.</p></div></li><li><span>2</span><div><strong>Подтвердите подключение кодом</strong><p>После регистрации включите службу агента:</p><pre className="fleet-command">{"/etc/init.d/teavpn-fleet enable\n/etc/init.d/teavpn-fleet start"}</pre><p>Агент появится в реестре после первого контакта. Удалённые задания ждут подключения.</p></div></li><li><span>3</span><div><strong>Проверьте подписку клиента отдельно</strong><p>Подключение управления не выдаёт платную подписку и не привязывает VPN-аккаунт клиента автоматически.</p></div></li></>}</ol><Button variant="outline" onClick={onClose}>Готово, закрыть</Button></div>}</DialogContent></Dialog>;
}

function Operation({ config, onClose, routers, stations, capabilities, api, report, onQueued }) {
  const [country, setCountry] = useState(""), [stationId, setStationId] = useState(""), [confirmation, setConfirmation] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState("");
  useEffect(() => { setError(""); setCountry(""); setStationId(""); setConfirmation(false); setBusy(false); }, [config]);
  if (!config) return null;
  const action = ACTIONS[config.action], items = routers.filter(item => config.ids.includes(item.id)), online = items.filter(item => item.online).length, activeStations = stations.filter(item => item.status !== "revoked"), countries = array(capabilities.countries);
  async function submit(event) {
    event.preventDefault(); if (!config.ids.length || config.ids.length > 100) return;
    if (action.danger && !confirmation) { setError("Подтвердите изменение работы выбранных устройств."); return; }
    if (config.action === "set_country" && !countries.some(item => item.id === country)) { setError("Выберите страну из списка."); return; }
    if (action.station && !stationId) { setError("Выберите станцию подготовки."); return; }
    setBusy(true); setError("");
    try { await api.job({ router_ids: config.ids, action: config.action, parameters: config.action === "set_country" ? { country } : {}, idempotency_key: config.key, ...(action.station ? { station_id: stationId } : {}) }); toast.success("Операция поставлена в очередь. Результат появится после ответа устройства."); onQueued(); }
    catch (cause) { setError(fleetError(cause)); if (cause?.response?.status === 401) report(cause); }
    finally { setBusy(false); }
  }
  return <Dialog open onOpenChange={value => { if (!value && !busy) onClose(); }}><DialogContent className="fleet-dialog"><DialogHeader><DialogTitle>{action.label}</DialogTitle><DialogDescription>{action.help}</DialogDescription></DialogHeader><form className="fleet-form" onSubmit={submit}><ErrorNote>{error}</ErrorNote><div className="fleet-operation-scope"><strong>Устройств: {config.ids.length}</strong><small>{online} на связи · {items.length - online} не на связи</small><p>{items.slice(0, 6).map(item => item.asset_tag).join(", ")}{items.length > 6 ? ` и ещё ${items.length - 6}` : ""}</p></div>{config.action === "set_country" && <FormField label="Страна выхода VPN"><select value={country} onChange={event => setCountry(event.target.value)} required disabled={busy}><option value="">Выберите страну</option>{countries.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></FormField>}{action.station && <FormField label="Станция подготовки"><select value={stationId} onChange={event => setStationId(event.target.value)} required disabled={busy}><option value="">Выберите станцию</option>{activeStations.map(item => <option key={item.id} value={item.id}>{item.name} · {item.platform === "macos" ? "macOS" : "Windows"} · {item.online ? "на связи" : "не на связи"}</option>)}</select></FormField>}<div className="fleet-notice"><Clock3 size={18}/><p>Задание выполняется агентом. Устройство не на связи получит его после подключения. Статус «В очереди» не означает, что настройки уже изменились.</p></div>{action.danger && <label className="fleet-check"><input type="checkbox" checked={confirmation} onChange={event => setConfirmation(event.target.checked)} disabled={busy}/><span>Подтверждаю действие для всех выбранных роутеров и временное изменение связи.</span></label>}<div className="fleet-dialog-actions"><Button type="button" variant="outline" onClick={onClose} disabled={busy}>Отмена</Button><Button type="submit" disabled={busy || (action.danger && !confirmation) || (config.action === "set_country" && !country) || (action.station && !stationId)}>{busy && <Loader2 size={16} className="animate-spin"/>}Поставить в очередь</Button></div></form></DialogContent></Dialog>;
}

function Stations({ stations, canWrite, onEnroll }) {
  return <><div className="fleet-section-heading"><div><h2>Станции подготовки</h2><p>Компьютеры рядом с оборудованием для локальной проверки.</p></div><Button disabled={!canWrite} onClick={onEnroll}><Plus size={16}/>Подключить станцию</Button></div><div className="fleet-stations">{array(stations).map(item => <div className="fleet-card fleet-station" key={item.id}><div className="fleet-station-heading"><span className="fleet-device-icon"><Laptop size={24}/></span><div><h3>{item.name}</h3><p>{item.platform === "macos" ? "macOS" : item.platform === "windows" ? "Windows" : item.platform}</p></div><Pill tone={item.status === "revoked" ? "bad" : item.online ? "good" : "neutral"}>{item.status === "revoked" ? "Доступ отозван" : item.online ? "На связи" : "Не на связи"}</Pill></div><dl><div><dt>Последний контакт</dt><dd>{date(item.last_seen_at)}</dd></div><div><dt>Подключена</dt><dd>{date(item.created_at)}</dd></div></dl><div className="fleet-row-tags">{array(item.capabilities).map(value => <span key={value}>{value}</span>)}</div></div>)}</div>{stations && !stations.length && <div className="fleet-card"><Empty icon={Laptop} title="Подключите первую станцию" action={canWrite ? <Button onClick={onEnroll}>Создать код подключения</Button> : null}>Помощник работает на macOS или Windows. Подключите компьютер к сети роутера и зарегистрируйте его одноразовым кодом.</Empty></div>}<div className="fleet-notice fleet-station-notice"><Terminal size={20}/><p><strong>Первичная установка выполняется локально.</strong> Станция не превращает произвольный роутер в поддерживаемый: сначала проверяются точная модель и ревизия, связь, резервная копия и совместимость образа. Проверка станции не означает успешную прошивку.</p></div></>;
}

function Operations({ jobs, routers, onOpen }) {
  const [filter, setFilter] = useState("all"); const items = array(jobs).filter(item => filter === "all" || (filter === "active" ? activeJobs.has(item.status) : ["failed", "unknown"].includes(item.status)));
  return <><div className="fleet-section-heading"><div><h2>Очередь операций</h2><p>Результаты подтверждаются агентом устройства или станции.</p></div><select aria-label="Фильтр операций" value={filter} onChange={event => setFilter(event.target.value)}><option value="all">Все операции</option><option value="active">В работе</option><option value="errors">Ошибки и неизвестный результат</option></select></div><div className="fleet-card"><div className="fleet-table-scroll"><table><thead><tr><th>Действие</th><th>Устройство</th><th>Результат</th><th>Создано</th><th><span className="sr-only">Подробнее</span></th></tr></thead><tbody>{items.map(item => <tr key={item.id}><td><button className="fleet-text-link" onClick={() => onOpen(item)}>{ACTIONS[item.action]?.label || item.action}</button><small className="fleet-job-id">{item.id}</small></td><td>{routers.find(router => router.id === item.router_id)?.asset_tag || item.router_id}</td><td><JobPill status={item.status} job={item}/></td><td>{date(item.created_at)}</td><td><button className="fleet-row-open" aria-label={`Открыть операцию ${item.id}`} onClick={() => onOpen(item)}><ChevronRight size={19}/></button></td></tr>)}</tbody></table></div>{jobs && !items.length && <Empty icon={Clock3} title="Операций пока нет">Выберите устройства в реестре и нужное действие. Здесь появится очередь и подтверждённые результаты.</Empty>}</div></>;
}

function Audit({ events, compact = false }) {
  return <div className={compact ? "fleet-audit" : "fleet-card fleet-audit"}>{!compact && <div className="fleet-table-heading"><h2>Журнал действий</h2><span>Время — МСК</span></div>}{array(events).slice(0, compact ? 15 : 100).map(item => <div className="fleet-audit-event" key={item.id}><span><FileText size={16}/></span><div><strong>{ACTIONS[item.action]?.label || item.action}</strong><p>{item.actor_id || "Система"}{item.router_id ? ` · ${item.router_id}` : ""}</p><small>{fullDate(item.at || item.created_at)}</small></div></div>)}{events && !events.length && <p className="fleet-inline-empty">Записей пока нет.</p>}</div>;
}

function RouterDetail({ id, onClose, api, canWrite, canDiagnostics, report, onChanged, onEnroll, onAction, onJob, capabilities }) {
  const [data, setData] = useState(null), [busy, setBusy] = useState(false), [loading, setLoading] = useState(false), [error, setError] = useState(""), [form, setForm] = useState({ client_email: "", batch: "", tags: "", notes: "" }), [tab, setTab] = useState("overview");
  const generation = useRef(0);
  useEffect(() => {
    const request = ++generation.current; setData(null); setError(""); setTab("overview"); if (!id) return;
    setLoading(true); api.detail(id).then(value => { if (request !== generation.current) return; if (!value?.router?.id) throw new Error("Некорректный ответ устройства."); setData(value); const item = value.router; setForm({ client_email: item.client_email || "", batch: item.batch || "", tags: array(item.tags).join(", "), notes: item.notes || "" }); }).catch(cause => { if (request === generation.current) { setError(fleetError(cause)); if (cause?.response?.status === 401) report(cause); } }).finally(() => { if (request === generation.current) setLoading(false); });
    return () => { generation.current++; };
  }, [id, api]);
  async function save(event) {
    event.preventDefault(); setError(""); const email = form.client_email.trim(), tags = [...new Set(form.tags.split(",").map(value => value.trim()).filter(Boolean))];
    if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { setError("Проверьте email клиента."); return; }
    if (tags.length > 20 || tags.some(value => value.length > 40)) { setError("До 20 тегов, каждый не длиннее 40 символов."); return; }
    setBusy(true);
    try { await api.update(id, { client_email: email || null, batch: form.batch.trim(), tags, notes: form.notes.trim() }); toast.success("Карточка устройства сохранена."); onChanged(); setData(current => ({ ...current, router: { ...current.router, client_email: email || null, batch: form.batch.trim(), tags, notes: form.notes.trim() } })); }
    catch (cause) { setError(fleetError(cause)); if (cause?.response?.status === 401) report(cause); }
    finally { setBusy(false); }
  }
  const item = data?.router;
  return <Dialog open={Boolean(id)} onOpenChange={value => { if (!value && !busy) onClose(); }}><DialogContent className="fleet-dialog fleet-dialog-detail"><DialogHeader><DialogTitle>{item?.asset_tag || "Карточка роутера"}</DialogTitle><DialogDescription>{item ? `${item.model} · ${STATE_LABELS[item.state] || item.state}` : "Сведения об устройстве и история операций"}</DialogDescription></DialogHeader><ErrorNote>{error}</ErrorNote>{loading && <div className="fleet-loading"><Loader2 size={22} className="animate-spin"/>Загружаем карточку…</div>}{item && <><div className="fleet-detail-tabs">{[["overview", "Устройство"], ["jobs", "Операции"], ["audit", "Журнал"], ...(canWrite ? [["service", "Сервисная консоль"]] : [])].map(([key, label]) => <button key={key} className={tab === key ? "is-active" : ""} onClick={() => setTab(key)}>{label}</button>)}</div>{tab === "service" && canWrite && <RouterServiceConsole api={api} router={item}/>}{tab === "overview" && <><div className="fleet-detail-summary"><Router size={29}/><div><strong>{item.online ? "Устройство на связи" : "Устройство не на связи"}</strong><small>Последний контакт: {fullDate(item.last_seen_at)}</small></div><VpnLabel router={item}/></div><dl className="fleet-detail-dl">{[["Серийный номер", item.serial], ["MAC-адрес", item.mac], ["Прошивка", item.firmware_version || item.telemetry?.firmware_version], ["Агент управления", item.agent_id ? "Подключён" : "Не подключён"]].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value || "Нет данных"}</dd></div>)}</dl><div className="fleet-detail-actions">{!item.agent_id && canWrite && <Button onClick={() => onEnroll(item.id)}><Shield size={16}/>Подключить управление</Button>}{canDiagnostics && array(capabilities.actions).includes("diagnostics") && <Button variant="outline" onClick={() => onAction("diagnostics", item.id)}><Activity size={16}/>Диагностика</Button>}{canWrite && array(capabilities.actions).includes("reboot") && <Button variant="outline" onClick={() => onAction("reboot", item.id)}>Перезагрузить</Button>}</div><form className="fleet-form fleet-detail-form" onSubmit={save}><h3>Данные реестра</h3><div className="fleet-form-grid"><FormField label="Email клиента"><input type="email" value={form.client_email} disabled={!canWrite || busy} maxLength={254} onChange={event => setForm(current => ({ ...current, client_email: event.target.value }))}/></FormField><FormField label="Партия"><input value={form.batch} disabled={!canWrite || busy} maxLength={80} onChange={event => setForm(current => ({ ...current, batch: event.target.value }))}/></FormField></div><FormField label="Теги" hint="Через запятую, например: офис, тест, выдан клиенту"><input value={form.tags} disabled={!canWrite || busy} maxLength={800} onChange={event => setForm(current => ({ ...current, tags: event.target.value }))}/></FormField><FormField label="Заметка"><textarea value={form.notes} disabled={!canWrite || busy} maxLength={2000} rows={3} onChange={event => setForm(current => ({ ...current, notes: event.target.value }))}/></FormField>{canWrite && <Button type="submit" disabled={busy}>{busy && <Loader2 size={16} className="animate-spin"/>}Сохранить карточку</Button>}</form></>}{tab === "jobs" && <div className="fleet-detail-job-list">{array(data.jobs).map(job => <button key={job.id} onClick={() => onJob(job)}><span><strong>{ACTIONS[job.action]?.label || job.action}</strong><small>{date(job.created_at)}</small></span><JobPill status={job.status} job={job}/><ChevronRight size={17}/></button>)}{!array(data.jobs).length && <p className="fleet-inline-empty">Операций для этого устройства пока нет.</p>}</div>}{tab === "audit" && <Audit events={array(data.audit)} compact/>}</>}</DialogContent></Dialog>;
}

function JobDetail({ job, onClose, routers }) {
  if (!job) return null;
  const router = routers.find(item => item.id === job.router_id);
  return <Dialog open onOpenChange={value => { if (!value) onClose(); }}><DialogContent className="fleet-dialog fleet-dialog-wide"><DialogHeader><DialogTitle>{ACTIONS[job.action]?.label || job.action}</DialogTitle><DialogDescription>{router?.asset_tag || job.router_id} · {job.id}</DialogDescription></DialogHeader><div className="fleet-job-status"><JobPill status={job.status} job={job}/>{activeJobs.has(job.status) && <span><Loader2 size={15} className="animate-spin"/>Ожидаем подтверждение исполнителя</span>}</div><dl className="fleet-detail-dl"><div><dt>Создано</dt><dd>{fullDate(job.created_at)}</dd></div><div><dt>Начато</dt><dd>{job.started_at ? fullDate(job.started_at) : "Ещё не начато"}</dd></div><div><dt>Завершено</dt><dd>{job.finished_at ? fullDate(job.finished_at) : "Не подтверждено"}</dd></div>{job.error_code && <div><dt>Код ошибки</dt><dd>{job.error_code}</dd></div>}</dl>{job.status === "unknown" && <div className="fleet-notice"><AlertTriangle size={19}/><p>Результат неизвестен. Не повторяйте изменение вслепую: сначала обновите состояние или выполните диагностику.</p></div>}{job.action === "prepare" && job.result?.manual_required && <div className="fleet-notice"><Terminal size={19}/><p><strong>Дальше нужен ручной этап.</strong> Проверка завершена, но прошивка не установлена. Выполните preflight и резервное копирование, затем используйте проверенный установщик для точной модели. Не запускайте повторную запись образа без проверки текущего состояния устройства.</p></div>}{job.result != null && <div className="fleet-result"><h3>Ответ исполнителя</h3><pre>{JSON.stringify(safeResult(job.result), null, 2)}</pre></div>}{!job.result && <p className="fleet-inline-empty">Подтверждённый результат ещё не получен.</p>}</DialogContent></Dialog>;
}
