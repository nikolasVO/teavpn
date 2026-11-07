import { useDemoMode } from "@/contexts/DemoModeContext";
import { cn } from "@/lib/utils";

export function DemoLabel({ className, testId }: { className?: string; testId?: string }) {
  const {demoMode}=useDemoMode();
  if(!demoMode)return null;
  return (
    <span
      data-testid={testId}
      className={cn("inline-flex items-center rounded-full bg-warning/15 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-warning", className)}
    >
      Демо
    </span>
  );
}

export function UserAvatar({ name, className }: { name: string; className?: string }) {
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]?.toUpperCase()).join("") || "?";
  return (
    <span
      data-testid="user-avatar"
      aria-hidden="true"
      className={cn("grid size-10 shrink-0 place-items-center rounded-full bg-primary font-display text-xs font-bold text-primary-foreground", className)}
    >
      {initials}
    </span>
  );
}
