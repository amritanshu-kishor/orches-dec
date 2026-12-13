import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/services/api/errors";

export function LoadingPanel({
  rows = 4,
  label = "Loading",
}: {
  rows?: number;
  label?: string;
}) {
  return (
    <div
      className="space-y-3 rounded-xl border border-border bg-surface p-5"
      aria-label={label}
    >
      <Skeleton className="h-4 w-40" />
      {Array.from({ length: rows }).map((_, idx) => (
        <Skeleton key={idx} className="h-8 w-full" />
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border bg-surface/50 px-6 py-10 text-center">
      <Inbox className="h-5 w-5 text-text-secondary" strokeWidth={1.5} />
      <h4 className="text-xs font-medium text-text-primary">{title}</h4>
      <p className="max-w-md text-xs text-text-secondary">{description}</p>
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function ErrorBanner({
  error,
  title = "Request failed",
  onRetry,
}: {
  error: unknown;
  title?: string;
  onRetry?: () => void;
}) {
  const isApi = error instanceof ApiError;
  const message = isApi
    ? error.message
    : error instanceof Error
      ? error.message
      : "Unexpected error";

  return (
    <div
      role="alert"
      className="flex flex-col gap-2 rounded-xl border border-border bg-surface-secondary p-4"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <AlertTriangle
            className="mt-0.5 h-4 w-4 shrink-0 text-text-primary"
            strokeWidth={1.5}
          />
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-text-primary">
                {title}
              </span>
              {isApi && (
                <span className="font-mono text-[11px] text-text-secondary">
                  HTTP {error.status} · {error.code}
                </span>
              )}
            </div>
            <p className="text-xs text-text-secondary">{message}</p>
            {isApi && (error.requestId || error.runId) && (
              <div className="flex flex-wrap gap-3 font-mono text-[11px] text-text-secondary">
                {error.requestId && (
                  <span>X-Request-ID: {error.requestId}</span>
                )}
                {error.runId && <span>X-Run-ID: {error.runId}</span>}
              </div>
            )}
          </div>
        </div>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry}>
            <RefreshCw className="h-3 w-3" strokeWidth={1.5} />
            Retry
          </Button>
        )}
      </div>
    </div>
  );
}
