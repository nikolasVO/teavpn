import { useState } from "react";
import { AlertTriangle, BellRing, RefreshCw, Trophy, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ResumeHint } from "@/components/common/ResumeOffer";
import { bestValueSaving, type PriceCurrency } from "@/components/common/BestValueBadge";
import { BEST_VALUE_TARIFF } from "@/config/pricing";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { dismissReminder, getRenewalReminder, isReminderDismissed, pluralRu, renewalPeriod } from "@/lib/renewal";
import { cn, formatDate } from "@/lib/utils";
import type { StandardPeriod, Subscription } from "@/types";

interface RenewalBannerProps {
  subscriptions: Subscription[];
  onRenew: (s: Subscription, period: StandardPeriod) => void;
  compact?: boolean;
  testId?: string;
  currency?: PriceCurrency;
}

export function RenewalBanner({ subscriptions, onRenew, compact = false, testId = "renewal-banner", currency = "rub" }: RenewalBannerProps) {
  const { demoMode } = useDemoMode();
  const [, setTick] = useState(0);
  const r = demoMode ? getRenewalReminder(subscriptions) : null;
  if (!r || isReminderDismissed(r.sub)) return null;

  const expired = r.kind === "expired";
  const best = BEST_VALUE_TARIFF;
  const showTip = !expired && r.sub.category === "standard" && !!best && renewalPeriod(r.sub) < best.periodMonths;
  const date = formatDate(r.sub.expiresAt);
  const title = expired ? "Подписка истекла" : `Подписка «${r.sub.tariffName}» закончится через ${r.days} ${pluralRu(r.days, ["день", "дня", "дней"])} (${date})`;
  const text = expired ? `«${r.sub.tariffName}» закончилась ${date}. Возобновите, чтобы снова подключаться.` : "Продлите заранее — ссылка подписки останется прежней.";
  const dismiss = () => {
    dismissReminder(r.sub);
    setTick((t) => t + 1);
  };

  return (
    <div
      role="status"
      data-testid={testId}
      data-variant={r.kind}
      className={cn(
        "relative flex flex-col gap-3 rounded-2xl border p-4 pr-12",
        !compact && "sm:flex-row sm:items-center",
        expired ? "border-destructive/40 bg-destructive/[0.08]" : "border-warning/40 bg-warning/[0.08]",
      )}
    >
      <div className="flex min-w-0 flex-1 gap-3">
        <span className={cn("grid size-10 shrink-0 place-items-center rounded-xl", expired ? "bg-destructive/15 text-destructive" : "bg-warning/15 text-warning")}>
          {expired ? <AlertTriangle className="size-5" /> : <BellRing className="size-5" />}
        </span>
        <div className="min-w-0">
          <p data-testid={`${testId}-title`} className={cn("text-sm font-semibold", expired && "text-destructive")}>{title}</p>
          <p data-testid={`${testId}-text`} className="mt-0.5 text-xs text-muted-foreground">
            {text}
            {r.others > 0 && <span data-testid={`${testId}-others`} className="font-semibold text-foreground"> И ещё {r.others} {pluralRu(r.others, ["подписка требует", "подписки требуют", "подписок требуют"])} внимания.</span>}
          </p>
          {expired && <ResumeHint sub={r.sub} testId={`${testId}-resume-hint`} className="mt-1.5" />}
          {showTip && best && (
            <p data-testid={`${testId}-tip`} className="mt-1.5 flex items-center gap-1.5 text-xs font-semibold text-success">
              <Trophy className="size-3.5 shrink-0" /> Перейдите на {best.periodMonths} месяцев и сэкономьте {bestValueSaving(best, currency)}
            </p>
          )}
        </div>
      </div>
      <div className={cn("flex shrink-0 gap-2", compact ? "flex-col" : "flex-col sm:flex-row")}>
        {showTip && best && (
          <Button
            size={compact ? "lg" : "default"}
            variant="outline"
            data-testid={`${testId}-renew-best`}
            onClick={() => onRenew(r.sub, best.periodMonths as StandardPeriod)}
            className={cn("border-success/50 text-success hover:bg-success/10", compact && "w-full")}
          >
            Продлить на {best.periodMonths} мес
          </Button>
        )}
        <Button
          size={compact ? "lg" : "default"}
          variant={expired ? "outline" : "default"}
          data-testid={`${testId}-renew`}
          onClick={() => onRenew(r.sub, renewalPeriod(r.sub))}
          className={cn(compact && "w-full", expired && "border-destructive/60 text-destructive hover:bg-destructive/10")}
        >
          <RefreshCw /> {expired ? "Возобновить" : "Продлить"}
        </Button>
      </div>
      <button type="button" data-testid={`${testId}-dismiss`} onClick={dismiss} aria-label="Скрыть напоминание" className="absolute right-2 top-2 grid size-9 place-items-center rounded-full text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground">
        <X className="size-4" />
      </button>
    </div>
  );
}
