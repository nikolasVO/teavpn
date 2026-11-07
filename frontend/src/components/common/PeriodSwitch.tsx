import { motion } from "framer-motion";
import { BEST_VALUE_TARIFF } from "@/config/pricing";
import type { StandardPeriod } from "@/types";
import { cn } from "@/lib/utils";
import { BestValueBadge, bestValueSaving, type PriceCurrency } from "./BestValueBadge";

const OPTIONS: { value: StandardPeriod; label: string }[] = [
  { value: 1, label: "1 мес" },
  { value: 3, label: "3 мес" },
  { value: 12, label: "12 мес" },
];

interface PeriodSwitchProps {
  value: StandardPeriod;
  onChange: (p: StandardPeriod) => void;
  recommended?: StandardPeriod;
  idPrefix: string;
  showBestValue?: boolean;
  currency?: PriceCurrency;
}

function BestValueHint({ idPrefix, currency, onChange }: { idPrefix: string; currency: PriceCurrency; onChange: (p: StandardPeriod) => void }) {
  if (!BEST_VALUE_TARIFF) return null;
  const best = BEST_VALUE_TARIFF;
  return (
    <button
      type="button"
      data-testid={`${idPrefix}-best-value`}
      onClick={() => onChange(best.periodMonths as StandardPeriod)}
      className="mt-2 flex w-full flex-wrap items-center gap-x-2 gap-y-1 rounded-lg text-left text-xs transition-opacity hover:opacity-80"
    >
      <BestValueBadge />
      <span className="font-semibold text-success">{best.periodMonths} мес · экономия {bestValueSaving(best, currency)}</span>
    </button>
  );
}

export function PeriodSwitch({ value, onChange, recommended = 3, idPrefix, showBestValue = true, currency = "rub" }: PeriodSwitchProps) {
  const bestPeriod = BEST_VALUE_TARIFF?.periodMonths;
  return (
    <div>
      <div role="radiogroup" aria-label="Срок подписки" className="relative grid grid-cols-3 gap-1 rounded-2xl border border-border bg-muted/50 p-1">
        {OPTIONS.map((o) => {
          const active = o.value === value;
          return (
            <button
              key={o.value}
              type="button"
              role="radio"
              aria-checked={active}
              data-testid={`${idPrefix}-period-${o.value}`}
              onClick={() => onChange(o.value)}
              className={cn(
                "relative h-11 rounded-xl text-sm font-semibold transition-colors",
                active ? "text-primary-foreground" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {active && (
                <motion.span
                  layoutId={`${idPrefix}-period-pill`}
                  className="btn-glow absolute inset-0 rounded-xl"
                  transition={{ type: "spring", stiffness: 420, damping: 34 }}
                />
              )}
              <span className="relative">{o.label}</span>
              {o.value === recommended && (
                <span className={cn("absolute right-1.5 top-1.5 size-1.5 rounded-full", active ? "bg-primary-foreground" : "bg-primary")} />
              )}
              {showBestValue && o.value === bestPeriod && (
                <span data-testid={`${idPrefix}-period-${o.value}-best-dot`} className={cn("absolute right-1.5 top-1.5 size-1.5 rounded-full", active ? "bg-primary-foreground" : "bg-success")} />
              )}
            </button>
          );
        })}
      </div>
      {showBestValue && <BestValueHint idPrefix={idPrefix} currency={currency} onChange={onChange} />}
    </div>
  );
}
