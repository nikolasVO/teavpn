import { Check } from "lucide-react";
import { useTheme, type ThemePref } from "@/contexts/ThemeContext";
import { cn } from "@/lib/utils";

const OPTIONS: { id: ThemePref; label: string }[] = [
  { id: "light", label: "Светлая" },
  { id: "dark", label: "Тёмная" },
  { id: "system", label: "Как в системе" },
];

const PAL = { light: ["#f4f7f2", "#ffffff", "#1b2a20"], dark: ["#0a111b", "#131f2c", "#f1f6f7"] } as const;

function Mini({ mode }: { mode: "light" | "dark" }) {
  const [bg, card, text] = PAL[mode];
  return (
    <div className="flex h-full flex-col gap-1.5 p-2.5" style={{ background: bg }}>
      <div className="flex items-center gap-1">
        <span className="size-3 rounded-[4px] bg-[#baf57b]" />
        <span className="h-1.5 w-8 rounded-full" style={{ background: text, opacity: 0.85 }} />
      </div>
      <span className="mt-1 h-1.5 w-6 rounded-full bg-[#baf57b]" />
      <span className="h-5 rounded-md" style={{ background: card }} />
      <span className="h-5 rounded-md" style={{ background: card }} />
    </div>
  );
}

export function ThemePicker({ testId = "theme-picker" }: { testId?: string }) {
  const { preference, setPreference } = useTheme();
  return (
    <div role="radiogroup" aria-label="Тема оформления" data-testid={testId} className="grid grid-cols-3 gap-2 min-[400px]:gap-3">
      {OPTIONS.map((o) => {
        const on = preference === o.id;
        return (
          <button key={o.id} type="button" role="radio" aria-checked={on} data-testid={`${testId}-${o.id}`} onClick={() => setPreference(o.id)} className="flex flex-col items-center gap-2.5">
            <span className={cn("block aspect-[3/4] w-full overflow-hidden rounded-2xl ring-2 transition-shadow", on ? "ring-primary" : "ring-transparent")}>
              {o.id === "system" ? (
                <span className="grid h-full grid-cols-2"><Mini mode="light" /><Mini mode="dark" /></span>
              ) : (
                <Mini mode={o.id} />
              )}
            </span>
            <span className="flex items-center gap-1 whitespace-nowrap text-[11px] font-semibold min-[400px]:gap-1.5 min-[400px]:text-[13px]">
              <span className={cn("grid size-4 shrink-0 place-items-center rounded-full border-2 min-[400px]:size-5", on ? "border-primary bg-primary text-[#0a111b]" : "border-border")}>{on && <Check className="size-3" strokeWidth={3.2} />}</span>
              {o.label}
            </span>
          </button>
        );
      })}
    </div>
  );
}
