import type { ReactNode } from "react";
import { Check } from "lucide-react";
import { cn } from "@/lib/utils";

interface TariffCardProps {
  category: "TEA PLUS" | "VIP";
  title: string;
  description: string;
  price: ReactNode;
  priceNote?: ReactNode;
  features: string[];
  actions: ReactNode;
  highlighted?: boolean;
  badge?: ReactNode;
  children?: ReactNode;
  testId: string;
}

export function TariffCard({ category, title, description, price, priceNote, features, actions, highlighted, badge, children, testId }: TariffCardProps) {
  return (
    <article
      data-testid={testId}
      className={cn(
        "glass card-hover relative flex h-full flex-col rounded-3xl p-6 sm:p-8",
        highlighted && "ring-highlight shadow-[0_30px_80px_-30px_var(--glow-lime)]",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <span
          className={cn(
            "rounded-full px-2.5 py-1 text-[10px] font-bold tracking-[0.2em]",
            category === "VIP" ? "bg-secondary/15 text-secondary" : "bg-primary/10 text-primary",
          )}
        >
          {category}
        </span>
        {badge}
      </div>
      <h3 className="mt-5 text-lg font-semibold sm:text-xl">{title}</h3>
      <p className="mt-1.5 text-sm text-muted-foreground">{description}</p>
      {children && <div className="mt-6">{children}</div>}
      <div className="mt-6">
        <div className="font-display text-4xl font-bold tracking-tight">{price}</div>
        {priceNote && <div className="mt-2 min-h-[1.25rem] text-sm text-muted-foreground">{priceNote}</div>}
      </div>
      <ul className="mt-6 flex-1 space-y-3 border-t border-border/70 pt-6">
        {features.map((f) => (
          <li key={f} className="flex items-start gap-3 text-sm">
            <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-primary/10 text-primary">
              <Check className="size-3" strokeWidth={3} />
            </span>
            {f}
          </li>
        ))}
      </ul>
      <div className="mt-8 flex flex-col gap-2.5">{actions}</div>
    </article>
  );
}
