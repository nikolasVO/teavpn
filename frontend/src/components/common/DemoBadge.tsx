import { FlaskConical } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Switch } from "@/components/ui/switch";
import { useDemoMode } from "@/contexts/DemoModeContext";

export function DemoModeSwitch({ testId }: { testId: string }) {
  const { demoMode, setDemoMode } = useDemoMode();
  return (
    <label className="flex items-center justify-between gap-4 text-sm font-medium">
      <span>Демо-данные</span>
      <Switch data-testid={testId} checked={demoMode} onCheckedChange={setDemoMode} aria-label="Демо-режим" />
    </label>
  );
}

export function DemoBadge() {
  const { demoMode } = useDemoMode();
  if (!demoMode) return null;
  return (
    <Popover>
      <PopoverTrigger
        data-testid="demo-mode-badge"
        className="inline-flex h-8 items-center gap-1.5 rounded-full border border-warning/30 bg-warning/10 px-3 text-[11px] font-bold text-warning transition-colors hover:bg-warning/20"
      >
        <span className="relative flex size-1.5">
          <span className="absolute inset-0 animate-pulse-ring rounded-full bg-warning" />
          <span className="relative size-1.5 rounded-full bg-warning" />
        </span>
        <span className="hidden min-[400px]:inline">Демо-режим</span>
        <span className="min-[400px]:hidden">Демо</span>
      </PopoverTrigger>
      <PopoverContent data-testid="demo-mode-popover">
        <div className="mb-3 flex items-center gap-2 font-display text-sm font-semibold">
          <FlaskConical className="size-4 text-warning" /> Демо-режим
        </div>
        <p className="mb-4 text-xs leading-relaxed text-muted-foreground">
          Подписки, ссылки и QR-коды на сайте — демонстрационные и не дают доступа к VPN. Выключите демо, чтобы увидеть,
          реальный аккаунт и действующие данные сервера.
        </p>
        <DemoModeSwitch testId="demo-mode-popover-switch" />
      </PopoverContent>
    </Popover>
  );
}
