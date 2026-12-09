import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Seo } from "@/components/common/Seo";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { formatCatalogMoney, SUBSCRIPTION_DURATIONS, subscriptionName } from "@/config/subscriptionPresentation";
import { getAvailablePaymentMethods, getCheckoutServers, getOrderQuote, validateQuote } from "@/services/checkout";
import { verifiedPaymentUrl } from "@/services/api/http";
import type { Order, PaymentMethod, PaymentQuote, PaymentStatus } from "@/types";

export default function CheckoutPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { service, demoMode } = useDemoMode();
  const catalog = useServiceQuery((s) => s.getTariffs());
  const options = useServiceQuery(async () => demoMode
    ? { servers: [], methods: [{ id: "card_mir" as PaymentMethod, name: "Демо-оплата", currency: "RUB", available: true }] }
    : { servers: await getCheckoutServers(), methods: await getAvailablePaymentMethods() }, [demoMode]);
  const [selectedId, setSelectedId] = useState(params.get("tariff") || "");
  const [serverId, setServerId] = useState("");
  const [method, setMethod] = useState<PaymentMethod>(demoMode ? "card_mir" : "sbp");
  const [outcome, setOutcome] = useState<PaymentStatus>("success");
  const [order, setOrder] = useState<Order | null>(null);
  const [quote, setQuote] = useState<PaymentQuote | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [paymentUrl,setPaymentUrl] = useState("");
  const inFlight = useRef(false);
  const renewId = params.get("renew") || undefined;
  const tariffs = catalog.status === "success" ? catalog.data : [];
  const tariff = tariffs.find((candidate) => candidate.id === selectedId);
  const servers = options.status === "success" ? options.data.servers.filter((server) => server.status === "active" && (server.available_slots || 0) > 0) : [];
  const methods = options.status === "success" ? options.data.methods : [];
  const available = !!tariff && tariff.available !== false && methods.some((candidate) => candidate.id === method) && (demoMode || servers.some((server) => server.id === serverId)) && (!renewId || demoMode);

  useEffect(() => {
    setOrder(null); setQuote(null); setPending(false); setError(""); setPaymentUrl("");
    setMethod(demoMode ? "card_mir" : "sbp");
  }, [demoMode]);

  const complete = (id: string) => navigate(`/success/${encodeURIComponent(id)}`);
  const prepare = async () => {
    if (!tariff || !available || inFlight.current) return;
    inFlight.current = true; setBusy(true); setError("");
    try {
      // Preserve a created order after an interrupted quote fetch; never create it twice on retry.
      const next = order || (renewId
        ? await service.renewSubscription(renewId, tariff.periodMonths)
        : await service.createOrder({ tariffId: tariff.id, periodMonths: tariff.periodMonths, paymentMethod: method, serverId: demoMode ? undefined : serverId }));
      setOrder(next);
      if (!demoMode) setQuote(validateQuote(await getOrderQuote(next.id)));
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось создать заказ"); }
    finally { inFlight.current = false; setBusy(false); }
  };

  const pay = async () => {
    if (!order || (!demoMode && !quote) || inFlight.current) return;
    inFlight.current = true; setBusy(true); setError("");
    try {
      const result = await service.payOrder({ orderId: order.id, method, ...(demoMode ? { demoOutcome: outcome } : {}) });
      if (result.status === "success") { complete(order.id); return; }
      if (result.status === "failed") { setError("Оплата отклонена. Заказ сохранён; статус доступен в кабинете."); return; }
      if (!demoMode && result.paymentUrl) {
        setPaymentUrl(verifiedPaymentUrl(result.paymentUrl));
        setPending(true);
        return;
      }
      setPending(true);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось открыть оплату. Проверьте статус заказа в кабинете."); }
    finally { inFlight.current = false; setBusy(false); }
  };

  const recheck = async () => {
    if (!order || inFlight.current) return;
    inFlight.current = true; setBusy(true); setError("");
    try {
      const result = await service.getPaymentStatus(order.id);
      if (result.status === "success") complete(order.id);
      else if (result.status === "failed") setError("Оплата не подтверждена: заказ отклонён или отменён.");
      else setPending(true);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Статус временно недоступен"); }
    finally { inFlight.current = false; setBusy(false); }
  };

  useEffect(()=>{
    if(!pending||!order||demoMode)return;
    let attempts=0;
    let cancelled=false;
    const timer=window.setInterval(()=>{
      if(++attempts>10){window.clearInterval(timer);return;}
      service.getPaymentStatus(order.id).then(result=>{
        if(cancelled)return;
        if(result.status==="success"){window.clearInterval(timer);navigate(`/success/${encodeURIComponent(order.id)}`);}
        else if(result.status==="failed"){window.clearInterval(timer);setError("Оплата не подтверждена. Заказ отклонён или отменён.");}
      }).catch(()=>{});
    },3000);
    return()=>{cancelled=true;window.clearInterval(timer);};
  },[pending,order,service,demoMode,navigate]);

  return <><Seo title="Оформление подписки" path="/checkout" description="Проверьте тариф и подтверждённую сервером стоимость заказа TeaVPN." noindex />
    <section className="terminal-page container-x" style={{ maxWidth: 1000 }}>
      <Link className="terminal-text-link" to="/tariffs" data-testid="checkout-back-link">&lt; К подпискам</Link>
      <p className="terminal-kicker">&gt; CHECKOUT_ / {demoMode ? "PREVIEW" : "VERIFIED PAYMENT"}</p>
      <h1 data-testid="checkout-title">Ваш заказ<span className="terminal-cursor">_</span></h1>
      {demoMode && <p className="terminal-error" data-testid="checkout-demo-notice">PREVIEW / Все данные и результаты демонстрационные. Деньги не списываются.</p>}
      {catalog.status === "loading" && <p role="status">&gt; Загружаем действующий каталог…</p>}
      {catalog.status === "error" && <div className="terminal-panel"><p role="alert">Не удалось загрузить тарифы с сервера.</p><button className="terminal-button" onClick={catalog.retry}>[ ПОВТОРИТЬ ]</button></div>}
      {catalog.status === "success" && !tariff && <div className="terminal-panel"><h2>Тариф не выбран или недоступен</h2><p className="terminal-muted">Выберите предложение из действующего каталога.</p><Link className="terminal-button" to="/tariffs">[ ВЫБРАТЬ ПОДПИСКУ &gt; ]</Link></div>}
      {tariff && <div className="terminal-split" style={{ marginTop: 32 }}>
        <div className="terminal-panel" data-testid="checkout-summary">
          <p className="terminal-kicker">&gt; SUBSCRIPTION_{renewId ? " / RENEWAL" : ""}</p>
          <h2 data-testid="checkout-tariff-name">{subscriptionName(tariff.category)}</h2>
          <p className="terminal-muted">Срок подписки</p>
          <div className="terminal-duration" role="group" aria-label="Срок подписки">
            {SUBSCRIPTION_DURATIONS.map((months) => {
              const candidate = tariffs.find((item) => item.category === tariff.category && item.periodMonths === months && item.available !== false);
              return <button key={months} className={tariff.periodMonths === months ? "is-active" : ""} disabled={!!order || !candidate || busy} aria-pressed={tariff.periodMonths === months} onClick={() => candidate && setSelectedId(candidate.id)} data-testid={`checkout-period-${months}`}>[ {months}M ]</button>;
            })}
          </div>
          <dl className="terminal-specs" style={{ marginTop: 24 }}>
            <div><dt>ПЕРИОД</dt><dd data-testid="checkout-period">{tariff.periodMonths} мес.</dd></div>
            <div><dt>УСТРОЙСТВА</dt><dd>до {tariff.devicesLimit}</dd></div>
            <div><dt>КАТАЛОГ</dt><dd data-testid="checkout-total">{formatCatalogMoney(tariff.price, tariff.currency || "RUB")}</dd></div>
          </dl>
          {!demoMode && <label className="terminal-form" style={{ marginTop: 24 }}>ЛОКАЦИЯ
            <select className="terminal-input" value={serverId} disabled={!!order || busy} onChange={(event) => setServerId(event.target.value)} data-testid="checkout-server-select">
              <option value="">Выберите сервер</option>
              {servers.map((server) => <option key={server.id} value={server.id}>{server.country || server.name}{server.country && server.name ? ` · ${server.name}` : ""}</option>)}
            </select>
          </label>}
          {order && <p className="terminal-muted" data-testid="checkout-order-id">Заказ: {order.id}</p>}
          {quote && <div className="terminal-panel" style={{ marginTop: 24 }} data-testid="checkout-server-quote">
            <p className="terminal-kicker">&gt; SERVER QUOTE_</p>
            <p>Стоимость: {formatCatalogMoney(quote.amount_minor / 100, quote.currency)}</p>
            <strong>К оплате через СБП: {formatCatalogMoney(quote.provider_minor / 100, quote.provider_currency)}</strong>
            {quote.currency !== quote.provider_currency && <p className="terminal-muted">Пересчёт сервера, надбавка {quote.conversion_markup_percent}%. Итог зафиксирован в заказе.</p>}
            <p className="terminal-muted">Ссылка на оплату доступна в течение 15 минут после создания заказа.</p>
          </div>}
        </div>
        <div className="terminal-panel">
          <p className="terminal-kicker">&gt; PAYMENT_</p>
          {options.status === "loading" && <p role="status">Загружаем способы оплаты…</p>}
          {options.status === "error" && <><p role="alert">Не удалось получить способы оплаты и доступные серверы.</p><button className="terminal-button" onClick={options.retry}>[ ПОВТОРИТЬ ]</button></>}
          {methods.map((candidate) => <label key={candidate.id} className="terminal-muted" style={{ display: "block", marginBottom: 16 }}><input type="radio" name="payment-method" value={candidate.id} checked={method === candidate.id} disabled={busy || pending} onChange={() => setMethod(candidate.id)} /> {candidate.name} / {candidate.currency}</label>)}
          {options.status === "success" && !methods.length && <p role="status">Приём платежей временно недоступен. Заказ не будет создан.</p>}
          {!demoMode && options.status === "success" && !servers.length && <p role="status">Нет доступных серверов для нового заказа.</p>}
          {renewId && !demoMode && <p role="status">Продление конкретного профиля через сайт пока не поддерживается сервером. <Link to="/support">Обратитесь в поддержку &gt;</Link></p>}
          {demoMode && <label className="terminal-form">РЕЗУЛЬТАТ / PREVIEW<select className="terminal-input" value={outcome} onChange={(event) => setOutcome(event.target.value as PaymentStatus)}><option value="success">Успешно</option><option value="failed">Отказ</option><option value="pending">Ожидание</option></select></label>}
          {error && <p className="terminal-error" role="alert" data-testid="checkout-error">{error}</p>}
          {busy && <p role="status" data-testid="checkout-processing">&gt; Ожидаем ответ сервера…</p>}
          {paymentUrl&&<div className="terminal-notice" style={{marginTop:24}}><a href={paymentUrl} target="_blank" rel="noopener noreferrer" className="terminal-button" data-testid="checkout-provider-link">ОТКРЫТЬ ПЛАТЁЖНУЮ СТРАНИЦУ ↗</a><p style={{marginTop:14}}>Оплата откроется в отдельной вкладке. После оплаты вернитесь сюда и проверьте статус. Результат подтверждается только сервером.</p></div>}
          {pending && <p role="status" data-testid="checkout-result-pending">Подтверждение оплаты ещё не получено. Проверьте статус заказа.</p>}
          {!pending && (!order || (!demoMode && !quote)) && <button className="terminal-button" style={{ marginTop: 24 }} disabled={!available || busy} onClick={prepare} data-testid="checkout-create-button">[ {order ? "ПОЛУЧИТЬ РАСЧЁТ" : "СОЗДАТЬ ЗАКАЗ"} &gt; ]</button>}
          {!pending && order && (demoMode || quote) && <button className="terminal-button" style={{ marginTop: 24 }} disabled={busy} onClick={pay} data-testid="checkout-pay-button">[ {demoMode ? "ДЕМО-ОПЛАТА" : `ОПЛАТИТЬ ${formatCatalogMoney(quote!.provider_minor / 100, quote!.provider_currency)}`} &gt; ]</button>}
          {order && <button className="terminal-button secondary" style={{ marginTop: 12 }} disabled={busy} onClick={recheck} data-testid="checkout-recheck-button">[ ПРОВЕРИТЬ СТАТУС ]</button>}
          <p className="terminal-muted" style={{ marginTop: 24 }}>Оплачивая заказ, вы принимаете <Link to="/legal/terms">публичную оферту</Link>. До оплаты ознакомьтесь с <Link to="/legal/refund">условиями возврата</Link>. Статус оплаты подтверждает сервер.</p>
        </div>
      </div>}
    </section>
  </>;
}
