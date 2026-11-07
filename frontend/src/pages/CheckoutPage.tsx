import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { AlertTriangle, ArrowLeft, Clock3, Info, Loader2, Lock, RefreshCw, RotateCw, ShieldCheck } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { SectionHeading } from "@/components/common/SectionHeading";
import { PaymentMethodCard } from "@/components/common/PaymentMethodCard";
import { PeriodSwitch } from "@/components/common/PeriodSwitch";
import { ServiceUnavailable } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import { Button } from "@/components/ui/button";
import { PAYMENT_METHODS } from "@/config/payments";
import { LEGACY_TARIFF_IDS, VIP_LOCATIONS, VIP_OPTIONS, applyResumeDiscount, formatPrice, getTariffById, orderAmount, standardByPeriod } from "@/config/pricing";
import { ResumeBadge } from "@/components/common/ResumeOffer";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { isNotConnected } from "@/services";
import type { PaymentMethod, PaymentStatus, StandardPeriod } from "@/types";
import { cn } from "@/lib/utils";

type Phase = "review" | "processing" | "failed" | "pending" | "unavailable" | "error";

const OUTCOMES: { id: PaymentStatus; label: string }[] = [
  { id: "success", label: "Успешно" },
  { id: "failed", label: "Ошибка" },
  { id: "pending", label: "Ожидание" },
];

const toPeriod = (n: number): StandardPeriod => (n === 3 || n === 12 ? n : 1);

function OutcomeSwitch({ value, onChange }: { value: PaymentStatus; onChange: (v: PaymentStatus) => void }) {
  return (
    <div className="rounded-2xl border border-dashed border-warning/40 bg-warning/[0.06] p-4">
      <p className="mb-3 text-xs font-bold uppercase tracking-wider text-warning">Демо-результат оплаты</p>
      <div role="radiogroup" className="grid grid-cols-3 gap-1.5">
        {OUTCOMES.map((o) => (
          <button
            key={o.id}
            type="button"
            role="radio"
            aria-checked={value === o.id}
            data-testid={`checkout-outcome-${o.id}`}
            onClick={() => onChange(o.id)}
            className={cn("h-9 rounded-lg text-xs font-semibold transition-colors", value === o.id ? "bg-warning text-black" : "bg-background/50 text-muted-foreground hover:text-foreground")}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function ResultCard({ tone, icon: Icon, title, text, children, testId }: { tone: "danger" | "info"; icon: typeof Clock3; title: string; text: string; children: React.ReactNode; testId: string }) {
  return (
    <div data-testid={testId} className="glass rounded-3xl p-6 text-center sm:p-8">
      <span className={cn("mx-auto grid size-14 place-items-center rounded-2xl", tone === "danger" ? "bg-destructive/10 text-destructive" : "bg-secondary/15 text-secondary")}>
        <Icon className="size-6" />
      </span>
      <h2 className="mt-5 text-xl font-bold">{title}</h2>
      <p className="mx-auto mt-2 max-w-sm text-sm text-muted-foreground">{text}</p>
      <div className="mt-6 flex flex-col justify-center gap-2.5 sm:flex-row">{children}</div>
    </div>
  );
}

export default function CheckoutPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { demoMode, service } = useDemoMode();
  const rawTariff = params.get("tariff");
  const legacyTariff = rawTariff ? LEGACY_TARIFF_IDS[rawTariff] : undefined;
  const initial = getTariffById(legacyTariff ?? rawTariff);
  const renewId = params.get("renew") ?? undefined;
  const [period, setPeriod] = useState<StandardPeriod>(toPeriod(Number(params.get("period")) || initial?.periodMonths || 1));
  const [method, setMethod] = useState<PaymentMethod>("card_mir");
  const [outcome, setOutcome] = useState<PaymentStatus>("success");
  const [phase, setPhase] = useState<Phase>("review");
  const [orderId, setOrderId] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  const isVip = initial?.category === "vip";
  const tariff = initial && !isVip ? standardByPeriod(period) : initial;
  const location = isVip ? VIP_LOCATIONS.find((l) => l.id === params.get("location")) ?? VIP_LOCATIONS[0] : undefined;
  const optionIds = (params.get("options") ?? "").split(",").filter((id) => VIP_OPTIONS.some((o) => o.id === id));
  const vip = location ? { locationId: location.id, optionIds } : undefined;
  const offerQuery = useServiceQuery((s) => (renewId ? s.getResumeOffer(renewId) : Promise.resolve(null)), [renewId]);
  const offer = offerQuery.status === "success" ? offerQuery.data : null;
  const fullTotal = tariff ? orderAmount(tariff, period, vip) : 0;
  const total = offer ? applyResumeDiscount(fullTotal, offer.percent) : fullTotal;

  const pay = async () => {
    if (!tariff) return;
    setPhase("processing");
    try {
      const order = renewId && offer
        ? await service.createOrder({ tariffId: tariff.id, periodMonths: period, paymentMethod: method, vip, renewSubscriptionId: renewId, offerId: offer.id })
        : renewId
        ? await service.renewSubscription(renewId, period)
        : await service.createOrder({ tariffId: tariff.id, periodMonths: period, paymentMethod: method, vip });
      setOrderId(order.id);
      const res = await service.payOrder({ orderId: order.id, method, demoOutcome: outcome });
      if (res.status === "success") navigate(`/checkout/success?order=${order.id}`);
      else setPhase(res.status === "failed" ? "failed" : "pending");
    } catch (e) {
      setPhase(isNotConnected(e) ? "unavailable" : "error");
    }
  };

  const recheck = async () => {
    if (!orderId) return;
    setChecking(true);
    const res = await service.getPaymentStatus(orderId).catch(() => null);
    setChecking(false);
    if (res?.status === "success") navigate(`/checkout/success?order=${orderId}`);
    else if (res?.status === "failed") setPhase("failed");
    else toast.info("Платёж всё ещё обрабатывается. Проверьте ещё раз через несколько секунд.");
  };

  return (
    <>
      <Seo title="Оформление" path="/checkout" description="Оформление подписки." noindex />
      <section className="pb-16 pt-28 sm:pt-36">
        <div className="container-x max-w-5xl">
          <Link to={renewId ? "/dashboard/subscriptions" : "/tariffs"} data-testid="checkout-back-link" className="mb-6 inline-flex items-center gap-2 text-sm text-muted-foreground transition-colors hover:text-primary">
            <ArrowLeft className="size-4" /> {renewId ? "К подпискам" : "К тарифам"}
          </Link>
          <SectionHeading as="h1" testId="checkout-title" eyebrow={renewId ? "Продление" : "Оформление"} title={renewId ? "Продление подписки" : "Ваш заказ"} />
          {legacyTariff && tariff && (
            <div data-testid="checkout-legacy-notice" className="mt-6 flex gap-3 rounded-2xl border border-secondary/30 bg-secondary/[0.08] p-4 text-sm text-muted-foreground">
              <Info className="mt-0.5 size-4 shrink-0 text-secondary" />
              <span>Тариф VIP Family больше не доступен. Мы подобрали <b className="text-foreground">{tariff.name}</b> — личный сервер с собственным IP. <Link to="/tariffs" className="text-primary hover:underline">Посмотреть все тарифы</Link></span>
            </div>
          )}
          {!tariff ? (
            <ErrorState className="mt-10" title="Тариф не выбран" description="Выберите тариф на странице тарифов, чтобы перейти к оформлению." />
          ) : (
            <div className="mt-10 grid grid-cols-1 gap-6 lg:grid-cols-[1.05fr_1fr] [&>*]:min-w-0">
              <div data-testid="checkout-summary" className="glass ring-highlight h-fit rounded-3xl p-6 sm:p-8">
                <div className="flex items-center justify-between gap-3">
                  <p className="text-xs font-bold uppercase tracking-[0.18em] text-muted-foreground">{isVip ? "VIP" : "TEA PLUS"}</p>
                  {renewId && <span data-testid="checkout-renewal-badge" className="rounded-full bg-secondary/15 px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-secondary">Продление</span>}
                </div>
                <h2 data-testid="checkout-tariff-name" className="mt-2 text-lg font-semibold sm:text-xl">
                  {isVip ? tariff.name : `TEA PLUS · ${period} мес`}
                </h2>
                <div className="mt-5">
                  <p className="mb-2 text-xs font-semibold text-muted-foreground">Срок</p>
                  <PeriodSwitch value={period} onChange={setPeriod} idPrefix="checkout" showBestValue={!isVip} />
                </div>
                <dl className="mt-6 space-y-3 border-t border-border/70 pt-5 text-sm">
                  <div className="flex justify-between gap-3"><dt className="text-muted-foreground">Период</dt><dd data-testid="checkout-period" className="font-semibold">{period} мес</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-muted-foreground">Устройства</dt><dd className="font-semibold">до {tariff.devicesLimit + (optionIds.includes("extra-devices") ? 3 : 0)}</dd></div>
                  {location && <div className="flex justify-between gap-3"><dt className="text-muted-foreground">Локация</dt><dd data-testid="checkout-location" className="font-semibold">{location.country}, {location.city}</dd></div>}
                  {isVip && (
                    <div className="flex justify-between gap-3">
                      <dt className="text-muted-foreground">Опции</dt>
                      <dd data-testid="checkout-options" className="text-right font-semibold">{optionIds.length ? VIP_OPTIONS.filter((o) => optionIds.includes(o.id)).map((o) => o.title).join(", ") : "без опций"}</dd>
                    </div>
                  )}
                </dl>
                {offer && <div className="mt-5"><ResumeBadge offer={offer} testId="checkout-resume-badge" /></div>}
                <div className="mt-6 flex items-baseline justify-between border-t border-border/70 pt-5">
                  <span className="text-sm text-muted-foreground">Итого</span>
                  <span className="text-right">
                    {offer && <s data-testid="checkout-total-original" className="mr-2 text-base text-muted-foreground">{formatPrice(fullTotal)}</s>}
                    <span data-testid="checkout-total" className="font-display text-3xl font-bold">{formatPrice(total)}</span>
                  </span>
                </div>
              </div>

              <div className="space-y-4">
                {phase === "review" && (
                  <>
                    <h2 className="font-display text-base font-semibold">Способ оплаты</h2>
                    {PAYMENT_METHODS.filter((m) => m.channel === "web").map((m) => (
                      <PaymentMethodCard key={m.id} method={m} selected={method === m.id} onSelect={setMethod} />
                    ))}
                    <div data-testid="checkout-demo-notice" className="flex gap-3 rounded-2xl bg-primary/[0.07] p-4 text-xs leading-relaxed text-muted-foreground">
                      <ShieldCheck className="size-4 shrink-0 text-primary" />
                      <span><b className="text-foreground">Демо-оплата.</b> Деньги не списываются, данные карты не запрашиваются и не сохраняются.</span>
                    </div>
                    {demoMode && <OutcomeSwitch value={outcome} onChange={setOutcome} />}
                    <Button size="lg" className="w-full" data-testid="checkout-pay-button" onClick={pay}>
                      <Lock /> Оплатить {formatPrice(total)}
                    </Button>
                  </>
                )}
                {phase === "processing" && (
                  <div data-testid="checkout-processing" className="glass grid place-items-center rounded-3xl p-10 text-center">
                    <Loader2 className="size-10 animate-spin text-primary" />
                    <p className="mt-5 font-display font-semibold">Обрабатываем платёж…</p>
                    <p className="mt-1 text-xs text-muted-foreground">Демо: это займёт пару секунд</p>
                  </div>
                )}
                {phase === "failed" && (
                  <ResultCard testId="checkout-result-failed" tone="danger" icon={AlertTriangle} title="Оплата не прошла" text="Платёж отклонён (демо). Попробуйте снова или выберите другой способ оплаты.">
                    <Button data-testid="checkout-retry-button" onClick={() => setPhase("review")}><RotateCw /> Попробовать снова</Button>
                  </ResultCard>
                )}
                {phase === "pending" && (
                  <ResultCard testId="checkout-result-pending" tone="info" icon={Clock3} title="Платёж обрабатывается" text="Банк ещё не подтвердил оплату (демо). Проверьте статус через несколько секунд.">
                    <Button data-testid="checkout-recheck-button" disabled={checking} onClick={recheck}>
                      {checking ? <Loader2 className="animate-spin" /> : <RefreshCw />} Проверить статус
                    </Button>
                  </ResultCard>
                )}
                {phase === "unavailable" && (
                  <div className="space-y-3">
                    <ServiceUnavailable />
                    <Button variant="ghost" className="w-full" data-testid="checkout-back-to-review" onClick={() => setPhase("review")}>Назад</Button>
                  </div>
                )}
                {phase === "error" && <ErrorState onRetry={() => setPhase("review")} />}
                <p className="flex gap-2 text-xs text-muted-foreground">
                  <Info className="mt-0.5 size-3.5 shrink-0" /> Оформляя заказ, вы принимаете <Link to="/legal/terms" className="text-primary hover:underline">условия соглашения</Link>.
                </p>
              </div>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
