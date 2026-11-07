import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowRight, BookOpen, Check, ChevronRight, History, LifeBuoy, MonitorSmartphone, Server, Sparkles, Star } from "lucide-react";
import { StatusOrb } from "@/components/common/StatusOrb";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { BestValueBadge, bestValueSaving } from "@/components/common/BestValueBadge";
import { RenewalBanner } from "@/components/common/RenewalBanner";
import { standardByPeriod } from "@/config/pricing";
import { canConnect, getEffectiveStatus } from "@/lib/subscription";
import { Button } from "@/components/ui/button";
import { STANDARD_TARIFFS, STARS_PRICES, VIP_PLANS, formatPrice, formatStars, perMonth } from "@/config/pricing";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { cn } from "@/lib/utils";
import { telegram } from "@/telegram";
import { TgScreen } from "../TgLayout";
import { TgSubscriptionCard, useQrSheet } from "../TgParts";

const SHORTCUTS = [
  { to: "/tg/devices", label: "Мои устройства", hint: "Список и лимит подключений", icon: MonitorSmartphone, id: "devices" },
  { to: "/tg/servers", label: "VIP-серверы", hint: "Личные серверы и статус", icon: Server, id: "servers" },
  { to: "/tg/history", label: "История покупок", hint: "Оплаты в Telegram Stars", icon: History, id: "history" },
  { to: "/tg/support", label: "Поддержка", hint: "Ежедневно 10:00–22:00 МСК", icon: LifeBuoy, id: "support" },
  { to: "/tg/help", label: "База знаний", hint: "Инструкции и ответы", icon: BookOpen, id: "help" },
];

export function TgRowLink({ to, label, hint, icon: Icon, testId }: { to: string; label: string; hint?: string; icon: typeof Server; testId: string }) {
  return (
    <Link to={to} data-testid={testId} className="row-item active:bg-muted/60">
      <span className="icon-tile"><Icon className="size-5" strokeWidth={1.8} /></span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[15px] font-semibold">{label}</span>
        {hint && <span className="block truncate text-[12.5px] text-muted-foreground">{hint}</span>}
      </span>
      <ChevronRight className="size-5 shrink-0 text-muted-foreground" />
    </Link>
  );
}

export function TgHomeScreen() {
  const qr = useQrSheet();
  const navigate = useNavigate();
  const query = useServiceQuery(async (s) => {
    const [profile, subs] = await Promise.all([s.getProfile(), s.getSubscriptions()]);
    return { profile, subs };
  });
  const tgUser = telegram.user;

  return (
    <TgScreen title="Главная" testId="tg-home">
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
        {({ profile, subs }) => {
          const main = subs.find((x) => getEffectiveStatus(x) === "active") ?? subs.find(canConnect) ?? subs[0];
          return (
            <>
              <p data-testid="tg-user-name" className="-mt-1 text-sm text-muted-foreground">Здравствуйте, {tgUser?.first_name ?? profile.name}</p>
              <StatusOrb sub={main} to={main ? `/tg/subscriptions/${main.id}` : "/tg/buy"} ctaTo="/tg/buy" testId="tg-status-orb" className="py-4" />
              <RenewalBanner
                compact
                currency="stars"
                testId="tg-renewal-banner"
                subscriptions={subs}
                onRenew={(s, p) => {
                  telegram.haptic.impact("medium");
                  navigate(`/tg/checkout?tariff=${s.category === "vip" ? s.tariffId : standardByPeriod(p).id}&period=${p}&renew=${s.id}&start=1`);
                }}
              />
              {main && canConnect(main) && <TgSubscriptionCard sub={main} onQr={qr.open} />}
              <div className="grid gap-3">
                {SHORTCUTS.map((s) => <TgRowLink key={s.id} to={s.to} label={s.label} hint={s.hint} icon={s.icon} testId={`tg-shortcut-${s.id}`} />)}
              </div>
            </>
          );
        }}
      </DataBoundary>
      {qr.sheet}
    </TgScreen>
  );
}

export function TgBuyScreen() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [selected, setSelected] = useState<string>(params.get("focus") === "vip" ? "vip-personal" : "standard-3m");
  const std = STANDARD_TARIFFS.find((t) => t.id === selected);
  const go = () => navigate(`/tg/checkout?tariff=${selected}&period=${std ? std.periodMonths : 1}`);

  return (
    <TgScreen title="Тарифы" testId="tg-buy">
      <div data-testid="tg-stars-only-notice" className="flex gap-3 rounded-2xl bg-primary/[0.07] p-3.5 text-xs leading-relaxed text-muted-foreground">
        <Star className="size-4 shrink-0 text-warning" /> Внутри Telegram цифровые товары оплачиваются только через Telegram Stars. Другие способы оплаты доступны на сайте.
      </div>
      <h2 className="pt-1 font-display text-sm font-semibold">TEA PLUS</h2>
      <div role="radiogroup" className="grid gap-2">
        {STANDARD_TARIFFS.map((t) => (
          <button key={t.id} type="button" role="radio" aria-checked={selected === t.id} data-testid={`tg-buy-${t.id}`} onClick={() => setSelected(t.id)} className={cn("glass flex min-h-[64px] items-center gap-3 rounded-2xl p-3.5 text-left transition-colors", selected === t.id && "border-primary/60 ring-1 ring-primary/40")}>
            <span className={cn("grid size-5 shrink-0 place-items-center rounded-full border", selected === t.id ? "border-primary bg-primary text-primary-foreground" : "border-border")}>{selected === t.id && <Check className="size-3" strokeWidth={3} />}</span>
            <span className="min-w-0 flex-1">
              <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-semibold">{t.periodMonths} мес{t.recommended && <span className="rounded-full bg-primary/15 px-1.5 py-0.5 text-[9px] font-bold uppercase text-primary"><Sparkles className="mr-0.5 inline size-2.5" />Рекомендуем</span>}{t.bestValue && <BestValueBadge testId={`tg-buy-${t.id}-best-value`} className="px-1.5 text-[9px]" />}</span>
              <span className="block text-[11px] text-muted-foreground">≈ {formatPrice(perMonth(t))}/мес · до {t.devicesLimit} устройств</span>
              {t.bestValue && <span data-testid={`tg-buy-${t.id}-saving`} className="block text-[11px] font-semibold text-success">экономия {bestValueSaving(t, "stars")}</span>}
            </span>
            <span className="shrink-0 text-right">
              <span data-testid={`tg-buy-${t.id}-stars`} className="block font-display text-sm font-bold">{formatStars(STARS_PRICES[t.id])}</span>
              <span data-testid={`tg-buy-${t.id}-rub`} className="block text-[11px] text-muted-foreground">{formatPrice(t.price)}</span>
            </span>
          </button>
        ))}
      </div>
      <h2 className="pt-2 font-display text-sm font-semibold">VIP</h2>
      <div role="radiogroup" className="grid gap-2">
        {VIP_PLANS.map((p) => (
          <button key={p.id} type="button" role="radio" aria-checked={selected === p.tariffId} data-testid={`tg-buy-${p.tariffId}`} onClick={() => setSelected(p.tariffId)} className={cn("glass flex min-h-[64px] items-center gap-3 rounded-2xl p-3.5 text-left", selected === p.tariffId && "border-secondary/60 ring-1 ring-secondary/40")}>
            <span className={cn("grid size-5 shrink-0 place-items-center rounded-full border", selected === p.tariffId ? "border-secondary bg-secondary text-secondary-foreground" : "border-border")}>{selected === p.tariffId && <Check className="size-3" strokeWidth={3} />}</span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold">{p.name}</span>
              <span className="block truncate text-[11px] text-muted-foreground">{p.description}</span>
            </span>
            <span className="shrink-0 text-right">
              <span className="block font-display text-sm font-bold">{formatStars(STARS_PRICES[p.tariffId])}/мес</span>
              <span className="block text-[11px] text-muted-foreground">от {formatPrice(p.priceFrom)}/мес</span>
            </span>
          </button>
        ))}
      </div>
      <Button size="lg" className="w-full" data-testid="tg-buy-continue" onClick={go}>Продолжить <ArrowRight /></Button>
    </TgScreen>
  );
}
