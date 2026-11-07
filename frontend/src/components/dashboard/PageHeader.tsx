import type { ReactNode } from "react";
import { Seo } from "@/components/common/Seo";

interface PageHeaderProps {
  title: string;
  description?: string;
  actions?: ReactNode;
  path: string;
}

export function PageHeader({ title, description, actions, path }: PageHeaderProps) {
  return (
    <div className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <Seo title={title} path={path} description={description ?? title} noindex />
      <div>
        <h1 data-testid="dashboard-page-title" className="text-2xl font-bold tracking-tight sm:text-3xl">{title}</h1>
        {description && <p className="mt-2 text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function StatTile({ label, value, hint, testId }: { label: string; value: ReactNode; hint?: ReactNode; testId: string }) {
  return (
    <div data-testid={testId} className="glass rounded-2xl p-4 sm:p-5">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1.5 font-display text-lg font-bold leading-tight sm:text-xl">{value}</p>
      {hint && <p className="mt-1 text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}
