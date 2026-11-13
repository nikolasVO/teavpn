import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Clock3, Download, Loader2, Pause, RefreshCw, Shield } from "lucide-react";
import { Button } from "../../components/ui/button";
import { fleetError } from "./routerFleetApi";

const labels = { pending: "Ожидает подключения", offered: "Предложено роутеру", downloading: "Скачивается", verified: "Проверено", installing: "Устанавливается", awaiting_health: "Проверка после установки", healthy: "Установлено", rolled_back: "Возвращена предыдущая версия", failed: "Ошибка", deferred: "Отложено роутером", cancelled: "Назначение отменено" };
const tone = state => state === "healthy" ? "good" : ["failed", "rolled_back"].includes(state) ? "bad" : "pending";
const newKey = () => globalThis.crypto?.randomUUID?.() || `ota-${Date.now()}-${Math.random().toString(36).slice(2)}`;
const date = value => {
  const parsed = typeof value === "number" ? new Date(value * 1000) : new Date(value);
  return Number.isNaN(parsed.getTime()) ? "Нет данных" : new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Moscow" }).format(parsed);
};
const readiness = router => !router.online ? "Не на связи — назначение сохранится" : router.runtime_update_ready ? "Готов к обновлению" : "Нужна установка модуля обновлений";

export default function RouterUpdates({ api, routers, selected, setSelected, canWrite, available, report }) {
  const [releases, setReleases] = useState(null), [campaigns, setCampaigns] = useState(null);
  const [releaseId, setReleaseId] = useState(""), [chosenRelease, setChosenRelease] = useState(""), [channel, setChannel] = useState("pilot");
  const [loading, setLoading] = useState(false), [busy, setBusy] = useState(""), [error, setError] = useState(""), [notice, setNotice] = useState("");
  const generation = useRef(0), request = useRef(null), pendingCreate = useRef(null), alive = useRef(true);
  const targetIds = selected.filter(id => routers.some(router => router.id === id));
  const load = useCallback(async () => {
    request.current?.abort();
    const controller = new AbortController(); request.current = controller;
    const current = ++generation.current; setLoading(true);
    const results = await Promise.allSettled([api.otaReleases(controller.signal), api.otaCampaigns(controller.signal)]);
    if (!alive.current || current !== generation.current || controller.signal.aborted) return;
    const missing = [];
    results.forEach((result, index) => {
      if (result.status === "rejected") {
        missing.push(index === 0 ? "релизы" : "кампании");
        if (result.reason?.response?.status === 401) report(result.reason);
      } else if (index === 0 && Array.isArray(result.value?.releases)) setReleases(result.value.releases);
      else if (index === 1 && Array.isArray(result.value?.campaigns)) setCampaigns(result.value.campaigns);
      else missing.push(index === 0 ? "релизы" : "кампании");
    });
    setError(missing.length ? `Не обновлены ${missing.join(" и ")}. Показанные данные могут быть устаревшими.` : "");
    setLoading(false);
  }, [api, report]);
  useEffect(() => {
    alive.current = true; void load();
    const timer = setInterval(() => { if (document.visibilityState === "visible") void load(); }, 15000);
    return () => { alive.current = false; generation.current++; request.current?.abort(); clearInterval(timer); };
  }, [load]);
  const fail = cause => { if (alive.current) setError(fleetError(cause)); if (cause?.response?.status === 401) report(cause); };
  async function register(event) {
    event.preventDefault(); setBusy("register"); setError(""); setNotice("");
    try {
      const result = await api.otaRegister(releaseId.trim());
      if (!alive.current) return;
      setChosenRelease(result.release.id); setReleaseId("");
      setNotice("Подпись и файлы релиза проверены. Теперь можно назначить его устройствам.");
      await load();
    } catch (cause) { fail(cause); }
    finally { if (alive.current) setBusy(""); }
  }
  async function create(event) {
    event.preventDefault(); if (!targetIds.length || !chosenRelease) return;
    const payload = { release_id: chosenRelease, router_ids: [...targetIds].sort(), channel, pause_after_failures: 1 };
    const fingerprint = JSON.stringify(payload);
    if (pendingCreate.current?.fingerprint !== fingerprint) pendingCreate.current = { fingerprint, key: newKey() };
    setBusy("create"); setError(""); setNotice("");
    try {
      await api.otaCreateCampaign({ ...payload, idempotency_key: pendingCreate.current.key });
      pendingCreate.current = null;
      if (!alive.current) return;
      setNotice(`Обновление назначено устройствам: ${targetIds.length}. Роутеры не на связи получат его после подключения.`);
      await load();
    } catch (cause) { fail(cause); }
    finally { if (alive.current) setBusy(""); }
  }
  async function pause(id) {
    setBusy(id); setError(""); setNotice("");
    try {
      await api.otaPause(id);
      if (!alive.current) return;
      setNotice("Выдача новых предложений приостановлена. Роутеры, уже принявшие обновление, могут завершить установку.");
      await load();
    } catch (cause) { fail(cause); }
    finally { if (alive.current) setBusy(""); }
  }
  const toggle = id => setSelected(current => current.includes(id) ? current.filter(value => value !== id) : current.length < 100 ? [...current, id] : current);
  const mutable = canWrite && available && !busy;
  return <>
    <div className="fleet-section-heading"><div><h2>Обновления TeaVPN</h2><p>Подписанные пакеты приложения, постепенный выпуск и подтверждение результата.</p></div><Button variant="outline" disabled={loading} onClick={() => void load()}><RefreshCw size={16} className={loading ? "animate-spin" : ""}/>Обновить выпуски</Button></div>
    {error && <div className="fleet-error" role="alert"><AlertTriangle size={17}/><span>{error}</span></div>}
    {notice && <div className="fleet-notice" role="status"><Shield size={18}/><p>{notice}</p></div>}
    <div className="fleet-notice"><Shield size={19}/><p>Обновляются компоненты TeaVPN с сохранением настроек. Полная замена OpenWrt и драйверов по воздуху пока отключена. Автоустановка требует модуля обновлений на роутере и следует его каналу и расписанию. Оплаченная VPN-подписка для получения обновлений не требуется.</p></div>
    {!available && <div className="fleet-notice"><Clock3 size={18}/><p>Сервер ещё не подтвердил поддержку обновлений. Создание кампаний недоступно.</p></div>}
    <div className="fleet-info-grid">
      <form className="fleet-card fleet-station fleet-form" onSubmit={register}><h3>Зарегистрировать релиз</h3><label className="fleet-field"><span>Идентификатор опубликованного релиза</span><input value={releaseId} onChange={event => setReleaseId(event.target.value)} placeholder="runtime-20261110-01" pattern="[A-Za-z0-9][A-Za-z0-9_-]{0,95}" maxLength={96} required disabled={!mutable}/><small>Сервер проверит подпись и целостность заранее опубликованного пакета.</small></label><Button type="submit" disabled={!mutable || !releaseId.trim()}>{busy === "register" ? <Loader2 size={16} className="animate-spin"/> : <Download size={16}/>}Проверить и зарегистрировать</Button></form>
      <form className="fleet-card fleet-station fleet-form" onSubmit={create}><h3>Назначить обновление</h3><label className="fleet-field"><span>Релиз для установки</span><select value={chosenRelease} onChange={event => setChosenRelease(event.target.value)} required disabled={!mutable}><option value="">Выберите проверенный релиз</option>{(releases || []).map(release => <option key={release.id} value={release.id} disabled={release.expires_at * 1000 <= Date.now()}>{release.version} · {release.id} · №{release.sequence}</option>)}</select></label><label className="fleet-field"><span>Канал выпуска</span><select value={channel} onChange={event => setChannel(event.target.value)} disabled={!mutable}><option value="pilot">Пилотный</option><option value="stable">Стабильный</option></select><small>Канал должен совпадать с настройкой обновлений выбранных роутеров.</small></label><p className="fleet-muted">Выбрано устройств: {targetIds.length}. После первого сбоя выпуск автоматически приостановится.</p><Button type="submit" disabled={!mutable || !chosenRelease || !targetIds.length}>{busy === "create" && <Loader2 size={16} className="animate-spin"/>}Назначить выбранным ({targetIds.length})</Button></form>
    </div>
    <div className="fleet-card"><div className="fleet-table-heading"><h2>Получатели обновления</h2><span>До 100 устройств за кампанию</span></div><div className="fleet-table-scroll"><table><thead><tr><th><span className="sr-only">Выбор</span></th><th>Роутер</th><th>Готовность</th><th>Последний пакет</th></tr></thead><tbody>{routers.map(router => <tr key={router.id} className={targetIds.includes(router.id) ? "fleet-row-selected" : ""}><td><input type="checkbox" aria-label={`Обновить ${router.asset_tag}`} checked={targetIds.includes(router.id)} disabled={!mutable || (!targetIds.includes(router.id) && targetIds.length >= 100)} onChange={() => toggle(router.id)}/></td><td>{router.asset_tag}</td><td><span className="fleet-muted">{readiness(router)}</span></td><td><span className="fleet-firmware">{router.runtime_release_id || "Нет подтверждённого пакета"}</span></td></tr>)}</tbody></table></div>{!routers.length && <p className="fleet-inline-empty">Сначала добавьте роутеры в реестр.</p>}</div>
    <div className="fleet-section-heading"><div><h2>Кампании обновления</h2><p>Установка считается завершённой после проверки самого роутера.</p></div></div>
    {campaigns === null && loading && <div className="fleet-loading"><Loader2 size={20} className="animate-spin"/>Загружаем кампании…</div>}
    {campaigns?.length === 0 && <div className="fleet-card"><p className="fleet-inline-empty">Кампаний пока нет. Зарегистрируйте релиз и выберите получателей.</p></div>}
    {(campaigns || []).map(campaign => <div className="fleet-card" key={campaign.id}><div className="fleet-table-heading"><div><h2>{campaign.release_id}</h2><small className="fleet-muted">{campaign.channel === "pilot" ? "Пилотный" : "Стабильный"} · {date(campaign.created_at)} МСК · {campaign.status === "paused" ? "Приостановлено" : "Выпуск активен"}{campaign.pause_reason === "failure_threshold" ? " после ошибки установки" : ""}</small></div>{campaign.status === "active" && <Button variant="outline" disabled={!mutable} onClick={() => void pause(campaign.id)}><Pause size={15}/>Приостановить</Button>}</div><div className="fleet-table-scroll"><table><thead><tr><th>Устройство</th><th>Результат</th><th>Последнее изменение</th></tr></thead><tbody>{(campaign.targets || []).map(target => { const router = routers.find(item => item.id === target.router_id); return <tr key={target.router_id}><td>{router?.asset_tag || target.router_id}</td><td><span className={`fleet-pill fleet-${tone(target.state)}`}>{labels[target.state] || target.state}</span>{target.state === "pending" && router?.online && !router.runtime_update_ready && <small className="fleet-lastseen">Нужна установка модуля обновлений</small>}{target.error_code && <small className="fleet-lastseen">{target.error_code}</small>}</td><td>{date(target.updated_at)} МСК</td></tr>; })}</tbody></table></div></div>)}
  </>;
}
