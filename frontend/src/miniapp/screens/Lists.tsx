import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { BookOpen, ChevronRight, CreditCard, ExternalLink, History, LifeBuoy, MonitorSmartphone, RefreshCw, Send, Server, Star, Zap, type LucideIcon } from "lucide-react";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { EmptyState } from "@/components/common/EmptyState";
import { StatusIndicator } from "@/components/common/StatusIndicator";
import { CopyLinkField } from "@/components/common/CopyLinkField";
import { AutoRenewControl } from "@/components/dashboard/AutoRenew";
import { StandardSupport, SupportGateLoading, SupportPreviewSwitch, VipSupportBadge, useSupportTier } from "@/components/support/SupportGate";
import { NewTicketFlow, TicketList, TicketThread } from "@/components/support/VipSupport";
import { SupportHoursOverride, SupportHoursStatus } from "@/components/support/SupportHours";
import { useAuth } from "@/contexts/AuthContext";
import { AppsList } from "@/components/common/AppsList";
import { DemoLabel, UserAvatar } from "@/components/common/DemoLabel";
import { DemoModeSwitch } from "@/components/common/DemoBadge";
import { ThemePicker } from "@/components/common/ThemePicker";
import { TgRowLink } from "./HomeBuy";
import { ServerCard } from "@/components/dashboard/Cards";
import { canConnect, getEffectiveStatus } from "@/lib/subscription";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/input";
import { PAYMENT_METHODS } from "@/config/payments";
import { SITE_URL } from "@/config/brand";
import { formatPrice } from "@/config/pricing";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { toast } from "sonner";
import { cn, daysLeft, formatDate } from "@/lib/utils";
import { telegram } from "@/telegram";
import type { PaymentMethod } from "@/types";
import { TgScreen } from "../TgLayout";
import { TgSubscriptionCard, renewUrl, useQrSheet } from "../TgParts";

export function TgSubscriptionsScreen() {
  const qr = useQrSheet();
  const query = useServiceQuery((s) => s.getSubscriptions());
  return (
    <TgScreen title="Мои подписки" testId="tg-subscriptions">
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={3} />}>
        {(subs) => <div className="space-y-3">{subs.map((s) => <TgSubscriptionCard key={s.id} sub={s} onQr={qr.open} />)}</div>}
      </DataBoundary>
      {qr.sheet}
    </TgScreen>
  );
}

export function TgSubscriptionDetailScreen() {
  const { id = "" } = useParams();
  const query = useServiceQuery(async (s) => {
    const [sub, link] = await Promise.all([s.getSubscription(id), s.getSubscriptionLink(id)]);
    return { sub, link };
  }, [id]);
  return (
    <TgScreen title="Подписка" back="/tg/subscriptions" testId="tg-subscription-detail">
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
        {({ sub, link }) => (
          <>
            <div className="glass rounded-3xl p-4">
              <div className="flex flex-wrap gap-2"><StatusIndicator status={getEffectiveStatus(sub)} testId="tg-detail-status" /><DemoLabel /></div>
              <p className="mt-3 text-base font-semibold">{sub.tariffName}</p>
              <p className="mt-1 text-sm text-muted-foreground">{!sub.expiresAt ? "после активации" : getEffectiveStatus(sub) === "expired" ? `Закончилась ${new Date(sub.expiresAt).toLocaleDateString("ru-RU")}` : `до ${formatDate(sub.expiresAt)} · ${daysLeft(sub.expiresAt)} дн.`} · устройства {sub.devicesUsed} из {sub.devicesLimit}</p>
            </div>
            <CopyLinkField value={link.url} testId="tg-detail-link" />
            <AutoRenewControl key={`${sub.id}-${sub.status}`} sub={sub} />
            {canConnect(sub) ? (
              <>
                <div className="mx-auto w-fit rounded-3xl bg-white p-3"><QRCodeSVG data-testid="tg-detail-qr" value={link.qrValue} size={150} fgColor="#0a0f1e" /></div>
                <AppsList link={link} />
              </>
            ) : (
              <p className="rounded-2xl bg-muted/50 p-4 text-sm text-muted-foreground">Подключение недоступно — подписка {getEffectiveStatus(sub) === "expired" ? "истекла" : "ожидает активации"}.</p>
            )}
            <Button asChild size="lg" className="w-full" data-testid="tg-detail-renew"><Link to={renewUrl(sub)}><RefreshCw /> {getEffectiveStatus(sub) === "expired" ? "Возобновить" : "Продлить"}</Link></Button>
          </>
        )}
      </DataBoundary>
    </TgScreen>
  );
}

export function TgServersScreen() {
  const query = useServiceQuery((s) => s.getVipServers());
  return (
    <TgScreen title="VIP-серверы" back="/tg" testId="tg-servers">
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={1} />}>
        {(servers) => servers.length ? <div className="space-y-3 [&_button]:min-h-[48px]">{servers.map((s) => <ServerCard key={s.id} server={s} />)}</div> : <EmptyState icon={Server} title="Личного сервера пока нет" />}
      </DataBoundary>
      <Button asChild size="lg" className="w-full" data-testid="tg-order-vip"><Link to="/tg/buy?focus=vip"><Server /> Заказать VIP-сервер</Link></Button>
    </TgScreen>
  );
}

const METHOD_ICONS: Record<PaymentMethod, LucideIcon> = { card_mir: CreditCard, sbp: Zap, telegram_stars: Star };

export function TgHistoryScreen() {
  const query = useServiceQuery((s) => s.getTransactions());
  return (
    <TgScreen title="История покупок" testId="tg-history">
      <DataBoundary query={query} skeleton={<LoadingSkeleton variant="list" count={4} />}>
        {(payments) => (
          <ul className="space-y-2">
            {payments.map((p) => {
              const Icon = METHOD_ICONS[p.method];
              return (
                <li key={p.id} data-testid={`tg-payment-${p.id}`} className="glass flex items-center gap-3 rounded-2xl p-3.5">
                  <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary"><Icon className="size-4" /></span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold">{p.description}</span>
                    <span className="block text-[11px] text-muted-foreground">{formatDate(p.createdAt)} · {PAYMENT_METHODS.find((m) => m.id === p.method)?.title}</span>
                  </span>
                  <span className="flex shrink-0 flex-col items-end gap-1">
                    <span className="text-sm font-bold">{p.currency === "XTR" ? `${p.amount} ⭐` : formatPrice(p.amount)}</span>
                    <StatusIndicator status={p.status} label={p.status === "pending" ? "В обработке" : undefined} testId={`tg-payment-status-${p.id}`} />
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </DataBoundary>
    </TgScreen>
  );
}

function TgSupportGate({ children }: { children: ReactNode }) {
  const { loading, tier, setPreview, demoMode } = useSupportTier();
  const { session } = useAuth();
  return (
    <>
      {demoMode && tier && <SupportPreviewSwitch tier={tier} onChange={setPreview} testId="tg-support-preview" />}
      <SupportHoursOverride testId="tg-support-hours-override" />
      <SupportHoursStatus testId="tg-support-hours-status" />
      {loading ? (
        <SupportGateLoading />
      ) : tier === "vip" ? (
        <>
          <VipSupportBadge />
          {children}
        </>
      ) : (
        <StandardSupport
          mode="tg"
          userRef={session?.user.id}
          vipCta={
            <Button asChild size="lg" variant="secondary" className="w-full" data-testid="tg-support-vip-cta">
              <Link to="/tg/checkout?tariff=vip-personal&period=1">Купить VIP тариф</Link>
            </Button>
          }
        />
      )}
    </>
  );
}

export function TgSupportScreen() {
  return (
    <TgScreen title="Поддержка" back="/tg" testId="tg-support">
      <TgSupportGate>
        <TgVipSupport />
      </TgSupportGate>
    </TgScreen>
  );
}

function TgVipSupport() {
  const navigate = useNavigate();
  const query = useServiceQuery((s) => s.getSupportTickets());
  return (
    <>
      <NewTicketFlow compact kbHref="/tg/help" onCreated={(t) => { telegram.haptic.notification("success"); navigate(`/tg/support/${t.id}`); }} />
      <p className="px-1 text-xs font-bold uppercase tracking-wider text-muted-foreground">Мои обращения</p>
      <DataBoundary query={query} skeleton={<LoadingSkeleton variant="list" count={2} />}>
        {(tickets) => <TicketList tickets={tickets} hrefFor={(id) => `/tg/support/${id}`} testIdPrefix="tg-ticket" />}
      </DataBoundary>
    </>
  );
}

export function TgSupportThreadScreen() {
  const { id = "" } = useParams();
  return (
    <TgScreen title="Обращение" back="/tg/support" testId="tg-support-thread">
      <TgSupportGate>
        <TgVipThread id={id} />
      </TgSupportGate>
    </TgScreen>
  );
}

function TgVipThread({ id }: { id: string }) {
  const { service } = useDemoMode();
  const query = useServiceQuery((s) => s.getSupportTicket(id), [id]);
  return (
    <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
      {(t) => (
        <TicketThread
          compact
          ticket={t}
          onSend={async (text) => { await service.sendSupportMessage(id, text); query.refresh(); }}
          onRate={async (input) => { await service.rateTicket(id, input); query.refresh(); }}
          onReopen={async () => { await service.reopenTicket(id); query.refresh(); }}
        />
      )}
    </DataBoundary>
  );
}

export function TgProfileScreen() {
  const query = useServiceQuery(async (s) => {
    const [profile, subs] = await Promise.all([s.getProfile(), s.getSubscriptions()]);
    return { profile, subs };
  });
  const tgUser = telegram.user;
  const openSite = (e: React.MouseEvent) => {
    if (!telegram.isInTelegram()) return;
    e.preventDefault();
    telegram.openLink(`${SITE_URL}/dashboard`);
  };

  return (
    <TgScreen title="Профиль" testId="tg-profile">
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
        {({ profile, subs }) => {
          const active = subs.filter(canConnect);
          return (
            <div className="glass flex items-center gap-4 rounded-3xl p-4">
              <UserAvatar name={tgUser?.first_name ?? profile.name} className="size-14 text-base" />
              <div className="min-w-0">
                <p data-testid="tg-profile-name" className="truncate font-display text-base font-bold">{tgUser?.first_name ?? profile.name}</p>
                <p data-testid="tg-profile-username" className="text-xs text-muted-foreground">{tgUser?.username ? `@${tgUser.username}` : profile.telegramUsername}</p>
                <p data-testid="tg-profile-summary" className="mt-1 text-xs">Активных подписок: <b>{active.length}</b> из {subs.length}</p>
              </div>
            </div>
          );
        }}
      </DataBoundary>
      <p className="section-label pt-2">Тема оформления</p>
      <div className="rounded-[22px] bg-card p-4">
        <ThemePicker testId="tg-theme-picker" />
        {telegram.isInTelegram() && <p className="mt-3 text-[11px] text-muted-foreground">«Как в системе» берёт тему Telegram.</p>}
      </div>
      <p className="section-label pt-2">Приложение</p>
      <div className="grid gap-3">
        <TgRowLink to="/tg/history" label="История покупок" hint="Оплаты в Telegram Stars" icon={History} testId="tg-profile-history-link" />
        <TgRowLink to="/tg/devices" label="Мои устройства" hint="Список и лимит подключений" icon={MonitorSmartphone} testId="tg-profile-devices-row" />
        <TgRowLink to="/tg/servers" label="VIP-серверы" hint="Личные серверы" icon={Server} testId="tg-profile-servers-row" />
        <TgRowLink to="/tg/support" label="Поддержка" hint="Ежедневно 10:00–22:00 МСК" icon={LifeBuoy} testId="tg-profile-support-row" />
        <TgRowLink to="/tg/help" label="База знаний" hint="Инструкции и ответы" icon={BookOpen} testId="tg-profile-help-row" />
      </div>
      <div className="rounded-[22px] bg-card p-4">
        <DemoModeSwitch testId="tg-demo-switch" />
      </div>
      <div className="grid gap-2">
        <Button asChild size="lg" variant="secondary" data-testid="tg-profile-dashboard-link"><a href="/dashboard" onClick={openSite}><ExternalLink /> Личный кабинет на сайте</a></Button>
        <Button asChild size="lg" variant="secondary" data-testid="tg-profile-support-link"><Link to="/tg/support"><LifeBuoy /> Поддержка</Link></Button>
        <Button asChild size="lg" variant="ghost" data-testid="tg-profile-servers-link"><Link to="/tg/servers"><Server /> VIP-серверы</Link></Button>
      </div>
    </TgScreen>
  );
}
