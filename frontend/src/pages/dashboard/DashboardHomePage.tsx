import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, Copy, LifeBuoy, MonitorSmartphone, PlugZap, QrCode, RefreshCw, Server } from "lucide-react";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { QRCodeModal } from "@/components/common/QRCodeModal";
import { StatusIndicator } from "@/components/common/StatusIndicator";
import { DemoLabel, UserAvatar } from "@/components/common/DemoLabel";
import { EmptyState } from "@/components/common/EmptyState";
import { PageHeader, StatTile } from "@/components/dashboard/PageHeader";
import { SubscriptionCard } from "@/components/dashboard/SubscriptionCard";
import { canConnect, getEffectiveStatus } from "@/lib/subscription";
import { StatusOrb } from "@/components/common/StatusOrb";
import { RenewDialog } from "@/components/dashboard/RenewDialog";
import { Button } from "@/components/ui/button";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { copyToClipboard } from "@/lib/clipboard";
import { daysLeft, formatDate } from "@/lib/utils";
import { formatPrice, standardByPeriod } from "@/config/pricing";
import { RenewalBanner } from "@/components/common/RenewalBanner";
import type { Subscription } from "@/types";

export default function DashboardHomePage() {
  const navigate = useNavigate();
  const [qr, setQr] = useState<Subscription | null>(null);
  const [renew, setRenew] = useState<Subscription | null>(null);
  const query = useServiceQuery(async (s) => {
    const [profile, subscriptions, usage, servers, payments] = await Promise.all([s.getProfile(), s.getSubscriptions(), s.getDeviceUsage(), s.getVipServers(), s.getTransactions()]);
    return { profile, subscriptions, usage, servers, payments };
  });

  return (
    <>
      <PageHeader path="/dashboard" title="Главная" />
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={3} />}>
        {({ profile, subscriptions, usage, servers, payments }) => {
          const main = subscriptions.find((x) => getEffectiveStatus(x) === "active") ?? subscriptions.find(canConnect);
          const actions = [
            { id: "connect", label: "Подключить", icon: PlugZap, to: main ? `/dashboard/subscriptions/${main.id}#connect` : "/connect" },
            { id: "devices", label: "Устройства", icon: MonitorSmartphone, to: "/dashboard/devices" },
            { id: "servers", label: "VIP-сервер", icon: Server, to: "/dashboard/servers" },
            { id: "support", label: "Поддержка", icon: LifeBuoy, to: "/dashboard/support" },
          ];
          return (
            <div className="space-y-6">
              <RenewalBanner
                subscriptions={subscriptions}
                onRenew={(s, p) => navigate(`/checkout?tariff=${s.category === "vip" ? s.tariffId : standardByPeriod(p).id}&period=${p}&renew=${s.id}`)}
              />
              <div data-testid="dashboard-greeting" className="flex items-center gap-4">
                <UserAvatar name={profile.name} className="size-14 text-base" />
                <div className="min-w-0">
                  <p className="text-sm text-muted-foreground">Здравствуйте,</p>
                  <p data-testid="dashboard-user-name" className="truncate font-display text-xl font-bold sm:text-2xl">{profile.name}</p>
                  <p className="text-xs text-muted-foreground">{profile.telegramUsername} · {profile.email}</p>
                </div>
              </div>

              <div data-testid="dashboard-status-card" className="grid place-items-center rounded-[24px] bg-card px-6 py-9">
                <StatusOrb sub={main ?? subscriptions[0]} to={main ?? subscriptions[0] ? `/dashboard/subscriptions/${(main ?? subscriptions[0]).id}` : "/tariffs"} testId="dashboard-status-orb" />
              </div>

              {main ? (
                <div className="grid grid-cols-1 gap-6 xl:grid-cols-[1.4fr_1fr] [&>*]:min-w-0">
                  <SubscriptionCard hero subscription={main} onShowQr={setQr} onRenew={setRenew} />
                  <div className="grid grid-cols-2 gap-3">
                    <StatTile testId="stat-type" label="Тип подписки" value={main.category === "vip" ? "VIP" : "TEA PLUS"} />
                    <StatTile testId="stat-connection" label="Статус подключения" value={<StatusIndicator status={getEffectiveStatus(main)} label="Доступно" />} hint="Ссылка активна" />
                    <StatTile testId="stat-time-left" label="Осталось" value={`${daysLeft(main.expiresAt)} дн.`} hint={`до ${formatDate(main.expiresAt)}`} />
                    <StatTile testId="stat-end-date" label="Дата окончания" value={formatDate(main.expiresAt)} />
                    <StatTile testId="stat-devices" label="Устройства" value={`${usage.used} из ${usage.limit}`} hint="разрешено по подпискам" />
                    <StatTile testId="stat-servers" label="Доступно серверов" value={main.serversAvailable} hint="локаций в подписке" />
                  </div>
                </div>
              ) : (
                <EmptyState title="Нет активной подписки" description="Оформите подписку, чтобы получить ссылку для подключения." action={<Button asChild><Link to="/tariffs">Выбрать тариф</Link></Button>} />
              )}

              <div data-testid="quick-actions" className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
                {actions.map((a) => (
                  <Link key={a.id} to={a.to} data-testid={`quick-action-${a.id}`} className="glass card-hover flex flex-col gap-3 rounded-2xl p-4">
                    <a.icon className="size-5 text-primary" /><span className="text-sm font-semibold">{a.label}</span>
                  </Link>
                ))}
                <button type="button" disabled={!main} data-testid="quick-action-qr" onClick={() => main && setQr(main)} className="glass card-hover flex flex-col gap-3 rounded-2xl p-4 text-left disabled:opacity-50">
                  <QrCode className="size-5 text-primary" /><span className="text-sm font-semibold">QR-код</span>
                </button>
                <button type="button" disabled={!main} data-testid="quick-action-copy" onClick={() => main && copyToClipboard(main.subscriptionUrl)} className="glass card-hover flex flex-col gap-3 rounded-2xl p-4 text-left disabled:opacity-50">
                  <Copy className="size-5 text-primary" /><span className="text-sm font-semibold">Скопировать ссылку</span>
                </button>
              </div>

              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 [&>*]:min-w-0">
                <div className="glass rounded-3xl p-5 sm:p-6">
                  <div className="flex items-center justify-between"><h2 className="font-display text-sm font-semibold">Подписки</h2><Link to="/dashboard/subscriptions" className="text-xs font-semibold text-primary hover:underline">Все</Link></div>
                  <ul className="mt-4 space-y-2">
                    {subscriptions.map((x) => (
                      <li key={x.id} className="flex items-center justify-between gap-3 rounded-xl bg-muted/30 px-3.5 py-2.5 text-sm">
                        <span className="min-w-0 truncate font-medium">{x.tariffName}</span><StatusIndicator status={getEffectiveStatus(x)} testId={`home-sub-status-${x.id}`} />
                      </li>
                    ))}
                  </ul>
                </div>
                <div className="glass rounded-3xl p-5 sm:p-6">
                  <div className="flex items-center justify-between"><h2 className="font-display text-sm font-semibold">Последние платежи <DemoLabel className="ml-1" /></h2><Link to="/dashboard/payments" className="text-xs font-semibold text-primary hover:underline">Все</Link></div>
                  <ul className="mt-4 space-y-2">
                    {payments.slice(0, 4).map((p) => (
                      <li key={p.id} className="flex items-center justify-between gap-3 rounded-xl bg-muted/30 px-3.5 py-2.5 text-sm">
                        <span className="min-w-0 truncate">{p.description}</span>
                        <span className="flex shrink-0 items-center gap-2 font-semibold">{p.currency === "XTR" ? `${p.amount} ⭐` : formatPrice(p.amount)}</span>
                      </li>
                    ))}
                  </ul>
                  {servers[0] && (
                    <Link to="/dashboard/servers" className="mt-4 flex items-center justify-between rounded-xl border border-secondary/30 bg-secondary/[0.06] px-3.5 py-3 text-sm">
                      <span><span className="font-semibold">VIP-сервер:</span> {servers[0].country} · {servers[0].ip}</span><ArrowRight className="size-4 text-secondary" />
                    </Link>
                  )}
                </div>
              </div>
              <Button variant="ghost" size="sm" onClick={() => main && setRenew(main)} disabled={!main} data-testid="home-renew-button"><RefreshCw /> Продлить основную подписку</Button>
            </div>
          );
        }}
      </DataBoundary>
      <QRCodeModal open={!!qr} onOpenChange={(o) => !o && setQr(null)} value={qr?.subscriptionUrl ?? ""} />
      <RenewDialog subscription={renew} onOpenChange={(o) => !o && setRenew(null)} />
    </>
  );
}
