import { BadgePercent } from "lucide-react";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { isExpiredSub } from "@/lib/subscription";
import { cn } from "@/lib/utils";
import type { ResumeOffer, Subscription } from "@/types";

export function useResumeOffer(sub?: Subscription | null): ResumeOffer | null {
  const eligible = !!sub && isExpiredSub(sub);
  const q = useServiceQuery((s) => (eligible && sub ? s.getResumeOffer(sub.id) : Promise.resolve(null)), [sub?.id, eligible]);
  return q.status === "success" ? q.data : null;
}

export const resumeBadgeText = (o: ResumeOffer) => `−${o.percent}% · ${o.label}`;

export function ResumeHint({ sub, testId, className }: { sub?: Subscription | null; testId: string; className?: string }) {
  const offer = useResumeOffer(sub);
  if (!offer) return null;
  return (
    <p data-testid={testId} className={cn("inline-flex items-center gap-1.5 text-xs font-semibold text-success", className)}>
      <BadgePercent className="size-4 shrink-0" /> Вернитесь со скидкой {offer.percent}%
    </p>
  );
}

export function ResumeBadge({ offer, testId }: { offer: ResumeOffer; testId: string }) {
  return (
    <span data-testid={testId} className="inline-flex items-center gap-1 rounded-full bg-primary px-2.5 py-1 text-[11px] font-bold text-[#0a111b]">
      <BadgePercent className="size-3.5" /> {resumeBadgeText(offer)}
    </span>
  );
}
