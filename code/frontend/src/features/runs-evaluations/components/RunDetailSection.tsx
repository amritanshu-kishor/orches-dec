import { Link } from "react-router-dom";
import { ArrowUpRight, Download } from "lucide-react";
import {
  EmptyState,
  ErrorBanner,
  LoadingPanel,
} from "@/components/shared/StateViews";
import {
  MetricStatusBadge,
  RunKindBadge,
} from "@/components/shared/StatusBadge";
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
import { formatBooleanState, formatTimestamp, formatUsd } from "@/lib/utils";
import type { ApiMeta, RunDetail, Trace } from "@/types/api";

export function RunDetailSection({
  runDetail,
  selectedCaseId,
  onSelectCaseId,
  trace,
  traceMeta,
  traceLoading,
  traceError,
  onRetryTrace,
  csvDownloading,
  csvError,
  onDownloadCsv,
}: {
  runDetail: RunDetail;
  selectedCaseId: string;
  onSelectCaseId: (caseId: string) => void;
  trace: Trace | undefined;
  traceMeta: ApiMeta | undefined;
  traceLoading: boolean;
  traceError: unknown;
  onRetryTrace: () => void;
  csvDownloading: boolean;
  csvError: unknown;
  onDownloadCsv: () => void;
}) {
  const isBatch = runDetail.kind !== "standalone";

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle className="font-mono">{runDetail.run_id}</CardTitle>
              <RunKindBadge kind={runDetail.kind} />
              <Badge variant={runDetail.evaluated ? "solid" : "outline"}>
                {runDetail.evaluated
                  ? "Evaluated"
                  : runDetail.kind === "standalone"
                    ? "Standalone (no evaluator verdict)"
                    : "Awaiting evaluation"}
              </Badge>
            </div>
            <CardDescription>
              {runDetail.case_count} case(s) ·{" "}
              {formatTimestamp(runDetail.timestamp)}
              {runDetail.csv_sha256
                ? ` · CSV SHA-256: ${runDetail.csv_sha256}`
                : ""}
            </CardDescription>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {isBatch ? (
              <Button
                variant="outline"
                size="sm"
                disabled={csvDownloading}
                onClick={onDownloadCsv}
              >
                <Download className="h-3.5 w-3.5" />
                {csvDownloading ? "Downloading..." : "Download output.csv"}
              </Button>
            ) : (
              <Badge variant="muted">
                CSV export unavailable for standalone runs
              </Badge>
            )}
          </div>
        </CardHeader>
        {csvError !== null && csvError !== undefined && (
          <CardContent className="pt-0">
            <ErrorBanner title="CSV export failed" error={csvError} />
          </CardContent>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="lg:col-span-4">
          <CardHeader>
            <CardTitle>Run Case Index ({runDetail.cases.length})</CardTitle>
            <CardDescription>
              Select a case to inspect its saved decision trace
            </CardDescription>
          </CardHeader>
          <CardContent className="max-h-[480px] space-y-1 overflow-y-auto p-2">
            {runDetail.cases.map((c) => {
              const active = c.case_id === selectedCaseId;
              return (
                <button
                  key={`${c.case_id}-${c.correlation_id}`}
                  type="button"
                  onClick={() => onSelectCaseId(c.case_id)}
                  className={`flex w-full items-center justify-between gap-2 rounded px-2.5 py-2 text-left font-mono text-xs transition-colors ${
                    active
                      ? "bg-accent text-accent-foreground"
                      : "hover:bg-surface-secondary text-text-primary"
                  }`}
                >
                  <span className="font-semibold">{c.case_id}</span>
                  <span
                    className={`truncate text-[10px] ${
                      active
                        ? "text-accent-foreground/80"
                        : "text-text-secondary"
                    }`}
                  >
                    {c.correlation_id.slice(0, 10)}…
                  </span>
                </button>
              );
            })}
          </CardContent>
        </Card>

        <Card className="lg:col-span-8">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>
                Saved Decision Trace · {selectedCaseId || "—"}
              </CardTitle>
              <CardDescription>
                {trace
                  ? `Correlation ID: ${trace.correlation_id} · Request ID: ${traceMeta?.requestId ?? "—"}`
                  : "Original archived trace for the selected case"}
              </CardDescription>
            </div>
            {selectedCaseId && (
              <Link
                to={`/workbench?runId=${runDetail.run_id}&caseId=${selectedCaseId}`}
              >
                <Button variant="default" size="sm">
                  Open Full Trace in Agent & Decisions
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Button>
              </Link>
            )}
          </CardHeader>
          <CardContent className="space-y-4">
            {traceLoading ? (
              <LoadingPanel rows={4} />
            ) : traceError ? (
              <ErrorBanner
                title="Failed to load saved trace"
                error={traceError}
                onRetry={onRetryTrace}
              />
            ) : !trace ? (
              <EmptyState
                title="No trace selected"
                description="Choose a case from the run index to view its saved decision trace."
              />
            ) : (
              <>
                <div className="grid grid-cols-2 gap-3 rounded-md border border-border bg-surface-secondary p-3 font-mono text-xs sm:grid-cols-4">
                  <div>
                    <div className="text-[11px] text-text-secondary">
                      Budget
                    </div>
                    <div>{formatUsd(trace.evidence.request.budget_usd)}</div>
                  </div>
                  <div>
                    <div className="text-[11px] text-text-secondary">
                      Allocated
                    </div>
                    <div>
                      {formatUsd(
                        trace.plan.allocations_json.reduce(
                          (s, a) => s + a.allocation_usd,
                          0,
                        ),
                      )}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-text-secondary">
                      Unallocated
                    </div>
                    <div>{formatUsd(trace.plan.unallocated_budget_usd)}</div>
                  </div>
                  <div>
                    <div className="text-[11px] text-text-secondary">
                      As-of cutoff
                    </div>
                    <div>{trace.evidence.request.as_of}</div>
                  </div>
                </div>

                <div className="space-y-1.5">
                  <h4 className="text-xs font-medium text-text-secondary">
                    Plan rationale
                  </h4>
                  <p className="rounded border border-border bg-bg p-3 text-xs leading-relaxed text-text-primary">
                    {trace.plan.rationale}
                  </p>
                </div>

                {trace.plan.decision_metrics_json.length > 0 && (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Placement</TableHead>
                        <TableHead>Decision</TableHead>
                        <TableHead>Primary</TableHead>
                        <TableHead>Secondary</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {trace.plan.decision_metrics_json.map((m) => (
                        <TableRow
                          key={`${m.ad_variant_id}-${m.scope.scope_id}-${m.decision}`}
                        >
                          <TableCell className="font-mono text-[11px]">
                            {m.ad_variant_id} · {m.scope.scope_id}
                          </TableCell>
                          <TableCell className="font-mono text-[11px]">
                            {m.decision || "evaluated"}
                          </TableCell>
                          <TableCell className="font-mono text-[11px]">
                            <MetricStatusBadge
                              state={m.primary.status}
                              className="mr-1.5"
                            />
                            {m.primary.value ?? "null"}
                          </TableCell>
                          <TableCell className="font-mono text-[11px]">
                            <MetricStatusBadge
                              state={m.secondary.status}
                              className="mr-1.5"
                            />
                            {formatBooleanState(m.secondary.meets_limit)}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}

                <div className="space-y-1.5">
                  <h4 className="text-xs font-medium text-text-secondary">
                    Trace steps ({trace.steps.length})
                  </h4>
                  <div className="space-y-1">
                    {trace.steps.map((s, idx) => (
                      <div
                        key={idx}
                        className="flex items-start gap-2 rounded border border-border bg-surface-secondary px-2.5 py-1.5 text-xs"
                      >
                        <Badge variant="outline" className="shrink-0">
                          {s.stage}
                        </Badge>
                        <span className="text-text-primary">{s.detail}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
