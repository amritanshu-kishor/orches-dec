import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { SafeMarkdown } from "@/components/shared/SafeMarkdown";
import {
  EmptyState,
  ErrorBanner,
  LoadingPanel,
} from "@/components/shared/StateViews";
import { VerdictBadge } from "@/components/shared/StatusBadge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs } from "@/components/ui/tabs";
import { formatCount } from "@/lib/utils";
import type { EvaluationDetail, RunDetail } from "@/types/api";

type EvalSubTab = "verdicts" | "report" | "usage";

export function EvaluationReportSection({
  runDetail,
  evaluation,
  loading,
  error,
  onRetry,
  onOpenCase,
}: {
  runDetail: RunDetail;
  evaluation: EvaluationDetail | undefined;
  loading: boolean;
  error: unknown;
  onRetry: () => void;
  onOpenCase: (caseId: string) => void;
}) {
  const [subTab, setSubTab] = useState<EvalSubTab>("verdicts");
  const [search, setSearch] = useState("");
  const [verdictFilter, setVerdictFilter] = useState<"ALL" | "PASS" | "FAIL">(
    "ALL",
  );

  if (runDetail.kind === "standalone") {
    return (
      <EmptyState
        title="Standalone execution — no independent evaluator verdict"
        description="Standalone runs executed in Agent & Decisions are archived for trace inspection, but official batch evaluator verdicts apply only to sample and scored batch runs."
      />
    );
  }

  if (!runDetail.evaluated) {
    return (
      <EmptyState
        title="Batch awaiting evaluation"
        description="This batch run has not been evaluated yet. Run python code/evaluation/main.py to publish verified verdicts and usage reports."
      />
    );
  }

  if (loading) {
    return <LoadingPanel rows={5} label="Loading evaluation report" />;
  }

  if (error) {
    return (
      <ErrorBanner
        title="Failed to load archived evaluation"
        error={error}
        onRetry={onRetry}
      />
    );
  }

  if (!evaluation) return null;

  const q = search.trim().toLowerCase();
  const filteredVerdicts = evaluation.verdicts.filter((v) => {
    if (verdictFilter !== "ALL" && v.verdict !== verdictFilter) return false;
    if (!q) return true;
    return (
      v.case_id.toLowerCase().includes(q) ||
      v.correlation_id.toLowerCase().includes(q) ||
      v.detail.toLowerCase().includes(q)
    );
  });

  const summaryChart = [
    { label: "PASS", count: evaluation.passed },
    { label: "FAIL", count: evaluation.failed },
  ];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle>Evaluation Summary</CardTitle>
            <CardDescription>
              Verified against archived CSV & trace SHA-256 digests
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 font-mono text-xs">
            <div className="flex items-center justify-between">
              <span className="text-text-secondary">Passed</span>
              <span className="text-base font-semibold tabular-nums">
                {formatCount(evaluation.passed)}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-text-secondary">Failed</span>
              <span className="text-base font-semibold tabular-nums">
                {formatCount(evaluation.failed)}
              </span>
            </div>
            <div className="flex items-center justify-between border-t border-border pt-2">
              <span className="text-text-secondary">Total Verdicts</span>
              <span className="tabular-nums">
                {formatCount(evaluation.verdicts.length)}
              </span>
            </div>
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Pass / Fail Distribution</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="h-32 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={summaryChart}
                  layout="vertical"
                  margin={{ top: 0, right: 16, left: 0, bottom: 0 }}
                >
                  <CartesianGrid
                    stroke="var(--chart-grid)"
                    strokeDasharray="3 3"
                    horizontal={false}
                  />
                  <XAxis
                    type="number"
                    tick={{ fill: "var(--text-secondary)", fontSize: 10 }}
                  />
                  <YAxis
                    type="category"
                    dataKey="label"
                    width={48}
                    tick={{ fill: "var(--text-secondary)", fontSize: 10 }}
                  />
                  <Tooltip
                    cursor={{ fill: "var(--surface-secondary)" }}
                    contentStyle={{
                      backgroundColor: "var(--surface)",
                      borderColor: "var(--border)",
                      color: "var(--text-primary)",
                      fontSize: "11px",
                    }}
                  />
                  <Bar dataKey="count" name="Cases" fill="var(--chart-1)" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </div>

      <Tabs
        value={subTab}
        onChange={setSubTab}
        items={[
          {
            id: "verdicts",
            label: "Per-Case Verdicts",
            count: evaluation.verdicts.length,
          },
          { id: "report", label: "Evaluation Markdown" },
          { id: "usage", label: "Runtime Usage Report" },
        ]}
      />

      {subTab === "verdicts" && (
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
            <CardTitle>Verdicts ({filteredVerdicts.length})</CardTitle>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                aria-label="Filter verdicts by case or correlation ID"
                placeholder="Search case_id, correlation_id, detail..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-64"
              />
              <Select
                aria-label="Filter by verdict status"
                value={verdictFilter}
                onChange={(e) =>
                  setVerdictFilter(e.target.value as "ALL" | "PASS" | "FAIL")
                }
                className="w-28"
              >
                <option value="ALL">All</option>
                <option value="PASS">PASS</option>
                <option value="FAIL">FAIL</option>
              </Select>
            </div>
          </CardHeader>
          <CardContent className="max-h-[480px] overflow-y-auto p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Case ID</TableHead>
                  <TableHead>Verdict</TableHead>
                  <TableHead>Correlation ID</TableHead>
                  <TableHead>Evidence & Decision Summary</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredVerdicts.map((v) => (
                  <TableRow
                    key={`${v.case_id}-${v.correlation_id}`}
                    className="cursor-pointer"
                    onClick={() => onOpenCase(v.case_id)}
                  >
                    <TableCell className="font-mono font-medium underline decoration-border underline-offset-2">
                      {v.case_id}
                    </TableCell>
                    <TableCell>
                      <VerdictBadge verdict={v.verdict} />
                    </TableCell>
                    <TableCell className="font-mono text-[11px] text-text-secondary">
                      {v.correlation_id}
                    </TableCell>
                    <TableCell className="text-xs text-text-primary">
                      {v.detail}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {subTab === "report" && (
        <Card>
          <CardHeader>
            <CardTitle>Evaluation Report (`evaluation.md`)</CardTitle>
          </CardHeader>
          <CardContent className="max-h-[540px] overflow-y-auto">
            <SafeMarkdown content={evaluation.report} />
          </CardContent>
        </Card>
      )}

      {subTab === "usage" && (
        <Card>
          <CardHeader>
            <CardTitle>Runtime Usage Report (`usage_report.md`)</CardTitle>
          </CardHeader>
          <CardContent>
            {evaluation.usage_report ? (
              <SafeMarkdown content={evaluation.usage_report} />
            ) : (
              <EmptyState
                title="No usage report archived"
                description="This evaluated run does not have a matching usage_report.md artifact."
              />
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
