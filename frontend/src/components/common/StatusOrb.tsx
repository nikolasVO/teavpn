import { Check, Clock, MoreHorizontal, Plus, type LucideIcon } from "lucide-react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { ResumeHint } from "@/components/common/ResumeOffer";
import { cn } from "@/lib/utils";
import type { Subscription } from "@/types";
import { getEffectiveStatus } from "@/lib/subscription";

export type OrbState = "active" | "expiring" | "expired" | "pending" | "none";

const Bang = ({ className }: { className?: string }) => <span className={cn("font-extrabold leading-none", className)}>!</span>;

const META: Record<OrbState, { label: string; icon: LucideIcon | typeof Bang; core: string; glow: string }> = {
  active: { label: "Активна", icon: Check, core: "bg-primary text-[#0a111b]", glow: "shadow-[0_0_70px_-12px_hsl(var(--primary)/0.75)]" },
  expiring: { label: "Скоро закончится", icon: Clock, core: "bg-[#f5c985] text-[#0a111b]", glow: "shadow-[0_0_70px_-14px_rgba(245,201,133,0.8)]" },
  expired: { label: "Истекла", icon: Bang, core: "bg-[#f3a6a6] text-[#0a111b]", glow: "shadow-[0_0_70px_-14px_rgba(243,166,166,0.8)]" },
  pending: { label: "Ожидает активации", icon: MoreHorizontal, core: "bg-muted-foreground/25 text-muted-foreground", glow: "" },
  none: { label: "Нет подписки", icon: Plus, core: "bg-muted-foreground/20 text-muted-foreground", glow: "" },
};

export const orbState = (sub?: Subscription | null): OrbState =>
  !sub ? "none" : getEffectiveStatus(sub) === "pending" ? "pending" : getEffectiveStatus(sub) === "expired" ? "expired" : getEffectiveStatus(sub) === "expiring" ? "expiring" : "active";

const plural = (n: number, [one, few, many]: [string, string, string]) => {
  const m10 = n % 10;
  const m100 = n % 100;
  return m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? few : many;
};

export function orbCaption(sub?: Subscription | null): string {
  if (!sub) return "Оформите подписку, чтобы подключить устройства";
  if (sub.status === "pending" || !sub.expiresAt) return "Подписка оплачена и скоро активируется";
  const end = new Date(sub.expiresAt);
  const date = end.toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });
  const days = Math.ceil((end.getTime() - Date.now()) / 86_400_000);
  if (getEffectiveStatus(sub) === "expired") return `Закончилась ${end.toLocaleDateString("ru-RU")}`;
  return `Осталось ${days} ${plural(days, ["день", "дня", "дней"])} · до ${date}`;
}

const SIZES = { lg: ["size-[250px]", "size-[214px]", "size-[176px]", "size-16"], sm: ["size-[150px]", "size-[128px]", "size-[104px]", "size-10"] } as const;

interface Props {
  sub?: Subscription | null;
  to: string;
  ctaTo?: string;
  size?: keyof typeof SIZES;
  testId?: string;
  className?: string;
}

export function StatusOrb({ sub, to, ctaTo = "/tariffs", size = "lg", testId = "status-orb", className }: Props) {
  const state = orbState(sub);
  const m = META[state];
  const [outer, mid, core, icon] = SIZES[size];
  return (
    <div data-testid={testId} data-state={state} className={cn("flex flex-col items-center text-center", className)}>
      <Link to={state === "none" ? ctaTo : to} aria-label={`Статус подписки: ${m.label}`} data-testid={`${testId}-button`} className="group rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <span className={cn("grid place-items-center rounded-full bg-card", outer)}>
          <span className={cn("grid place-items-center rounded-full bg-muted", mid)}>
            <span className={cn("grid place-items-center rounded-full transition-transform duration-300 group-hover:scale-[1.03] group-active:scale-95", core, m.core, m.glow)}>
              <m.icon className={cn(icon, size === "lg" ? "text-6xl" : "text-4xl", state === "pending" && "animate-pulse")} strokeWidth={2.6} />
            </span>
          </span>
        </span>
      </Link>
      <p data-testid={`${testId}-label`} className={cn("font-bold tracking-tight", size === "lg" ? "mt-5 text-[28px] leading-tight" : "mt-3 text-base")}>{m.label}</p>
      <p data-testid={`${testId}-caption`} className={cn("text-muted-foreground", size === "lg" ? "mt-1 text-sm" : "mt-0.5 text-[10px]")}>{orbCaption(sub)}</p>
      {state === "expired" && <ResumeHint sub={sub} testId={`${testId}-resume-hint`} className="mt-2" />}
      {state === "none" && size === "lg" && (
        <Button asChild size="lg" className="mt-5 w-full max-w-sm" data-testid={`${testId}-cta`}><Link to={ctaTo}>Оформить подписку</Link></Button>
      )}
    </div>
  );
}
