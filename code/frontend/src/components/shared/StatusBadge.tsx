import type { MetricState, RunKind } from "@/types/api";
import { cn } from "@/lib/utils";

const STATE_STYLES: Record<MetricState, string> = {
  confirmed: "border-border bg-surface-secondary text-text-primary",
  pending: "border-border border-dashed bg-transparent text-text-secondary",
  unavailable: "border-border bg-transparent text-text-secondary/80",
  partial_window: "border-border bg-surface-secondary/60 text-text-primary",
  projected: "border-border bg-surface-secondary/40 text-text-primary",
};

export function MetricStatusBadge({
  state,
  className,
}: {
  state: MetricState;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[11px] font-normal leading-tight",
        STATE_STYLES[state],
        className,
      )}
    >
      {state}
    </span>
  );
}

export function VerdictBadge({ verdict }: { verdict: "PASS" | "FAIL" }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[11px] font-medium leading-tight",
        verdict === "PASS"
          ? "border-accent bg-accent text-accent-foreground"
          : "border-text-primary bg-surface-secondary text-text-primary underline decoration-dotted",
      )}
    >
      {verdict}
    </span>
  );
}

export function RunKindLabel({ kind }: { kind: RunKind }) {
  return <span className="font-mono text-xs text-text-secondary">{kind}</span>;
}

export function RunKindBadge({ kind }: { kind: RunKind }) {
  return <RunKindLabel kind={kind} />;
}
