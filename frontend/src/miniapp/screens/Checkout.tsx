import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { AlertTriangle, CheckCircle2, ExternalLink, Loader2, Star, XCircle } from "lucide-react";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { ServiceUnavailable } from "@/components/common/EmptyState";
import { ErrorState } from "@/components/common/ErrorState";
import { CopyLinkField } from "@/components/common/CopyLinkField";
import { AppsList } from "@/components/common/AppsList";
import { DemoLabel } from "@/components/common/DemoLabel";
import { PeriodSwitch } from "@/components/common/PeriodSwitch";
import { Button } from "@/components/ui/button";
import { buildHappLink } from "@/config/apps";
import { LEGACY_TARIFF_IDS, applyResumeDiscount, formatPrice, formatStars, getTariffById, orderAmount, standardByPeriod, starsAmount } from "@/config/pricing";
import { ResumeBadge } from "@/components/common/ResumeOffer";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { isNotConnected } from "@/services";
import { telegram, useTelegramMainButton, type InvoiceStatus } from "@/telegram";
import { daysLeft, formatDate } from "@/lib/utils";
import type { StandardPeriod, StarsInvoice } from "@/types";
import { BottomSheet, TgScreen } from "../TgLayout";

type Phase = "review" | "processing" | "cancelled" | "failed" | "unavailable" | "error";
const toPeriod = (n: number): StandardPeriod => (n === 3 || n === 12 ? n : 1);

function useDemoInvoice() {
  const [invoice, setInvoice] = useState<StarsInvoice | null>(null);
  const resolver = useRef<((s: InvoiceStatus) => void) | null>(null);
  const open = (inv: StarsInvoice) =>
    new Promise<InvoiceStatus>((resolve) => {
      resolver.current = resolve;
      setInvoice(inv);
    });
  const finish = (s: InvoiceStatus) => {
    resolver.current?.(s);
    resolver.current = null;
    setInvoice(null);
  };
  const sheet = (
    <BottomSheet open={!!invoice} onClose={() => finish("cancelled")} title="Счёт Telegram Stars" testId="tg-invoice-sheet">
      <div className="text-center">
        <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-warning/15 text-warning"><Star className="size-7 fill-current" /></span>
        <p data-testid="tg-invoice-amount" className="mt-3 font-display text-3xl font-bold">{invoice ? formatStars(invoice.amount) : ""}</p>
        <p className="mt-1 text-xs text-muted-foreground">Демо-счёт: имитация окна оплаты Telegram. Звёзды не списываются.</p>
      </div>
      <div className="mt-5 grid gap-2">
        <Button size="lg" data-testid="tg-invoice-pay" onClick={() => finish("paid")}><Star /> Оплатить (успешно)</Button>
        <Button size="lg" variant="secondary" data-testid="tg-invoice-fail" onClick={() => finish("failed")}><AlertTriangle /> Симулировать ошибку</Button>
        <Button size="lg" variant="ghost" data-testid="tg-invoice-cancel" onClick={() => finish("cancelled")}><XCircle /> Отменить</Button>
      </div>
    </BottomSheet>
  );
  return { open, sheet };
}

export function TgCheckoutRoute() {
  const { search } = useLocation();
  return <TgCheckoutScreen key={search} />;
}

export function TgCheckoutScreen() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { service } = useDemoMode();
  const demoInvoice = useDemoInvoice();
  const initial = getTariffById(LEGACY_TARIFF_IDS[params.get("tariff") ?? ""] ?? params.get("tariff"));
  const renewId = params.get("renew") ?? undefined;
  const [period, setPeriod] = useState<StandardPeriod>(toPeriod(Number(params.get("period")) || 1));
  const [phase, setPhase] = useState<Phase>("review");
  const keptOrder = useRef<string | null>(null);

  const tariff = initial && initial.category === "standard" ? standardByPeriod(period) : initial;
  const offerQuery = useServiceQuery((s) => (renewId ? s.getResumeOffer(renewId) : Promise.resolve(null)), [renewId]);
  const offer = offerQuery.status === "success" ? offerQuery.data : null;
  const fullStars = tariff ? starsAmount(tariff, period) : 0;
  const fullRub = tariff ? orderAmount(tariff, period) : 0;
  const stars = offer ? applyResumeDiscount(fullStars, offer.percent) : fullStars;
  const rub = offer ? applyResumeDiscount(fullRub, offer.percent) : fullRub;

  const pay = useCallback(async () => {
    if (!tariff) return;
    setPhase("processing");
    try {
      const orderId =
        keptOrder.current ??
        (renewId
          ? (await service.createOrder({ tariffId: tariff.id, periodMonths: period, currency: "XTR", paymentMethod: "telegram_stars", renewSubscriptionId: renewId, offerId: offer?.id })).id
          : (await service.createOrder({ tariffId: tariff.id, periodMonths: period, currency: "XTR", paymentMethod: "telegram_stars" })).id);
      keptOrder.current = orderId;
      const invoice = await service.createStarsInvoice(orderId);
      const status = invoice.isDemo || !telegram.isInTelegram() ? await demoInvoice.open(invoice) : await telegram.openInvoice(invoice.invoiceLink);
      if (status === "cancelled") return setPhase("cancelled");
      // Реальный бэкенд подтверждает оплату по successful_payment; в демо результат фиксируется здесь
      const result = invoice.isDemo
        ? await service.payOrder({ orderId, method: "telegram_stars", demoOutcome: status === "paid" ? "success" : "failed" })
        : await service.getPaymentStatus(orderId);
      if (result.status === "success") {
        telegram.haptic.notification("success");
        navigate(`/tg/ready?order=${orderId}`);
      } else {
        keptOrder.current = null;
        telegram.haptic.notification("error");
        setPhase("failed");
      }
    } catch (e) {
      setPhase(isNotConnected(e) ? "unavailable" : "error");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tariff, period, renewId, offer, service, navigate]);

  useTelegramMainButton(phase === "review" && tariff ? `Оплатить ${stars} ⭐` : null, pay);

  // Из напоминания о продлении: сразу открыть счёт Stars
  const autoStarted = useRef(false);
  const autoStart = params.get("start") === "1";
  useEffect(() => {
    if (!autoStart || autoStarted.current || !tariff || offerQuery.status === "loading") return;
    autoStarted.current = true;
    pay();
  }, [autoStart, tariff, pay, offerQuery.status]);

  return (
    <TgScreen title={renewId ? "Продление" : "Оформление"} back={renewId ? "/tg/subscriptions" : "/tg/buy"} testId="tg-checkout">
      {!tariff ? (
        <ErrorState title="Тариф не выбран" />
      ) : (
        <>
          <div data-testid="tg-checkout-summary" className="glass ring-highlight rounded-3xl p-4">
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-bold tracking-[0.16em] text-muted-foreground">{tariff.category === "vip" ? "VIP" : "TEA PLUS"}</span>
              {renewId && <span data-testid="tg-checkout-renewal-badge" className="rounded-full bg-secondary/15 px-2 py-0.5 text-[10px] font-bold uppercase text-secondary">Продление</span>}
            </div>
            <p data-testid="tg-checkout-tariff" className="mt-2 text-base font-semibold">{tariff.category === "vip" ? tariff.name : `TEA PLUS · ${period} мес`}</p>
            <div className="mt-4"><PeriodSwitch value={period} onChange={(p) => { keptOrder.current = null; setPeriod(p); }} idPrefix="tg-checkout" currency="stars" showBestValue={tariff.category !== "vip"} /></div>
            {offer && <div className="mt-4"><ResumeBadge offer={offer} testId="tg-checkout-resume-badge" /></div>}
            <div className="mt-4 flex items-end justify-between border-t border-border/70 pt-4">
              <span className="text-sm text-muted-foreground">К оплате</span>
              <span className="text-right">
                {offer && <s data-testid="tg-checkout-stars-original" className="block text-sm text-muted-foreground">{formatStars(fullStars)}</s>}
                <span data-testid="tg-checkout-stars" className="block font-display text-2xl font-bold">{formatStars(stars)}</span>
                <span data-testid="tg-checkout-rub" className="block text-[11px] text-muted-foreground">≈ {offer && <s className="mr-1">{formatPrice(fullRub)}</s>}{formatPrice(rub)} на сайте</span>
              </span>
            </div>
          </div>
          <div data-testid="tg-payment-method-stars" className="glass flex min-h-[64px] items-center gap-3 rounded-2xl border-primary/50 p-3.5">
            <span className="grid size-10 place-items-center rounded-xl bg-warning/15 text-warning"><Star className="size-5 fill-current" /></span>
            <span className="flex-1"><span className="block text-sm font-semibold">Telegram Stars</span><span className="block text-[11px] text-muted-foreground">Единственный способ оплаты в Mini App</span></span>
            <CheckCircle2 className="size-5 text-primary" />
          </div>
          {phase === "review" && <Button size="lg" className="w-full" data-testid="tg-pay-button" onClick={pay}><Star /> Оплатить {formatStars(stars)}</Button>}
          {phase === "processing" && <div data-testid="tg-processing" className="flex items-center justify-center gap-2 py-4 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Ожидаем оплату…</div>}
          {phase === "cancelled" && (
            <div data-testid="tg-result-cancelled" className="glass rounded-3xl p-5 text-center">
              <XCircle className="mx-auto size-8 text-muted-foreground" />
              <p className="mt-3 font-display font-bold">Оплата отменена</p>
              <p className="mt-1 text-xs text-muted-foreground">Заказ сохранён — можно оплатить позже.</p>
              <Button size="lg" className="mt-4 w-full" data-testid="tg-pay-again-button" onClick={pay}>Оплатить снова</Button>
            </div>
          )}
          {phase === "failed" && (
            <div data-testid="tg-result-failed" className="glass rounded-3xl p-5 text-center">
              <AlertTriangle className="mx-auto size-8 text-destructive" />
              <p className="mt-3 font-display font-bold">Оплата не прошла</p>
              <p className="mt-1 text-xs text-muted-foreground">Платёж отклонён (демо). Попробуйте ещё раз.</p>
              <Button size="lg" className="mt-4 w-full" data-testid="tg-retry-button" onClick={pay}>Повторить</Button>
            </div>
          )}
          {phase === "unavailable" && <ServiceUnavailable />}
          {phase === "error" && <ErrorState onRetry={() => setPhase("review")} />}
        </>
      )}
      {demoInvoice.sheet}
    </TgScreen>
  );
}

export function TgReadyScreen() {
  const [params] = useSearchParams();
  const orderId = params.get("order") ?? "";
  const query = useServiceQuery(async (s) => {
    const order = await s.getOrder(orderId);
    if (!order.subscriptionId) throw new Error("Подписка не активирована");
    const [sub, link] = await Promise.all([s.getSubscription(order.subscriptionId), s.getSubscriptionLink(order.subscriptionId)]);
    return { sub, link, order };
  }, [orderId]);

  return (
    <TgScreen title="Готово" back="/tg" testId="tg-ready">
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
        {({ sub, link, order }) => (
          <>
            <div className="text-center">
              <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-success/15 text-success"><CheckCircle2 className="size-7" /></span>
              <h2 data-testid="tg-ready-title" className="mt-4 text-xl font-bold">Ваша подписка готова!</h2>
              <p data-testid="tg-ready-tariff" className="mt-1 text-sm text-muted-foreground">{sub.tariffName} · до {formatDate(sub.expiresAt)} ({daysLeft(sub.expiresAt)} дн.)</p>
              {order.offerId && <p data-testid="tg-ready-discount" className="mt-2 text-sm font-semibold text-success">Применена скидка на возвращение −{order.discountPercent}%: {formatStars(order.amount)} вместо {formatStars(order.originalAmount ?? order.amount)}</p>}
              <DemoLabel className="mt-2" />
            </div>
            <CopyLinkField value={link.url} testId="tg-ready-link" />
            <div className="mx-auto w-fit rounded-3xl bg-white p-3"><QRCodeSVG data-testid="tg-ready-qr" value={link.qrValue} size={150} fgColor="#0a0f1e" /></div>
            <AppsList link={link} />
            <div className="grid gap-2">
              <Button asChild size="lg" data-testid="tg-ready-open-app"><a href={buildHappLink(link.url)}><ExternalLink /> Открыть в приложении</a></Button>
              <Button asChild size="lg" variant="secondary" data-testid="tg-ready-dashboard"><Link to="/tg">В кабинет</Link></Button>
            </div>
          </>
        )}
      </DataBoundary>
    </TgScreen>
  );
}
