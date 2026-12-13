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
import { formatUsd } from "@/lib/utils";
import type { Graph, Plan } from "@/types/api";

export function AllocationsSection({
  plan,
  graph,
}: {
  plan: Plan;
  graph: Graph;
}) {
  const allocatedTotal = plan.allocations_json.reduce(
    (s, a) => s + a.allocation_usd,
    0,
  );
  const chartData = [
    ...plan.allocations_json.map((a) => ({
      name: `${a.ad_variant_id} (${a.scope.scope_id})`,
      amount: a.allocation_usd,
      kind: "Allocated",
    })),
    {
      name: "Unallocated Held",
      amount: plan.unallocated_budget_usd,
      kind: "Held",
    },
  ];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>Recommended Allocations</CardTitle>
              <CardDescription>
                Proposed spending from the available budget
              </CardDescription>
            </div>
            <div className="flex items-center gap-2 font-mono text-xs">
              <Badge variant="solid">
                Allocated: {formatUsd(allocatedTotal)}
              </Badge>
              <Badge variant="outline">
                Held: {formatUsd(plan.unallocated_budget_usd)}
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {plan.allocations_json.length === 0 ? (
              <div className="p-4">
                <EmptyState
                  title="No new spending"
                  description={`All ${formatUsd(plan.unallocated_budget_usd)} remains unallocated. See the placement decisions below.`}
                />
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Ad Variant</TableHead>
                    <TableHead>Scope ID</TableHead>
                    <TableHead>Market / Channel</TableHead>
                    <TableHead className="text-right">
                      Allocation (USD)
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {plan.allocations_json.map((alloc) => {
                    const scope = graph.scopes[alloc.scope.scope_id];
                    const ad = graph.ads[alloc.ad_variant_id];
                    return (
                      <TableRow
                        key={`${alloc.ad_variant_id}-${alloc.scope.scope_id}`}
                      >
                        <TableCell className="font-mono font-medium">
                          {alloc.ad_variant_id}
                          {ad && (
                            <span className="ml-2 text-[11px] font-normal text-text-secondary">
                              {ad.brand}
                            </span>
                          )}
                        </TableCell>
                        <TableCell className="font-mono text-text-secondary">
                          {alloc.scope.scope_id}
                        </TableCell>
                        <TableCell className="text-text-secondary">
                          {scope
                            ? `${scope.region ?? scope.country} · ${scope.platform}/${scope.channel} · ${scope.audience}`
                            : "—"}
                        </TableCell>
                        <TableCell className="text-right font-mono font-semibold tabular-nums">
                          {formatUsd(alloc.allocation_usd)}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Budget Split</CardTitle>
            <CardDescription>
              Total budget {formatUsd(graph.request.budget_usd)}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={chartData}
                  layout="vertical"
                  margin={{ top: 4, right: 12, left: 8, bottom: 4 }}
                >
                  <CartesianGrid
                    stroke="var(--chart-grid)"
                    strokeDasharray="3 3"
                    horizontal={false}
                  />
                  <XAxis
                    type="number"
                    tick={{ fill: "var(--text-secondary)", fontSize: 10 }}
                    axisLine={{ stroke: "var(--border)" }}
                  />
                  <YAxis
                    type="category"
                    dataKey="name"
                    width={110}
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
                  <Bar dataKey="amount" name="USD" fill="var(--chart-1)" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Decision Rationale</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="whitespace-pre-wrap text-xs leading-relaxed text-text-primary">
            {plan.rationale}
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
