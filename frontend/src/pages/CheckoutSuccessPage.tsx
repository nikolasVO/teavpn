import { useEffect } from "react";
import { useLocation, useParams, useSearchParams } from "react-router-dom";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { QRCodeSVG } from "qrcode.react";
import { Seo } from "@/components/common/Seo";
import { CopyLinkField } from "@/components/common/CopyLinkField";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { formatCatalogMoney } from "@/config/subscriptionPresentation";
import { buildHappLink } from "@/config/apps";

export default function CheckoutSuccessPage() {
  const [params] = useSearchParams();
  const route = useParams<{ orderId: string }>();
  const location = useLocation();
  const { demoMode } = useDemoMode();
  const orderId = route.orderId || params.get("order") || "";
  const failedReturn = location.pathname === "/payment/fail";
  const query = useServiceQuery(async (service) => {
    if (!orderId) return null;
    const order = await service.getOrder(orderId);
    // A return URL or query parameter is never proof of payment.
    // Only this authenticated server response can unlock the paid state.
    if (order.status !== "paid") return { order, subscription: null, link: null };
    if (!order.subscriptionId) return { order, subscription: null, link: null };
    const [subscription, link] = await Promise.all([service.getSubscription(order.subscriptionId), service.getSubscriptionLink(order.subscriptionId)]);
    return { order, subscription, link };
  }, [orderId]);
  const pending = query.status === "success" && query.data?.order.status === "awaiting_payment";

  useEffect(() => {
    if (!pending) return;
    // Poll a bounded number of times. A late webhook remains visible through manual refresh.
    let count = 0;
    const timer = window.setInterval(() => { if (++count <= 10) void query.refresh(); else window.clearInterval(timer); }, 3000);
    return () => window.clearInterval(timer);
    // query.refresh intentionally omitted: the query fetcher follows orderId via useServiceQuery.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending, orderId]);

  const data = query.status === "success" ? query.data : null;
  const paid = data?.order.status === "paid";
  const declined = data?.order.status === "failed" || data?.order.status === "cancelled";
  return <><Seo title={paid ? "Оплата подтверждена" : "Статус оплаты"} path="/checkout/success" description="Подтверждённый сервером статус заказа TeaVPN." noindex />
    <section className="terminal-page container-x" style={{ maxWidth: 850 }}>
      <p className="terminal-kicker">&gt; PAYMENT_STATUS_ / {demoMode ? "PREVIEW" : "SERVER VERIFIED"}</p>
      <div className="terminal-panel" data-testid={paid ? "subscription-ready" : "payment-status"}>
        <h1 data-testid="ready-title">{paid ? "Оплата подтверждена" : declined ? "Оплата не подтверждена" : "Проверяем ваш заказ"}<span className="terminal-cursor">_</span></h1>
        {demoMode && <p className="terminal-error">PREVIEW / Результат демонстрационный. Доступ к VPN не предоставляется.</p>}
        {!orderId && <p className="terminal-muted">{failedReturn ? "Платёжная система вернула вас без подтверждения. Проверьте заказ в кабинете перед повторной оплатой." : "Номер заказа не передан. Посмотрите историю заказов в кабинете."}</p>}
        {orderId && query.status === "loading" && <p role="status">&gt; Запрашиваем статус у сервера…</p>}
        {(query.status === "error" || query.status === "unavailable") && <p className="terminal-error" role="alert">Не удалось подтвердить статус заказа. Проверьте вход в аккаунт и повторите запрос.</p>}
        {data && <>
          <p className="terminal-muted" data-testid="ready-order">Заказ {data.order.id}</p>
          <dl className="terminal-specs" style={{ marginTop: 24 }}>
            <div><dt>ТАРИФ</dt><dd data-testid="ready-tariff">{data.order.tariffName}</dd></div>
            <div><dt>СУММА</dt><dd>{formatCatalogMoney(data.order.amount, data.order.currency)}</dd></div>
            <div><dt>СТАТУС</dt><dd>{paid ? "ОПЛАЧЕН" : declined ? "ОТКЛОНЁН / ОТМЕНЁН" : "ОЖИДАЕТ ПОДТВЕРЖДЕНИЯ"}</dd></div>
          </dl>
          {pending && <p role="status" style={{ marginTop: 24 }}>Банк ещё не подтвердил платёж. Мы проверяем статус; при задержке обновите его вручную. Повторная оплата не требуется.</p>}
          {paid && !data.link && <p style={{ marginTop: 24 }}>Платёж получен. Статус выдачи VPN-доступа и ваши профили доступны в разделе «Мои подписки».</p>}
          {paid && data.link && <div style={{ marginTop: 28 }} data-testid="ready-subscription-link">
            <p className="terminal-kicker">&gt; {demoMode ? "DEMO LINK_" : "PRIVATE SUBSCRIPTION_"}</p>
            <CopyLinkField value={data.link.url} testId="ready-link" />
            <div style={{ display: "inline-block", padding: 16, marginTop: 24, background: "white" }}><QRCodeSVG data-testid="ready-qr" value={data.link.qrValue} size={176} fgColor="#050807" /></div>
            <p className="terminal-muted">{demoMode ? "Демонстрационная ссылка не даёт доступа к VPN." : "Не передавайте персональную ссылку другим людям."}</p>
            <a className="terminal-button" href={buildHappLink(data.link.url)} data-testid="ready-open-in-app">[ ОТКРЫТЬ В ПРИЛОЖЕНИИ &gt; ]</a>
          </div>}
        </>}
        <div className="terminal-actions" style={{ marginTop: 28 }}>
          {orderId && <button className="terminal-button secondary" onClick={query.retry} data-testid="payment-status-refresh">[ ПРОВЕРИТЬ СТАТУС ]</button>}
          <Link className="terminal-button" to={paid ? "/dashboard/subscriptions" : "/dashboard/payments"} data-testid="ready-go-dashboard">[ {paid ? "МОИ ПОДПИСКИ" : "ЗАКАЗЫ И ОПЛАТЫ"} &gt; ]</Link>
          <Link className="terminal-text-link" to="/help">Поддержка &gt;</Link>
        </div>
      </div>
    </section>
  </>;
}
