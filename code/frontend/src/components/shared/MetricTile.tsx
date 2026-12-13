import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function MetricTile({
  label,
  value,
  sublabel,
  className,
}: {
  label: string;
  value: ReactNode;
  sublabel?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col justify-between gap-2 rounded-xl border border-border bg-surface p-5",
        className,
      )}
    >
      <span className="text-xs font-normal text-text-secondary">{label}</span>
      <div className="font-mono text-[26px] font-medium leading-none tracking-tight text-text-primary tabular-nums">
        {value}
      </div>
      {sublabel !== undefined && (
        <div className="text-xs text-text-secondary">{sublabel}</div>
      )}
    </div>
  );
}
