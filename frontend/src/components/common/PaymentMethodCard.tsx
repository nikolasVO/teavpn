import { CreditCard, Star, Zap, type LucideIcon } from "lucide-react";
import type { PaymentMethodInfo } from "@/config/payments";
import type { PaymentMethod } from "@/types";
import { cn } from "@/lib/utils";

const ICONS: Record<PaymentMethod, LucideIcon> = { card_mir: CreditCard, sbp: Zap, telegram_stars: Star };

interface PaymentMethodCardProps {
  method: PaymentMethodInfo;
  selected?: boolean;
  disabled?: boolean;
  badge?: string;
  onSelect?: (id: PaymentMethod) => void;
}

export function PaymentMethodCard({ method, selected = false, disabled = false, badge, onSelect }: PaymentMethodCardProps) {
  const Icon = ICONS[method.id];
  return (
    <button
      type="button"
      data-testid={`payment-method-${method.id}`}
      disabled={disabled}
      aria-pressed={selected}
      onClick={() => onSelect?.(method.id)}
      className={cn(
        "glass card-hover flex w-full items-center gap-4 rounded-2xl p-4 text-left disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:transform-none",
        selected && "border-primary/60 ring-1 ring-primary/40",
      )}
    >
      <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary">
        <Icon className="size-5" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">{method.title}</span>
        <span className="block text-xs text-muted-foreground">{method.description}</span>
      </span>
      {badge && <span className="shrink-0 rounded-full bg-muted px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">{badge}</span>}
    </button>
  );
}
