import { useState } from "react";
import { toast } from "sonner";
import { ArrowRight, Copy, QrCode, Router, CircleHelp, Smartphone, CalendarDays, Layers, RefreshCw } from "lucide-react";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { useAuth } from "@/contexts/AuthContext";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { DataBoundary } from "@/components/common/DataBoundary";
import { QRCodeModal } from "@/components/common/QRCodeModal";
import { RenewDialog } from "@/components/dashboard/RenewDialog";
import { formatDate, daysLeft } from "@/lib/utils";
import { canConnect, getEffectiveStatus } from "@/lib/subscription";
import { subscriptionName } from "@/config/subscriptionPresentation";
import { copyToClipboard } from "@/lib/clipboard";
import type { Subscription } from "@/types";

export default function DashboardHomePage() {
  const { session } = useAuth(); const { service } = useDemoMode();
  const [qr, setQr] = useState(""); const [busy, setBusy] = useState(false); const [renew, setRenew] = useState<Subscription | null>(null);
  const query = useServiceQuery(async s => { const [profile, subscriptions, usage] = await Promise.all([s.getProfile(), s.getSubscriptions(), s.getDeviceUsage()]); return { profile, subscriptions, usage }; });
  const getLink = async (sub: Subscription, showQr: boolean) => {
    setBusy(true);
    try { const link = await service.getSubscriptionLink(sub.id); if (showQr) setQr(link.qrValue); else { if (await copyToClipboard(link.url)) toast.success("Ссылка подключения скопирована"); else toast.error("Не удалось скопировать ссылку. Откройте профиль или QR-код."); } }
    catch (error) { toast.error(error instanceof Error ? error.message : "Ссылка пока недоступна"); }
    finally { setBusy(false); }
  };
  return <><div className="account-page-heading"><div><span className="terminal-kicker">[ TEA / Мой VPN ]</span><h1 className="dashboard-heading">Мой VPN</h1></div><pre className="account-ascii" aria-hidden="true">{" ) )\n[___]ᵔ\n ---"}</pre></div>
    <DataBoundary query={query} skeleton={<div className="terminal-loading" role="status">Загружаем ваш аккаунт…</div>}>{({ profile, subscriptions, usage }) => {
      const main = subscriptions.find(canConnect) ?? subscriptions[0]; const active = Boolean(main && canConnect(main));
      const status = main ? getEffectiveStatus(main) : null; const pending = status === "pending"; const expired = status === "expired";
      return <div className="dashboard-overview">
        <div className="dashboard-account-name"><strong data-testid="dashboard-user-name">{profile.name}</strong><span className="terminal-muted">{profile.email || profile.telegramUsername || "Ваш личный кабинет"}</span></div>
        <div className="dashboard-status-grid"><section className="terminal-panel dashboard-access">
          <span className={`account-access-state${active ? " is-active" : ""}`}>{active ? "Подписка активна" : pending ? "Ожидает активации" : expired ? "Срок подписки закончился" : "Пока нет подписки"}</span>
          <div className="dashboard-access-title"><h2>{active ? "Подключите устройство" : pending ? "Готовим ваш доступ" : expired ? "Вернём ваш VPN" : "Начните с подписки"}</h2></div>
          <p>{active ? "Добавьте VPN в приложение на телефоне или компьютере. Мы покажем каждый шаг." : pending ? "Проверьте статус заказа. После активации здесь появятся настройки подключения." : expired ? "Откройте свою подписку или обратитесь в поддержку для продления." : "Выберите VPN для телефона и компьютера. После оплаты поможем с настройкой."}</p>
          <div className="terminal-actions"><Link className="terminal-button" data-testid="account-primary-action" to={active && main ? `/dashboard/subscriptions/${main.id}#connect` : pending ? "/shop#orders" : expired && main ? `/dashboard/subscriptions/${main.id}` : "/tariffs"}>{active ? "Настроить VPN" : pending ? "Проверить заказ" : expired ? "Открыть подписку" : "Подключить VPN"}<ArrowRight size={19} aria-hidden="true" /></Link>{main && <Link className="terminal-button terminal-button--secondary" to={`/dashboard/subscriptions/${main.id}`}>Моя подписка</Link>}</div>
          {active && <small>VPN включается в приложении на устройстве. Активная подписка означает, что доступ оплачен.</small>}
          <details className="account-technical-details"><summary>Данные подписки <span aria-hidden="true">[ + ]</span></summary><div className="dashboard-terminal-log"><span>&gt; АККАУНТ: <b>{profile.name}</b></span><span>&gt; ТАРИФ: <b>{main ? main.tariffName : "Не выбран"}</b></span><span>&gt; ДОСТУП: <b>{status ? ({ active: "АКТИВЕН", expiring: "СКОРО ИСТЕКАЕТ", expired: "ИСТЁК", pending: "ОЖИДАЕТ АКТИВАЦИИ" }[status]) : "НЕ ПОДКЛЮЧЁН"}</b></span><span>&gt; СРОК: <b>{main?.lifetime ? "Бессрочный доступ" : main?.expiresAt ? formatDate(main.expiresAt) : "Не указан"}</b></span>{session?.isDemo && <span>[ Демонстрационные данные ]</span>}</div></details>
        </section><section className="dashboard-metrics" aria-label="Ваша подписка"><div><span><CalendarDays size={16} aria-hidden="true" /> Срок доступа</span><strong>{main?.lifetime ? "∞" : main?.expiresAt ? Math.max(0, daysLeft(main.expiresAt)) : "—"}{main?.expiresAt && !main.lifetime && <em> дней</em>}</strong><small>{main?.lifetime ? "Бессрочный доступ" : main?.expiresAt ? `До ${formatDate(main.expiresAt)}` : "Появится после активации"}</small></div><div><span><Smartphone size={16} aria-hidden="true" /> Устройства</span><strong>{usage.used}<em> / {usage.limit}</em></strong><Link to="/dashboard/devices">Управлять устройствами →</Link></div><div><span><Layers size={16} aria-hidden="true" /> VPN-профили</span><strong>{subscriptions.length}</strong><Link to="/dashboard/subscriptions">Все подписки →</Link><small>{main ? subscriptionName(main.category) : "Выберите подходящий доступ"}</small></div></section></div>
        <section className="dashboard-quick-links" aria-label="Быстрые действия"><button type="button" disabled={!active || busy} onClick={() => main && getLink(main, false)} data-testid="quick-action-copy"><Copy size={20} aria-hidden="true" /><span>Скопировать ссылку<small>Для подключения в приложении</small></span><span aria-hidden="true">›</span></button><button type="button" disabled={!active || busy} onClick={() => main && getLink(main, true)} data-testid="quick-action-qr"><QrCode size={20} aria-hidden="true" /><span>Открыть QR-код<small>Для подключения другого устройства</small></span><span aria-hidden="true">›</span></button><Link to="/dashboard/routers"><Router size={20} aria-hidden="true" /><span>Мои роутеры<small>Домашняя сеть и настройки</small></span><span aria-hidden="true">›</span></Link><Link to="/help"><CircleHelp size={20} aria-hidden="true" /><span>Помощь с подключением<small>Пошаговые инструкции</small></span><span aria-hidden="true">›</span></Link></section>
        {main && !main.lifetime && <div className="account-renew-row"><div><h2>Подписка и оплата</h2><p>Продление доступа, история покупок и управление автоплатежами.</p></div><div className="terminal-actions"><button type="button" className="terminal-button terminal-button--secondary" onClick={() => setRenew(main)}><RefreshCw size={17} aria-hidden="true" /> Продлить</button><Link className="terminal-link" to="/shop#orders">Покупки и автоплатежи →</Link></div></div>}
        <section className="terminal-panel dashboard-router-callout"><div><span className="terminal-kicker">[ TEA / Для дома ]</span><h2>VPN для всей домашней сети</h2><p>Выберите готовый роутер TeaVPN или откройте уже привязанные устройства.</p></div><Link to="/routers" className="terminal-button terminal-button--secondary">Выбрать роутер <ArrowRight size={18} aria-hidden="true" /></Link></section>
      </div>;
    }}</DataBoundary><QRCodeModal open={!!qr} onOpenChange={open => !open && setQr("")} value={qr} isDemo={!!session?.isDemo} /><RenewDialog subscription={renew} onOpenChange={open => !open && setRenew(null)} /></>;
}
