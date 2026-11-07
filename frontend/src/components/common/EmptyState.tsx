import type { ReactNode } from "react";
import { PlugZap, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { cn } from "@/lib/utils";

interface EmptyStateProps {
  icon?: LucideIcon;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
  testId?: string;
}

export function EmptyState({ icon: Icon = PlugZap, title, description, action, className, testId = "empty-state" }: EmptyStateProps) {
  return (
    <div data-testid={testId} className={cn("glass flex flex-col items-center rounded-3xl px-6 py-10 text-center sm:px-10", className)}>
      <div className="relative mb-5 grid size-14 place-items-center rounded-2xl border border-primary/25 bg-primary/10 text-primary">
        <Icon className="size-6" />
      </div>
      <p className="font-display text-base font-semibold sm:text-lg">{title}</p>
      {description && <div className="mt-2 max-w-md text-sm leading-relaxed text-muted-foreground">{description}</div>}
      {action && <div className="mt-6 flex flex-wrap justify-center gap-3">{action}</div>}
    </div>
  );
}

export const UNAVAILABLE_TEXT = "Функция будет доступна после подключения сервиса";

export function ServiceUnavailable({ className }: { className?: string }) {
  const { setDemoMode } = useDemoMode();
  return (
    <EmptyState
      testId="service-unavailable"
      className={className}
      title={UNAVAILABLE_TEXT}
      description="Демо-режим выключен, а реальный сервис ещё не подключён. Включите демо-режим, чтобы посмотреть, как это будет работать."
      action={
        <Button data-testid="enable-demo-mode-button" variant="secondary" size="sm" onClick={() => setDemoMode(true)}>
          Включить демо-режим
        </Button>
      }
    />
  );
}
