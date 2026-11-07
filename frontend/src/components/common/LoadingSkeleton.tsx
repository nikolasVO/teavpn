import { cn } from "@/lib/utils";

interface LoadingSkeletonProps {
  variant?: "card" | "list" | "text";
  count?: number;
  className?: string;
}

const Bar = ({ className }: { className?: string }) => <div className={cn("animate-pulse rounded-lg bg-muted", className)} />;

export function LoadingSkeleton({ variant = "card", count = 1, className }: LoadingSkeletonProps) {
  const items = Array.from({ length: count });
  return (
    <div data-testid="loading-skeleton" className={cn("grid gap-3", className)} aria-busy="true" aria-label="Загрузка">
      {items.map((_, i) =>
        variant === "text" ? (
          <Bar key={i} className="h-4 w-full" />
        ) : variant === "list" ? (
          <div key={i} className="glass flex items-center gap-4 rounded-2xl p-4">
            <Bar className="size-10 rounded-xl" />
            <div className="flex-1 space-y-2">
              <Bar className="h-3.5 w-1/2" />
              <Bar className="h-3 w-1/3" />
            </div>
          </div>
        ) : (
          <div key={i} className="glass space-y-4 rounded-2xl p-6">
            <Bar className="h-4 w-1/3" />
            <Bar className="h-8 w-2/3" />
            <Bar className="h-3 w-full" />
            <Bar className="h-3 w-4/5" />
          </div>
        ),
      )}
    </div>
  );
}
