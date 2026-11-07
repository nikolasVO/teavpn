import { Moon, Sun } from "lucide-react";
import { useTheme } from "@/contexts/ThemeContext";
import { cn } from "@/lib/utils";

export function ThemeToggle({ testId = "theme-toggle-button", className }: { testId?: string; className?: string }) {
  const { theme, toggleTheme } = useTheme();
  const dark = theme === "dark";
  return (
    <button
      type="button"
      data-testid={testId}
      onClick={toggleTheme}
      aria-label={dark ? "Включить светлую тему" : "Включить тёмную тему"}
      className={cn(
        "relative grid size-10 place-items-center overflow-hidden rounded-full border border-border text-foreground transition-colors hover:border-primary/50 hover:text-primary",
        className,
      )}
    >
      <Sun className={cn("absolute size-[18px] transition-transform duration-500", dark ? "translate-y-8 rotate-90" : "translate-y-0")} />
      <Moon className={cn("absolute size-[18px] transition-transform duration-500", dark ? "translate-y-0" : "-translate-y-8 -rotate-90")} />
    </button>
  );
}
