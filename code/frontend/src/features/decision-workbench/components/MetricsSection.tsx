import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EmptyState } from "@/components/shared/StateViews";
import { MetricStatusBadge } from "@/components/shared/StatusBadge";
import { Badge } from "@/components/ui/badge";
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
import {
  formatBooleanState,
  formatCount,
  formatPct,
  formatUsd,
} from "@/lib/utils";
import type { PerformanceRow } from "@/types/api";

function formatMetricCell(
  value: number | null,
  unit: "USD" | "percent" | "count",
): string {
  if (value === null) return "Unavailable";
  if (unit === "USD") return formatUsd(value);
  if (unit === "percent") return formatPct(value);
  return formatCount(value);
}

export function MetricsSection({
  rows,
  onInspectEvidence,
}: {
  rows: PerformanceRow[];
  onInspectEvidence: (sourceId: string) => void;
}) {
  if (rows.length === 0) {
    return (
      <EmptyState
        title="No decision metric rows"
        description="The backend returned no placement performance rows for this case."
      />
    );
  }

  const chartData = rows.map((row) => ({
    label: `${row.ad_variant_id}/${row.scope.scope_id}`,
    historicalSpend: row.spend_usd,
    availableOrQuote: row.quote_usd ?? row.available_usd,
  }));

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Historical vs. Projected Placement Metrics</CardTitle>
          <CardDescription>
            Exact primary metrics, secondary limit checks, statuses, and funnel
            counts from the backend
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Placement</TableHead>
                <TableHead>Decision</TableHead>
                <TableHead>Hist. Spend / Room</TableHead>
                <TableHead>Outcomes (Hist / Proj)</TableHead>
                <TableHead>Primary Metric</TableHead>
                <TableHead>Secondary Check</TableHead>
                <TableHead>Funnel & Sensitivity</TableHead>
                <TableHead>Citations</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow
                  key={`${row.ad_variant_id}-${row.scope.scope_id}-${row.decision}`}
                >
                  <TableCell>
                    <div className="font-mono font-medium">
                      {row.ad_variant_id}
                    </div>
                    <div className="font-mono text-[11px] text-text-secondary">
                      {row.scope.scope_id} · {row.market}
                    </div>
                    <div className="mt-1 font-mono text-[10px] text-text-secondary">
                      Deliveries: {row.delivery_ids.join(", ") || "—"}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant={row.decision === "funded" ? "solid" : "outline"}
                    >
                      {row.decision || "evaluated"}
                    </Badge>
                  </TableCell>
                  <TableCell className="font-mono text-[11px] tabular-nums">
                    <div>Hist: {formatUsd(row.spend_usd)}</div>
                    <div className="text-text-secondary">
                      {row.quote_usd !== null
                        ? `Quote: ${formatUsd(row.quote_usd)}`
                        : `Cap room: ${formatUsd(row.available_usd)}`}
                    </div>
                  </TableCell>
                  <TableCell className="font-mono text-[11px] tabular-nums">
                    <div className="flex items-center gap-1.5">
                      <span>Hist: {formatCount(row.qualifying_outcomes)}</span>
                      <MetricStatusBadge state={row.outcome_status} />
                    </div>
                    <div className="mt-1 text-text-secondary">
                      Proj:{" "}
                      {row.projected_outcomes !== null
                        ? formatCount(row.projected_outcomes)
                        : "—"}
                    </div>
                  </TableCell>
                  <TableCell className="font-mono text-[11px] tabular-nums">
                    <div className="flex items-center gap-1.5">
                      <span className="font-medium">
                        {formatMetricCell(row.primary.value, row.primary.unit)}
                      </span>
                      <MetricStatusBadge state={row.primary.status} />
                    </div>
                    <div className="mt-0.5 text-[10px] text-text-secondary">
                      {row.primary.name}
                    </div>
                    {row.net_per_dollar !== null && (
                      <div className="text-[10px] text-text-secondary">
                        Historical net per $1 · {row.net_per_dollar.toFixed(4)}
                      </div>
                    )}
                  </TableCell>
                  <TableCell className="font-mono text-[11px] tabular-nums">
                    <div className="flex items-center gap-1.5">
                      <span>
                        {formatMetricCell(
                          row.secondary.value,
                          row.secondary.unit,
                        )}
                      </span>
                      <MetricStatusBadge state={row.secondary.status} />
                    </div>
                    <div className="mt-0.5 text-[10px] text-text-secondary">
                      {row.secondary.operator} {row.secondary.limit}% ·{" "}
                      {formatBooleanState(row.secondary.meets_limit)}
                    </div>
                    <div className="text-[10px] text-text-secondary">
                      Counts: {formatCount(row.secondary.numerator)} /{" "}
                      {formatCount(row.secondary.denominator)}
                      {row.secondary.window_days !== null
                        ? ` (${row.secondary.window_days}d)`
                        : ""}
                    </div>
                    {(row.secondary.best_case_pct !== null &&
                      row.secondary.best_case_pct !== undefined) ||
                    (row.secondary.worst_case_pct !== null &&
                      row.secondary.worst_case_pct !== undefined) ? (
                      <div className="text-[10px] text-text-secondary">
                        Bounds: {formatPct(row.secondary.best_case_pct)} to{" "}
                        {formatPct(row.secondary.worst_case_pct)}
                      </div>
                    ) : null}
                  </TableCell>
                  <TableCell className="font-mono text-[10px] text-text-secondary tabular-nums">
                    <div>
                      Imp {formatCount(row.impressions)} · Clk{" "}
                      {formatCount(row.clicks)} · CTR {formatPct(row.ctr_pct)}
                    </div>
                    {Object.entries(row.funnel).map(([k, v]) => (
                      <div key={k}>
                        {k}: {formatCount(v)} (
                        {formatPct(row.conversion_pct[k] ?? null)})
                      </div>
                    ))}
                    {row.review_margin_pp !== null && (
                      <div>Margin: {row.review_margin_pp} pp</div>
                    )}
                    {row.allowed_numerator !== null && (
                      <div>
                        Required count boundary{" "}
                        {formatCount(row.allowed_numerator)}
                      </div>
                    )}
                  </TableCell>
                  <TableCell>
                    <div className="flex max-w-[180px] flex-wrap gap-1">
                      {row.evidence.map((id) => (
                        <button
                          key={id}
                          type="button"
                          onClick={() => onInspectEvidence(id)}
                          className="rounded border border-border bg-surface-secondary px-1.5 py-0.5 font-mono text-[10px] text-text-primary hover:bg-muted"
                        >
                          {id}
                        </button>
                      ))}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Historical Spend vs. Available Cap / Quote</CardTitle>
          <CardDescription>
            Placement comparison across historical delivery spend and rollout
            capacity
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={chartData}
                margin={{ top: 8, right: 8, left: -12, bottom: 0 }}
              >
                <CartesianGrid
                  stroke="var(--chart-grid)"
                  strokeDasharray="3 3"
                  vertical={false}
                />
                <XAxis
                  dataKey="label"
                  tick={{ fill: "var(--text-secondary)", fontSize: 10 }}
                  axisLine={{ stroke: "var(--border)" }}
                />
                <YAxis
                  tick={{ fill: "var(--text-secondary)", fontSize: 10 }}
                  axisLine={{ stroke: "var(--border)" }}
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
                <Bar
                  dataKey="historicalSpend"
                  name="Historical Spend (USD)"
                  fill="var(--chart-2)"
                />
                <Bar
                  dataKey="availableOrQuote"
                  name="Cap Room / Quote (USD)"
                  fill="var(--chart-1)"
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
