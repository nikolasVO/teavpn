import { useEffect, useState } from "react";
import { useLocation, useParams } from "react-router-dom";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { QRCodeSVG } from "qrcode.react";
import { ArrowLeft, RefreshCw } from "lucide-react";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { QRCodeModal } from "@/components/common/QRCodeModal";
import { CopyLinkField } from "@/components/common/CopyLinkField";
import { AutoRenewControl } from "@/components/dashboard/AutoRenew";
import { AppsList } from "@/components/common/AppsList";
import { DemoLabel } from "@/components/common/DemoLabel";
import { StatusIndicator } from "@/components/common/StatusIndicator";
import { PageHeader, StatTile } from "@/components/dashboard/PageHeader";
import { SubscriptionCard } from "@/components/dashboard/SubscriptionCard";
import { canConnect, getEffectiveStatus } from "@/lib/subscription";
import { RenewDialog } from "@/components/dashboard/RenewDialog";
import { Button } from "@/components/ui/button";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { daysLeft, formatDate } from "@/lib/utils";
import type { Subscription } from "@/types";

export function SubscriptionsPage() {
  const [qr, setQr] = useState<Subscription | null>(null);
  const [renew, setRenew] = useState<Subscription | null>(null);
  const query = useServiceQuery((s) => s.getSubscriptions());
  return (
    <>
      <PageHeader path="/dashboard/subscriptions" title="Мои подписки" description="Ваши VPN-профили и подтверждённое сервером состояние доступа." actions={<Button asChild size="sm" data-testid="subscriptions-new-button"><Link to="/tariffs">Новая подписка</Link></Button>} />
      <p className="mb-5"><Link className="text-primary underline" to="/shop#orders">Покупки и автоплатежи — подключить или отменить автопродление</Link></p>
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={3} />}>
        {(subs) => (
          <div data-testid="subscriptions-list" className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            {subs.map((s) => <SubscriptionCard key={s.id} subscription={s} onShowQr={setQr} onRenew={setRenew} />)}
          </div>
        )}
      </DataBoundary>
      <QRCodeModal open={!!qr} onOpenChange={(o) => !o && setQr(null)} value={qr?.subscriptionUrl ?? ""} />
      <RenewDialog subscription={renew} onOpenChange={(o) => !o && setRenew(null)} />
    </>
  );
}

export function SubscriptionDetailPage() {
  const { id = "" } = useParams();
  const { hash } = useLocation();
  const [qrOpen, setQrOpen] = useState(false);
  const [renew, setRenew] = useState<Subscription | null>(null);
  const query = useServiceQuery(async (s) => {
    const [sub, link] = await Promise.all([s.getSubscription(id), s.getSubscriptionLink(id)]);
    return { sub, link };
  }, [id]);

  useEffect(() => {
    if (query.status === "success" && hash === "#connect") document.getElementById("connect")?.scrollIntoView({ behavior: "smooth" });
  }, [query.status, hash]);

  return (
    <>
      <Link to="/dashboard/subscriptions" data-testid="subscription-detail-back" className="mb-5 inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-primary"><ArrowLeft className="size-4" /> Все подписки</Link>
      <PageHeader path={`/dashboard/subscriptions/${id}`} title="Подробнее о подписке" />
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
        {({ sub, link }) => {
          const enabled = canConnect(sub);
          return (
            <div data-testid="subscription-detail" className="space-y-6">
              <div className="glass ring-highlight rounded-3xl p-5 sm:p-7">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusIndicator status={getEffectiveStatus(sub)} testId="detail-status" /><DemoLabel />
                </div>
                <h2 data-testid="detail-tariff" className="mt-4 text-xl font-semibold sm:text-2xl">{sub.tariffName}</h2>
                <div className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
                  <StatTile testId="detail-period" label="Период" value={sub.startedAt ? formatDate(sub.startedAt) : "—"} hint={sub.lifetime ? "Бессрочный доступ" : sub.expiresAt ? `до ${formatDate(sub.expiresAt)}` : "Срок не указан"} />
                  <StatTile testId="detail-left" label={getEffectiveStatus(sub) === "expired" ? "Закончилась" : "Осталось"} value={!sub.expiresAt ? "—" : getEffectiveStatus(sub) === "expired" ? new Date(sub.expiresAt).toLocaleDateString("ru-RU") : `${daysLeft(sub.expiresAt)} дн.`} />
                  <StatTile testId="detail-devices" label="Устройства" value={`${sub.devicesUsed} из ${sub.devicesLimit}`} />
                  <StatTile testId="detail-servers" label="Серверы" value={sub.serversAvailable} />
                </div>
                <div className="mt-5" />
                <AutoRenewControl key={`${sub.id}-${sub.status}`} sub={sub} />
                <Button className="mt-5" variant="secondary" data-testid="detail-renew-button" onClick={() => setRenew(sub)}><RefreshCw /> Продлить</Button>
              </div>

              <div id="connect" className="grid scroll-mt-24 grid-cols-1 gap-6 lg:grid-cols-[1fr_320px] [&>*]:min-w-0">
                <div className="glass rounded-3xl p-5 sm:p-7">
                  <div className="mb-3 flex items-center gap-2 font-display text-sm font-semibold">Ссылка подписки <DemoLabel /></div>
                  <CopyLinkField value={link.url} testId="detail-link" />
                  <h3 className="mb-3 mt-7 font-display text-sm font-semibold">Подключить в приложении</h3>
                  {enabled ? <AppsList link={link} /> : <p data-testid="detail-connect-disabled" className="rounded-xl bg-muted/50 p-4 text-sm text-muted-foreground">Подключение недоступно: подписка {getEffectiveStatus(sub) === "expired" ? "истекла — продлите её" : "ожидает активации"}.</p>}
                </div>
                <div className="glass flex flex-col items-center rounded-3xl p-6 text-center">
                  <div className={`relative rounded-3xl bg-white p-4 ${enabled ? "" : "opacity-30 blur-[2px]"}`}>
                    <QRCodeSVG data-testid="detail-qr" value={link.qrValue} size={168} fgColor="#0a0f1e" />
                  </div>
                  <Button variant="outline" size="sm" className="mt-4" disabled={!enabled} data-testid="detail-qr-button" onClick={() => setQrOpen(true)}>Открыть QR-код</Button>
                  <p className="mt-3 text-xs text-muted-foreground">Персональный QR-код предназначен только для вашего подключения.</p>
                </div>
              </div>
            </div>
          );
        }}
      </DataBoundary>
      {query.status === "success" && <QRCodeModal open={qrOpen} onOpenChange={setQrOpen} value={query.data.link.qrValue} />}
      <RenewDialog subscription={renew} onOpenChange={(o) => !o && setRenew(null)} />
    </>
  );
}
