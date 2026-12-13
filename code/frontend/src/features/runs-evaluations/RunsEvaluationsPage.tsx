import { History, BatchReview } from "@/features/processing/Results";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { PageContainer } from "@/components/layout/PageContainer";
import {
  EmptyState,
  ErrorBanner,
  LoadingPanel,
} from "@/components/shared/StateViews";
import { RunKindBadge } from "@/components/shared/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { formatCount, formatTimestamp } from "@/lib/utils";
import type { RunKind } from "@/types/api";
import { EvaluationReportSection } from "./components/EvaluationReportSection";
import { RunDetailSection } from "./components/RunDetailSection";
import { useRunsEvaluations } from "./hooks/useRunsEvaluations";

export function RunsEvaluationsPage() {
  const [params] = useSearchParams();
  const id = params.get("batchId");
  if (params.has("runId") || params.has("archive")) return <Archive />;
  return (
    <PageContainer>
      <div className="flex flex-wrap justify-between gap-3">
        <h2 className="text-xl font-medium">Evaluator</h2>
        <Link className="text-sm underline" to="/runs?archive=1">
          Published reports & standalone history
        </Link>
      </div>
      {id ? (
        <BatchReview key={id} id={id} evaluation />
      ) : (
        <p className="text-sm text-text-secondary">
          Choose a batch to review its evidence, decision checks and any
          unresolved constraints.
        </p>
      )}
      <History evaluation />
    </PageContainer>
  );
}
function Archive() {
  const [searchParams, setSearchParams] = useSearchParams();
  const re = useRunsEvaluations(searchParams.get("runId") ?? undefined);

  const runsPage = re.runsQuery.data;
  const runs = runsPage?.items ?? [];

  return (
    <PageContainer>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs<"all" | RunKind>
          value={re.kindFilter}
          onChange={re.setKindFilter}
          items={[
            { id: "all", label: "All Runs" },
            { id: "scored", label: "Scored Batches" },
            { id: "sample", label: "Sample Batches" },
            { id: "standalone", label: "Standalone" },
          ]}
        />

        {runsPage && (
          <div className="flex items-center gap-2 font-mono text-xs text-text-secondary">
            <span>{formatCount(runsPage.total)} total runs</span>
            <Button
              variant="outline"
              size="icon"
              aria-label="Previous runs page"
              disabled={re.runsOffset === 0}
              onClick={() => re.setRunsOffset(Math.max(0, re.runsOffset - 25))}
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </Button>
            <Button
              variant="outline"
              size="icon"
              aria-label="Next runs page"
              disabled={re.runsOffset + 25 >= runsPage.total}
              onClick={() => re.setRunsOffset(re.runsOffset + 25)}
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="lg:col-span-4">
          <CardHeader>
            <CardTitle>Archived Runs</CardTitle>
            <CardDescription>
              Verified standalone traces and batch publications
            </CardDescription>
          </CardHeader>
          <CardContent className="max-h-[620px] space-y-2 overflow-y-auto p-3">
            {re.runsQuery.isLoading ? (
              <LoadingPanel rows={5} />
            ) : re.runsQuery.isError ? (
              <ErrorBanner
                title="Failed to list runs"
                error={re.runsQuery.error}
                onRetry={() => void re.runsQuery.refetch()}
              />
            ) : runs.length === 0 ? (
              <EmptyState
                title="No matching archived runs"
                description="No runs matched this filter. Execute a case in Agent & Decisions or run a CLI batch."
              />
            ) : (
              runs.map((run) => {
                const active = run.run_id === re.selectedRunId;
                return (
                  <button
                    key={run.run_id}
                    type="button"
                    onClick={() => {
                      re.setSelectedRunId(run.run_id);
                      setSearchParams({ runId: run.run_id });
                    }}
                    className={`flex w-full flex-col gap-1.5 rounded-md border px-3 py-2.5 text-left transition-colors ${
                      active
                        ? "border-accent bg-accent text-accent-foreground"
                        : "border-border bg-surface-secondary text-text-primary hover:bg-muted"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono text-[11px] font-semibold">
                        {run.run_id}
                      </span>
                      <RunKindBadge kind={run.kind} />
                    </div>
                    <div
                      className={`flex items-center justify-between font-mono text-[10px] ${
                        active
                          ? "text-accent-foreground/80"
                          : "text-text-secondary"
                      }`}
                    >
                      <span>{formatCount(run.case_count)} case(s)</span>
                      <Badge variant={run.evaluated ? "solid" : "outline"}>
                        {run.evaluated ? "Evaluated" : "Unevaluated"}
                      </Badge>
                    </div>
                    <div
                      className={`font-mono text-[10px] ${
                        active
                          ? "text-accent-foreground/75"
                          : "text-text-secondary"
                      }`}
                    >
                      {formatTimestamp(run.timestamp)}
                    </div>
                  </button>
                );
              })
            )}
          </CardContent>
        </Card>

        <div className="space-y-6 lg:col-span-8">
          {re.runDetailQuery.isLoading ? (
            <LoadingPanel rows={6} />
          ) : re.runDetailQuery.isError ? (
            <ErrorBanner
              title="Failed to load run details"
              error={re.runDetailQuery.error}
              onRetry={() => void re.runDetailQuery.refetch()}
            />
          ) : !re.runDetailQuery.data ? (
            <EmptyState
              title="Select an archived run"
              description="Choose a run from the list to inspect its case index, saved traces, evaluation verdicts, and CSV export."
            />
          ) : (
            <>
              <RunDetailSection
                runDetail={re.runDetailQuery.data}
                selectedCaseId={re.selectedCaseId}
                onSelectCaseId={re.setSelectedCaseId}
                trace={re.traceQuery.data?.data}
                traceMeta={re.traceQuery.data?.meta}
                traceLoading={re.traceQuery.isLoading}
                traceError={re.traceQuery.error}
                onRetryTrace={() => void re.traceQuery.refetch()}
                csvDownloading={re.csvDownloading}
                csvError={re.csvError}
                onDownloadCsv={() => void re.handleDownloadCsv()}
              />

              <EvaluationReportSection
                runDetail={re.runDetailQuery.data}
                evaluation={re.evaluationQuery.data}
                loading={re.evaluationQuery.isLoading}
                error={re.evaluationQuery.error}
                onRetry={() => void re.evaluationQuery.refetch()}
                onOpenCase={re.setSelectedCaseId}
              />
            </>
          )}
        </div>
      </div>
    </PageContainer>
  );
}
