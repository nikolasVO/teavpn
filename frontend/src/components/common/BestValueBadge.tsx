import { Trophy } from "lucide-react";
import { formatPrice, formatStars, savingsVsMonthly, starsSavingsVsMonthly } from "@/config/pricing";
import type { Tariff } from "@/types";
import { cn } from "@/lib/utils";

export type PriceCurrency = "rub" | "stars";

export const bestValueSaving = (t: Tariff, currency: PriceCurrency = "rub"): string =>
  currency === "stars" ? formatStars(starsSavingsVsMonthly(t)) : formatPrice(savingsVsMonthly(t));

export function BestValueBadge({ className, testId }: { className?: string; testId?: string }) {
  return (
    <span
      data-testid={testId}
      className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-success/40 bg-success/10 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-success", className)}
    >
      <Trophy className="size-3" /> Самый выгодный
    </span>
  );
}
