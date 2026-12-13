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
import { formatBooleanState, formatCount, formatUsd } from "@/lib/utils";
import type { Graph } from "@/types/api";

export function ScopesAndLimitsSection({ graph }: { graph: Graph }) {
  const scopes = Object.values(graph.scopes);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>
            Scopes & Placement Eligibility ({scopes.length})
          </CardTitle>
          <CardDescription>
            Client and peer scopes admitted for {graph.request.case_id}
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {scopes.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="No scopes"
                description="No scopes found for this case."
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Scope ID</TableHead>
                  <TableHead>Market</TableHead>
                  <TableHead>Audience & Demographics</TableHead>
                  <TableHead>Placement</TableHead>
                  <TableHead>Eligible</TableHead>
                  <TableHead className="text-right">Scope Max Spend</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {scopes.map((s) => (
                  <TableRow key={s.scope_id}>
                    <TableCell className="font-mono font-medium">
                      {s.scope_id}
                      {s.case_id === null && (
                        <Badge variant="outline" className="ml-1.5">
                          PEER
                        </Badge>
                      )}
                    </TableCell>
                    <TableCell>
                      {s.region ? `${s.region}, ${s.country}` : s.country}
                    </TableCell>
                    <TableCell className="text-text-secondary">
                      {s.audience} · lang:{s.language ?? "null"} · age:
                      {s.age_band ?? "null"}
                    </TableCell>
                    <TableCell className="font-mono text-[11px] text-text-secondary">
                      {s.platform} / {s.channel} · {s.device ?? "any"} (
                      {s.os ?? "any"})
                    </TableCell>
                    <TableCell className="font-mono text-[11px]">
                      {formatBooleanState(s.eligible)}
                    </TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {s.max_spend_usd !== null
                        ? formatUsd(s.max_spend_usd)
                        : "null"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>
            Ad Spend & Capacity Limits ({graph.limits.length})
          </CardTitle>
          <CardDescription>
            Limits reported and effective by historical cutoff{" "}
            {graph.request.as_of}
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {graph.limits.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="No active ad limits"
                description="No ad-specific spend or capacity caps apply by this case's cutoff."
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Limit ID</TableHead>
                  <TableHead>Ad / Scope</TableHead>
                  <TableHead>Max Spend</TableHead>
                  <TableHead>Remaining Cap</TableHead>
                  <TableHead>Effective / Reported</TableHead>
                  <TableHead>Reason</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {graph.limits.map((lim) => (
                  <TableRow key={lim.limit_id}>
                    <TableCell className="font-mono">{lim.limit_id}</TableCell>
                    <TableCell className="font-mono text-text-secondary">
                      {lim.ad_id} · {lim.scope_id}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {lim.max_spend_usd !== null
                        ? formatUsd(lim.max_spend_usd)
                        : "null"}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {formatCount(lim.remaining_capacity)}
                    </TableCell>
                    <TableCell className="font-mono text-[11px] text-text-secondary">
                      eff {lim.effective_on} · rep {lim.reported_on}
                    </TableCell>
                    <TableCell>{lim.reason}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export function DeliveriesAndReportsSection({ graph }: { graph: Graph }) {
  const deliveries = Object.values(graph.deliveries);

  if (deliveries.length === 0) {
    return (
      <EmptyState
        title="No historical deliveries"
        description="No delivery records were found in scope by the cutoff."
      />
    );
  }

  return (
    <div className="space-y-4">
      {deliveries.map((deliv) => {
        const ad = graph.ads[deliv.ad_id];
        const scope = graph.scopes[deliv.scope_id];
        const outcomes = graph.outcomes.filter(
          (o) => o.delivery_id === deliv.delivery_id,
        );
        const reviews = graph.reviews.filter(
          (r) => r.delivery_id === deliv.delivery_id,
        );

        return (
          <Card key={deliv.delivery_id}>
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle>{deliv.delivery_id}</CardTitle>
                  <Badge>{deliv.ad_id}</Badge>
                  <Badge variant="outline">{deliv.scope_id}</Badge>
                  {ad?.ad_source === "peer" && (
                    <Badge variant="outline">PEER</Badge>
                  )}
                </div>
                <CardDescription>
                  Date: {deliv.delivery_date} ·{" "}
                  {scope
                    ? `${scope.region ?? scope.country} (${scope.channel})`
                    : ""}
                </CardDescription>
              </div>
              <div className="font-mono text-xs tabular-nums">
                Hist Spend: <strong>{formatUsd(deliv.spend_usd)}</strong> · Imp{" "}
                {formatCount(deliv.impressions)} · Clk{" "}
                {formatCount(deliv.clicks)} · Starts{" "}
                {formatCount(deliv.video_starts)}
              </div>
            </CardHeader>
            <CardContent className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="space-y-2">
                <h4 className="text-xs font-medium text-text-secondary">
                  Outcome & funnel snapshots ({outcomes.length})
                </h4>
                {outcomes.length === 0 ? (
                  <p className="text-xs text-text-secondary">
                    No outcome snapshots.
                  </p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Report</TableHead>
                        <TableHead>Event (Stage)</TableHead>
                        <TableHead>Count</TableHead>
                        <TableHead>Dates</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {outcomes.map((o) => (
                        <TableRow key={o.report_id}>
                          <TableCell className="font-mono text-[11px]">
                            {o.report_id}
                          </TableCell>
                          <TableCell className="font-mono text-[11px]">
                            {o.event}{" "}
                            <span className="text-text-secondary">
                              ({o.stage})
                            </span>
                          </TableCell>
                          <TableCell className="font-mono tabular-nums">
                            {formatCount(o.count)}
                          </TableCell>
                          <TableCell className="font-mono text-[10px] text-text-secondary">
                            rep {o.reported_on} · set {o.settles_on ?? "null"}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </div>

              <div className="space-y-2">
                <h4 className="text-xs font-medium text-text-secondary">
                  Secondary metric snapshots ({reviews.length})
                </h4>
                {reviews.length === 0 ? (
                  <p className="text-xs text-text-secondary">
                    No secondary snapshots.
                  </p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Report</TableHead>
                        <TableHead>Metric</TableHead>
                        <TableHead>Num / Denom</TableHead>
                        <TableHead>Window / Dates</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {reviews.map((r) => (
                        <TableRow key={r.report_id}>
                          <TableCell className="font-mono text-[11px]">
                            {r.report_id}
                          </TableCell>
                          <TableCell className="font-mono text-[11px]">
                            {r.metric}
                          </TableCell>
                          <TableCell className="font-mono tabular-nums">
                            {formatCount(r.numerator)} /{" "}
                            {formatCount(r.denominator)}
                          </TableCell>
                          <TableCell className="font-mono text-[10px] text-text-secondary">
                            {r.window_days}d · rep {r.reported_on} · set{" "}
                            {r.settles_on ?? "null"}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </div>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
