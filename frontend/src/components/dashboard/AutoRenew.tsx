import { useState } from "react";
import { toast } from "sonner";
import { Repeat } from "lucide-react";
import { Switch } from "@/components/ui/switch";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { cn, formatDate } from "@/lib/utils";
import type { Subscription } from "@/types";
import { canConnect, isExpiredSub } from "@/lib/subscription";

export const canAutoRenew = canConnect;

export function AutoRenewChip({ sub, className }: { sub: Subscription; className?: string }) {
  if (!sub.autoRenew || !canAutoRenew(sub)) return null;
  return (
    <span data-testid={`autorenew-chip-${sub.id}`} className={cn("inline-flex items-center gap-1 rounded-full bg-success/10 px-2 py-0.5 text-[10px] font-bold text-success", className)}>
      <Repeat className="size-3" /> Автопродление · {formatDate(sub.expiresAt)}
    </span>
  );
}

export function AutoRenewControl({ sub, showTitle = true }: { sub: Subscription; showTitle?: boolean }) {
  const { service } = useDemoMode();
  const [current, setCurrent] = useState(sub);
  const [busy, setBusy] = useState(false);
  const allowed = canAutoRenew(current);
  const on = !!current.autoRenew && allowed;

  const toggle = async (enabled: boolean) => {
    setBusy(true);
    try {
      setCurrent(await service.setAutoRenew(current.id, enabled));
      toast.success(enabled ? "Автопродление включено (демо)" : "Автопродление выключено (демо)");
    } catch {
      toast.error("Функция будет доступна после подключения сервиса");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div data-testid={`autorenew-${current.id}`} className="rounded-2xl bg-muted/40 p-4">
      <label className="flex items-center justify-between gap-4">
        <span className="min-w-0">
          <span className="block text-sm font-semibold">{showTitle ? "Автопродление" : current.tariffName}</span>
          <span data-testid={`autorenew-hint-${current.id}`} className="block text-xs text-muted-foreground">
            {!allowed
              ? isExpiredSub(current) ? "Недоступно: подписка истекла — сначала продлите её" : "Станет доступно после активации подписки"
              : on ? `Следующее списание — ${formatDate(current.expiresAt)}` : "Продлевать подписку автоматически в конце срока"}
          </span>
        </span>
        <Switch data-testid={`autorenew-switch-${current.id}`} checked={on} disabled={!allowed || busy} onCheckedChange={toggle} aria-label={`Автопродление: ${current.tariffName}`} />
      </label>
      {on && <AutoRenewChip sub={current} className="mt-3" />}
      <p className="mt-2 text-[11px] text-muted-foreground">Списание будет выполняться после подключения платёжного сервиса.</p>
    </div>
  );
}
