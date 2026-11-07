import type { ReactNode } from "react";
import { BatteryFull, Signal, Wifi } from "lucide-react";
import { cn } from "@/lib/utils";

interface PhoneMockupProps {
  children: ReactNode;
  className?: string;
  testId?: string;
}

export function PhoneMockup({ children, className, testId }: PhoneMockupProps) {
  return (
    <div
      data-testid={testId}
      className={cn(
        "relative h-[540px] w-[262px] shrink-0 rounded-[2.75rem] p-[9px] sm:h-[600px] sm:w-[292px]",
        "bg-[var(--phone-frame)] shadow-[0_0_0_1px_rgba(255,255,255,0.08),0_40px_90px_-30px_rgba(2,6,23,0.75),0_0_80px_-20px_var(--glow-lime)]",
        className,
      )}
    >
      <div className="absolute -left-[3px] top-28 h-12 w-[3px] rounded-l bg-[var(--phone-frame)]" />
      <div className="absolute -right-[3px] top-36 h-16 w-[3px] rounded-r bg-[var(--phone-frame)]" />
      <div className="relative flex h-full w-full flex-col overflow-hidden rounded-[2.2rem] bg-[var(--phone-screen)] text-foreground">
        <div className="relative z-20 flex h-10 shrink-0 items-center justify-between px-6 text-[11px] font-semibold">
          <span>9:41</span>
          <span className="absolute left-1/2 top-2 h-[22px] w-[84px] -translate-x-1/2 rounded-full bg-black" />
          <span className="flex items-center gap-1">
            <Signal className="size-3" />
            <Wifi className="size-3" />
            <BatteryFull className="size-3.5" />
          </span>
        </div>
        <div className="relative flex min-h-0 flex-1 flex-col">{children}</div>
        <div className="mx-auto mb-2 mt-1 h-1 w-24 shrink-0 rounded-full bg-foreground/30" />
      </div>
    </div>
  );
}
