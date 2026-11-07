import { useEffect, useState } from "react";
import { Moon } from "lucide-react";
import { SUPPORT_OFFLINE_TEXT, SUPPORT_ONLINE_TEXT } from "@/config/support";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { HOURS_OVERRIDE_EVENT, isSupportOnline, readHoursOverride, writeHoursOverride, type HoursOverride } from "@/lib/supportHours";
import { cn } from "@/lib/utils";

export function useSupportOnline() {
  const { demoMode } = useDemoMode();
  const [override, setOverride] = useState<HoursOverride>(readHoursOverride);
  const [, setTick] = useState(0);
  useEffect(() => {
    const sync = () => setOverride(readHoursOverride());
    const timer = window.setInterval(() => setTick((t) => t + 1), 60_000);
    window.addEventListener(HOURS_OVERRIDE_EVENT, sync);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener(HOURS_OVERRIDE_EVENT, sync);
    };
  }, []);
  const effective = demoMode ? override : "auto";
  return { online: isSupportOnline(new Date(), effective), override, demoMode };
}

export function SupportHoursStatus({ className, testId = "support-hours-status" }: { className?: string; testId?: string }) {
  const { online } = useSupportOnline();
  if (online) {
    return (
      <span data-testid={testId} data-state="online" className={cn("inline-flex w-fit items-center gap-1.5 rounded-full bg-success/10 px-2.5 py-1 text-[11px] font-semibold text-success", className)}>
        <span className="size-1.5 animate-pulse rounded-full bg-success" /> {SUPPORT_ONLINE_TEXT}
      </span>
    );
  }
  return (
    <p data-testid={testId} data-state="offline" role="status" className={cn("flex gap-2.5 rounded-2xl border border-border bg-muted/50 p-3 text-xs text-muted-foreground", className)}>
      <Moon className="mt-0.5 size-4 shrink-0 text-secondary" /> {SUPPORT_OFFLINE_TEXT}
    </p>
  );
}

const OPTIONS: { value: HoursOverride; label: string }[] = [
  { value: "online", label: "в рабочее время" },
  { value: "offline", label: "вне рабочего времени" },
  { value: "auto", label: "авто" },
];

export function SupportHoursOverride({ testId = "support-hours-override" }: { testId?: string }) {
  const { override, demoMode } = useSupportOnline();
  if (!demoMode) return null;
  return (
    <div data-testid={testId} className="flex flex-wrap items-center gap-2 rounded-2xl border border-dashed border-warning/40 bg-warning/[0.06] px-3 py-2 text-xs">
      <span className="font-semibold text-warning">Демо:</span>
      <div role="radiogroup" aria-label="Демо: часы работы поддержки" className="flex flex-wrap gap-1 rounded-full bg-muted/60 p-0.5">
        {OPTIONS.map((o) => (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={override === o.value}
            data-testid={`${testId}-${o.value}`}
            onClick={() => writeHoursOverride(o.value)}
            className={cn("min-h-[32px] rounded-full px-3 font-semibold transition-colors", override === o.value ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}
