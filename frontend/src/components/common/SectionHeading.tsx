import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

interface SectionHeadingProps {
  eyebrow?: string;
  title: ReactNode;
  description?: ReactNode;
  className?: string;
  as?: "h1" | "h2";
  testId?: string;
}

export function SectionHeading({ eyebrow, title, description, className, as = "h2", testId }: SectionHeadingProps) {
  const Tag = as;
  return (
    <div className={cn("max-w-2xl", className)}>
      {eyebrow && (
        <p className="eyebrow mb-4">
          <span className="h-px w-6 bg-primary/60" />
          {eyebrow}
        </p>
      )}
      <Tag
        data-testid={testId}
        className={cn(
          "font-bold tracking-tight",
          as === "h1" ? "text-[1.9rem] leading-[1.12] sm:text-5xl lg:text-6xl" : "text-2xl leading-tight sm:text-3xl lg:text-4xl",
        )}
      >
        {title}
      </Tag>
      {description && <p className="mt-4 text-sm leading-relaxed text-muted-foreground sm:text-base">{description}</p>}
    </div>
  );
}
