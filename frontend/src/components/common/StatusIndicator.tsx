import type { PaymentStatus, SubscriptionStatus, VipServerStatus } from "@/types";
import { cn } from "@/lib/utils";

type AnyStatus = SubscriptionStatus | PaymentStatus | VipServerStatus;
type Tone = "success" | "warning" | "danger" | "info" | "neutral";

const MAP: Record<AnyStatus, { label: string; tone: Tone }> = {
  active: { label: "Активна", tone: "success" },
  expiring: { label: "Скоро закончится", tone: "warning" },
  expired: { label: "Истекла", tone: "danger" },
  pending: { label: "Ожидает активации", tone: "info" },
  success: { label: "Оплачено", tone: "success" },
  failed: { label: "Ошибка оплаты", tone: "danger" },
  online: { label: "В сети", tone: "success" },
  offline: { label: "Не в сети", tone: "danger" },
  provisioning: { label: "Создаётся", tone: "info" },
  maintenance: { label: "Обслуживание", tone: "warning" },
};

const TONES: Record<Tone, string> = {
  success: "bg-success/10 text-success border-success/25",
  warning: "bg-warning/10 text-warning border-warning/25",
  danger: "bg-destructive/10 text-destructive border-destructive/25",
  info: "bg-secondary/10 text-secondary border-secondary/25",
  neutral: "bg-muted text-muted-foreground border-border",
};

const DOTS: Record<Tone, string> = {
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-destructive",
  info: "bg-secondary",
  neutral: "bg-muted-foreground",
};

interface StatusIndicatorProps {
  status: AnyStatus;
  label?: string;
  className?: string;
  testId?: string;
}

export function StatusIndicator({ status, label, className, testId }: StatusIndicatorProps) {
  const { label: defaultLabel, tone } = MAP[status];
  return (
    <span
      data-testid={testId ?? `status-${status}`}
      className={cn("inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold", TONES[tone], className)}
    >
      <span className="relative flex size-1.5">
        {tone === "success" && <span className={cn("absolute inset-0 rounded-full animate-pulse-ring", DOTS[tone])} />}
        <span className={cn("relative size-1.5 rounded-full", DOTS[tone])} />
      </span>
      {label ?? defaultLabel}
    </span>
  );
}
