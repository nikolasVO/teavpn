import { Check, Monitor, Moon, Sun } from "lucide-react";
import { useTheme, type ThemePref } from "@/contexts/ThemeContext";
import { cn } from "@/lib/utils";

const OPTIONS: { id: ThemePref; label: string }[] = [
  { id: "light", label: "Светлая" },
  { id: "dark", label: "Тёмная" },
  { id: "system", label: "Как в системе" },
];

export function ThemePicker({ testId = "theme-picker" }: { testId?: string }) {
  const { preference, setPreference } = useTheme();
  return (
    <div role="radiogroup" aria-label="Тема оформления" data-testid={testId} className="theme-options">
      {OPTIONS.map((o) => {
        const on = preference === o.id;
        const Icon = o.id === "light" ? Sun : o.id === "dark" ? Moon : Monitor;
        return (
          <button key={o.id} type="button" role="radio" aria-checked={on} data-testid={`${testId}-${o.id}`} onClick={() => setPreference(o.id)} className={cn("theme-option", on && "is-selected")}>
            <Icon aria-hidden="true" size={22} />
            <span>{o.label}</span>
            {on && <Check aria-hidden="true" className="theme-option-check" size={14} />}
          </button>
        );
      })}
    </div>
  );
}
