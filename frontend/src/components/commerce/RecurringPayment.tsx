import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { verifiedPaymentUrl } from "@/services/api/http";
import { cancelRecurring, commerceMoney, createRecurring, getRecurring, type RecurringOverview } from "@/services/commerce";

export function RecurringPayment({ orderId }: { orderId: string }) {
  const [data, setData] = useState<RecurringOverview | null>(null);
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const [consent, setConsent] = useState(false); const [dataConsent, setDataConsent] = useState(false);
  const identity = useRef(crypto.randomUUID()); const running = useRef(false);
  const refresh = useCallback(async () => { setData(await getRecurring(orderId)); }, [orderId]);
  useEffect(() => {
    let alive = true; setData(null); setError(""); setConsent(false); setDataConsent(false); identity.current = crypto.randomUUID();
    getRecurring(orderId).then(value => { if (alive) setData(value); }).catch(cause => { if (alive) setError(cause.message); });
    return () => { alive = false; };
  }, [orderId]);
  const sub = data?.subscription;
  useEffect(() => {
    if (sub?.cancel_requested || ["cancelled", "expired", "create_rejected"].includes(sub?.status || "")) {
      setConsent(false); setDataConsent(false);
    }
  }, [sub?.id, sub?.status, sub?.cancel_requested]);
  useEffect(() => {
    if (!data || data.eligible && !["creating", "pending_binding"].includes(sub?.status || "") && !sub?.cancel_requested) return;
    const timer = window.setInterval(() => { void refresh().catch(() => undefined); }, 10000);
    return () => window.clearInterval(timer);
  }, [data, sub?.status, sub?.cancel_requested, refresh]);
  const start = async () => {
    if (!consent || !dataConsent || running.current) return;
    running.current = true; setBusy(true); setError("");
    try { await createRecurring(orderId, identity.current); await refresh(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось подключить автопродление"); identity.current = crypto.randomUUID(); await refresh().catch(() => undefined); }
    finally { running.current = false; setBusy(false); }
  };
  const cancel = async () => {
    if (!sub || running.current) return;
    running.current = true; setBusy(true); setError("");
    setConsent(false); setDataConsent(false); identity.current = crypto.randomUUID();
    try { await cancelRecurring(sub.id); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось подтвердить отмену у банка. Проверьте статус."); }
    finally { await refresh().catch(() => undefined); running.current = false; setBusy(false); }
  };
  if (!data) return <div className="commerce-instructions"><h2>Автопродление</h2><p role={error ? "alert" : "status"}>{error || "Проверяем условия автопродления…"}</p></div>;
  const terminal = !sub || sub.cancel_requested || ["cancelled", "expired", "create_rejected"].includes(sub.status);
  const canStart = data.available && data.eligible && terminal;
  const terms = data.terms;
  const active = sub?.status === "active" && !sub.cancel_requested && !sub.requires_attention && !sub.rebind_required;
  return <article className="commerce-instructions commerce-form" aria-label="Автопродление VPN">
    <h2>Автопродление VPN</h2>
    {terms && <p><strong>{commerceMoney((sub?.amount_minor ?? terms.amount_minor) / 100)} каждые {sub?.interval_days ?? terms.interval_days} дней.</strong> В сумму входят VPN и дополнительные устройства. Разовые пакеты трафика повторно не покупаются.</p>}
    {sub?.cancel_requested ? <p role="status">{["cancelled", "expired"].includes(sub.status) ? "Автопродление отменено." : "Отмена запрошена. Новые списания сайтом остановлены; подтверждение отмены в X-Hub ещё проверяется."} Оплаченный доступ сохраняется. Уже начатый платёж может завершиться.</p>
      : active ? <p role="status">Автопродление подключено. Следующее списание — не раньше {sub?.next_charge_at ? new Date(sub.next_charge_at).toLocaleString("ru-RU") : "окончания оплаченного периода"}. Банк может потребовать более позднюю дату.</p>
      : sub?.requires_attention || sub?.rebind_required || sub?.status === "paused" ? <p role="status">Автоплатёж требует внимания. Новые попытки списания остановлены. Обратитесь в поддержку; если банк отозвал привязку, отмените её и подключите заново.</p>
      : sub?.status === "pending_binding" ? <p role="status">Осталось подтвердить автопродление в приложении банка. Сейчас оплаченный период повторно не списывается. Возврат из банка сам по себе не подтверждает привязку.</p>
      : sub?.status === "creating" ? <p role="status">Проверяем создание банковской привязки. Повторное нажатие не создаёт второй мандат.</p>
      : !data.eligible ? <p>Подключение станет доступно после оплаты и активации VPN.</p>
      : !data.available ? <p>Подключение новых автоплатежей временно недоступно.</p> : <p>Подключается отдельно и только с вашим согласием. Первая покупка уже оплачена; подтверждение привязки не списывает её повторно.</p>}
    {canStart && <>
      <label className="commerce-payment-consent"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} /><span>Соглашаюсь на регулярное списание {commerceMoney((terms?.amount_minor ?? 0) / 100)} каждые {terms?.interval_days} дней по <Link to="/legal/terms#recurring">условиям автопродления</Link>. Отмена доступна здесь и через «Мои подписки → Покупки и автоплатежи».</span></label>
      <label className="commerce-payment-consent"><input type="checkbox" checked={dataConsent} onChange={event => setDataConsent(event.target.checked)} /><span>Согласен на передачу X-Hub телефона из первой оплаты, идентификатора аккаунта и условий подписки для создания банковской привязки согласно <Link to="/legal/privacy">политике конфиденциальности</Link>.</span></label>
      <button className="catalog-button" disabled={busy || !consent || !dataConsent} onClick={start}>{busy ? "ПОДКЛЮЧАЕМ…" : "ПОДКЛЮЧИТЬ АВТОПРОДЛЕНИЕ"}</button>
    </>}
    {sub?.binding_url && !sub.cancel_requested && <a className="catalog-button catalog-button-primary" href={verifiedPaymentUrl(sub.binding_url)} target="_blank" rel="noreferrer">ПОДТВЕРДИТЬ В БАНКЕ</a>}
    {!terminal && !sub?.cancel_requested && <button className="catalog-button" disabled={busy} onClick={cancel}>{busy ? "ПРОВЕРЯЕМ…" : "ОТМЕНИТЬ АВТОПРОДЛЕНИЕ"}</button>}
    {sub && <button className="catalog-button" disabled={busy} onClick={() => refresh().catch(cause => setError(cause.message))}>ОБНОВИТЬ АВТОПЛАТЁЖ</button>}
    {error && <p role="alert">{error}</p>}
  </article>;
}
