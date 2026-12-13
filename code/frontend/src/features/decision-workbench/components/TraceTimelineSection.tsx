import { ExternalLink } from "lucide-react";
import { EmptyState } from "@/components/shared/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatCount, formatTimestamp, formatUsd } from "@/lib/utils";
import type { ApiMeta, Trace } from "@/types/api";

export function TraceTimelineSection({
  trace,
  meta,
  onInspectEvidence,
}: {
  trace: Trace;
  meta: ApiMeta | null;
  onInspectEvidence: (sourceId: string) => void;
}) {
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Execution Identifiers & Telemetry</CardTitle>
          <CardDescription>
            Trace provenance and HTTP correlation headers for auditability
          </CardDescription>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-3 font-mono text-xs sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded border border-border bg-surface-secondary p-3">
            <div className="text-[11px] text-text-secondary">Run ID</div>
            <div className="mt-1 break-all text-text-primary">
              {trace.run_id}
            </div>
          </div>
          <div className="rounded border border-border bg-surface-secondary p-3">
            <div className="text-[11px] text-text-secondary">
              Trace correlation ID
            </div>
            <div className="mt-1 break-all text-text-primary">
              {trace.correlation_id}
            </div>
          </div>
          <div className="rounded border border-border bg-surface-secondary p-3">
            <div className="text-[11px] text-text-secondary">
              HTTP X-Request-ID
            </div>
            <div className="mt-1 break-all text-text-primary">
              {meta?.requestId ?? "—"}
            </div>
          </div>
          <div className="rounded border border-border bg-surface-secondary p-3">
            <div className="text-[11px] text-text-secondary">
              Timestamp (UTC)
            </div>
            <div className="mt-1 text-text-primary">
              {formatTimestamp(trace.timestamp)}
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Agent Execution Steps ({trace.steps.length})</CardTitle>
          <CardDescription>
            Bounded tool orchestration stages executed by the backend
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {trace.steps.map((step, idx) => (
            <div
              key={`${step.stage}-${idx}`}
              className="flex flex-col gap-1 rounded-md border border-border bg-surface-secondary p-3 sm:flex-row sm:items-start sm:gap-3"
            >
              <div className="flex shrink-0 items-center gap-2">
                <span className="font-mono text-[11px] text-text-secondary">
                  {String(idx + 1).padStart(2, "0")}
                </span>
                <Badge variant="solid">{step.stage}</Badge>
              </div>
              <p className="text-xs leading-relaxed text-text-primary">
                {step.detail}
              </p>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Model Review Usage ({trace.usage.length})</CardTitle>
          <CardDescription>
            Local deterministic rules record zero calls; optional chat-vision
            calls appear here
          </CardDescription>
        </CardHeader>
        <CardContent>
          {trace.usage.length === 0 ? (
            <EmptyState
              title="0 model calls (Local deterministic mode)"
              description="This execution relied on verified reports and local creative inspections without contacting an external LLM."
            />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Provider</TableHead>
                  <TableHead>Model</TableHead>
                  <TableHead>Calls</TableHead>
                  <TableHead>Input / Output Tokens</TableHead>
                  <TableHead>Cost (USD)</TableHead>
                  <TableHead>Cue Index</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {trace.usage.map((u, idx) => (
                  <TableRow key={idx}>
                    <TableCell className="font-mono">{u.provider}</TableCell>
                    <TableCell className="font-mono">{u.model}</TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {formatCount(u.calls)}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {formatCount(u.input_tokens)} /{" "}
                      {formatCount(u.output_tokens)}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {formatUsd(u.cost_usd)}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {u.cue}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle>
              Evidence Citations ({trace.plan.evidence_refs_json.length})
            </CardTitle>
            <CardDescription>
              Click any citation to resolve the underlying record in the trace
              graph
            </CardDescription>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => onInspectEvidence("")}
          >
            <ExternalLink className="h-3.5 w-3.5" />
            Open Evidence Drawer
          </Button>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Source ID</TableHead>
                <TableHead>Provenance</TableHead>
                <TableHead>Supported Claim</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {trace.plan.evidence_refs_json.map((ref) => (
                <TableRow
                  key={`${ref.source_id}-${ref.source}`}
                  className="cursor-pointer"
                  onClick={() => onInspectEvidence(ref.source_id)}
                >
                  <TableCell className="font-mono font-medium underline decoration-border underline-offset-2">
                    {ref.source_id}
                  </TableCell>
                  <TableCell className="font-mono text-[11px] text-text-secondary">
                    {ref.source}
                  </TableCell>
                  <TableCell className="text-text-primary">
                    {ref.detail}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
