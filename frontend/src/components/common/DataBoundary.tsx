import type { ReactNode } from "react";
import type { QueryResult } from "@/hooks/useServiceQuery";
import { ServiceUnavailable } from "./EmptyState";
import { ErrorState } from "./ErrorState";
import { LoadingSkeleton } from "./LoadingSkeleton";

interface DataBoundaryProps<T> {
  query: QueryResult<T>;
  skeleton?: ReactNode;
  children: (data: T) => ReactNode;
}

export function DataBoundary<T>({ query, skeleton, children }: DataBoundaryProps<T>) {
  if (query.status === "loading") return <>{skeleton ?? <LoadingSkeleton />}</>;
  if (query.status === "unavailable") return <ServiceUnavailable />;
  if (query.status === "error") return <ErrorState onRetry={query.retry} />;
  return <>{children(query.data)}</>;
}
