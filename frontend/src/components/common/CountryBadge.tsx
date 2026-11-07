import { cn } from "@/lib/utils";

export function CountryBadge({ code, className }: { code: string; className?: string }) {
  return (
    <span
      className={cn(
        "grid size-9 shrink-0 place-items-center rounded-xl border border-border bg-muted/60 font-display text-[10px] font-bold tracking-wider text-foreground",
        className,
      )}
    >
      {code}
    </span>
  );
}
