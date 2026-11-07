import { AlertTriangle, RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface ErrorStateProps {
  title?: string;
  description?: string;
  onRetry?: () => void;
  className?: string;
}

export function ErrorState({
  title = "Не удалось загрузить данные",
  description = "Попробуйте ещё раз через несколько секунд.",
  onRetry,
  className,
}: ErrorStateProps) {
  return (
    <div data-testid="error-state" className={cn("glass flex flex-col items-center rounded-3xl px-6 py-10 text-center", className)}>
      <div className="mb-5 grid size-14 place-items-center rounded-2xl border border-destructive/25 bg-destructive/10 text-destructive">
        <AlertTriangle className="size-6" />
      </div>
      <p className="font-display text-base font-semibold sm:text-lg">{title}</p>
      <p className="mt-2 max-w-md text-sm text-muted-foreground">{description}</p>
      {onRetry && (
        <Button data-testid="error-retry-button" variant="secondary" size="sm" className="mt-6" onClick={onRetry}>
          <RotateCw /> Повторить
        </Button>
      )}
    </div>
  );
}
