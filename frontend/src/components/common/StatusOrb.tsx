import { AsciiGlobe } from "@/components/ascii/AsciiGlobe";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { ResumeHint } from "@/components/common/ResumeOffer";
import { cn } from "@/lib/utils";
import type { Subscription } from "@/types";
import { getEffectiveStatus } from "@/lib/subscription";

export type OrbState = "active" | "expiring" | "expired" | "pending" | "none";

const META: Record<OrbState, { label: string }> = {
  active: { label: "Активна" },
  expiring: { label: "Скоро закончится" },
  expired: { label: "Истекла" },
  pending: { label: "Ожидает активации" },
  none: { label: "Нет подписки" },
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


interface Props {
  sub?: Subscription | null;
  to: string;
  ctaTo?: string;
  size?: "lg" | "sm";
  testId?: string;
  className?: string;
}

export function StatusOrb({ sub, to, ctaTo = "/tariffs", size = "lg", testId = "status-orb", className }: Props) {
  const state = orbState(sub);
  const m = META[state];
  return (
    <div data-testid={testId} data-state={state} className={cn("flex flex-col items-center text-center", className)}>
      <Link to={state === "none" ? ctaTo : to} aria-label={`Статус подписки: ${m.label}`} data-testid={`${testId}-button`} className={cn("terminal-subscription-art", size === "sm" && "terminal-subscription-art--small")}>
        <AsciiGlobe />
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
