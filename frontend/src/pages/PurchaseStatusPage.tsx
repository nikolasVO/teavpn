import { useCallback, useEffect, useState } from "react";
import { useLocation, useParams } from "react-router-dom";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { Seo } from "@/components/common/Seo";
import { useAuth } from "@/contexts/AuthContext";
import { RecurringPayment } from "@/components/commerce/RecurringPayment";
import { commerceMoney, getPurchase, type CommerceOrder } from "@/services/commerce";
import "@/styles/catalog.css";
import "@/styles/commerce.css";

export default function PurchaseStatusPage() {
  const { orderId = "" } = useParams(); const location = useLocation(); const { session } = useAuth();
  const [order, setOrder] = useState<CommerceOrder | null>(null); const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const prefix = location.pathname.startsWith("/tg/") ? "/tg" : "";
  const refresh = useCallback(async () => {
    if (!session) return;
    setBusy(true); setError("");
    try { setOrder(await getPurchase(orderId)); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось проверить оплату"); }
    finally { setBusy(false); }
  }, [orderId, session]);
  useEffect(() => { setOrder(null); void refresh(); }, [refresh]);
  useEffect(() => {
    if (!session || order?.fulfillment_status === "fulfilled" || order?.status === "refunded") return;
    let attempts = 0;
    const timer = window.setInterval(() => { if (++attempts <= 20) void refresh(); else window.clearInterval(timer); }, 5000);
    return () => window.clearInterval(timer);
  }, [session, order?.fulfillment_status, order?.status, refresh]);
  const paid = Boolean(order?.instructions_url);
  const closed = ["expired", "failed", "cancelled"].includes(order?.payment_state || "");
  const review = ["amount_mismatch", "refund_pending"].includes(order?.payment_state || "");
  return <div className="catalog-page purchase-status-page"><Seo title="Статус оплаты" description="Проверка подтверждённого сервером статуса оплаты VPN TEA." path={location.pathname} noindex />
    <section className="catalog-section catalog-intro"><h1>{paid ? "Оплата подтверждена." : order?.status === "refunded" ? "Платёж возвращён." : closed ? "Счёт закрыт." : review ? "Платёж проверяется." : "Проверяем оплату."}</h1>
      {!session ? <Link className="catalog-button" to={`/login?redirect=${encodeURIComponent(location.pathname)}`}>ВОЙТИ И ПРОВЕРИТЬ ЗАКАЗ</Link> : <div className="commerce-form">
        {order && <><p>Заказ {order.id} · {commerceMoney(order.quote.amount_minor / 100)}</p>
          {paid ? <><p>{order.fulfillment_status === "fulfilled" ? "VPN-доступ активирован." : "Платёж получен. Подготавливаем ваш VPN-доступ."}</p><Link className="catalog-button catalog-button-primary" to={`${prefix}${order.instructions_url}`}>ИНСТРУКЦИЯ ПО ПОДКЛЮЧЕНИЮ</Link><Link className="catalog-button" to="/dashboard/subscriptions">МОИ ПОДПИСКИ</Link></> : review ? <p>Сумма или возврат требуют проверки. Обратитесь в поддержку и укажите номер заказа.</p> : closed ? <p>Оплата не подтверждена. Если вы уже перевели деньги, проверьте статус позже или обратитесь в поддержку перед повторной оплатой.</p> : order.status !== "refunded" && <p>Проверяем подтверждение X-Hub. Возврат из банка сам по себе не подтверждает оплату. Статус обновится автоматически.</p>}
        </>}
        {error && <p className="catalog-notice" role="alert">{error}</p>}
        {paid && order?.kind === "vpn" && <RecurringPayment orderId={orderId} />}
        <button className="catalog-button" disabled={busy} onClick={refresh}>{busy ? "ПРОВЕРЯЕМ…" : "ПРОВЕРИТЬ СТАТУС"}</button>
        <Link className="catalog-text-link" to="/help">ПОДДЕРЖКА</Link>
      </div>}
    </section></div>;
}
