import { MediaAssetView } from "@/components/shared/MediaAssetView";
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
import {
  formatBooleanState,
  formatCount,
  formatMsRange,
  formatUsd,
} from "@/lib/utils";
import type {
  AssetLink,
  Comparison,
  CreativeRecommendation,
  DeliveryInspection,
  Graph,
} from "@/types/api";

function Sources({
  ids,
  inspect,
}: {
  ids: string[];
  inspect: (id: string) => void;
}) {
  if (!ids.length) return null;
  return (
    <details>
      <summary className="cursor-pointer text-xs">
        Supporting evidence ({ids.length})
      </summary>
      <div className="flex flex-wrap gap-2 pt-2">
        {ids.map((id) => (
          <button
            key={id}
            type="button"
            className="font-mono text-xs underline"
            onClick={() => inspect(id)}
          >
            {id}
          </button>
        ))}
      </div>
    </details>
  );
}

export function CreativeComparisonsSection({
  caseId,
  graph,
  inspections,
  mediaMap,
  recommendations,
  comparisons,
  onInspectEvidence,
}: {
  caseId: string;
  graph: Graph;
  inspections: Record<string, DeliveryInspection>;
  mediaMap: Record<string, AssetLink[]>;
  recommendations: CreativeRecommendation[];
  comparisons: Comparison[];
  onInspectEvidence: (sourceId: string) => void;
}) {
  const analyzed = comparisons.filter((c) => c.status === "analyzed");
  const proposed = comparisons.filter((c) => c.status === "proposed");
  const inspectionEntries = Object.entries(inspections);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>
            Creative Recommendations ({recommendations.length})
          </CardTitle>
          <CardDescription>
            Edits, keeps, and new creative briefs backed by trace evidence
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {recommendations.length === 0 ? (
            <EmptyState
              title="No creative recommendations"
              description="No creative edits or new creative briefs were returned for this case."
            />
          ) : (
            recommendations.map((rec, idx) => (
              <div
                key={`${rec.ad_variant_id ?? "new"}-${rec.element}-${idx}`}
                className="space-y-2 rounded-md border border-border bg-surface-secondary p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="solid">
                      {rec.ad_variant_id ?? "New creative brief"}
                    </Badge>
                    <Badge>{rec.element}</Badge>
                    {rec.reference && (
                      <span className="font-mono text-[11px] text-text-secondary">
                        Ref: {rec.reference}
                      </span>
                    )}
                  </div>
                  <Sources ids={rec.evidence} inspect={onInspectEvidence} />
                </div>
                <p className="text-xs leading-relaxed text-text-primary">
                  {rec.proposed_change}
                </p>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <details>
        <summary className="cursor-pointer text-sm">
          Inspect served media and clearance
        </summary>
        <Card>
          <CardHeader>
            <CardTitle>
              Creative Inspections & Linked Media ({inspectionEntries.length})
            </CardTitle>
            <CardDescription>
              Delivery-level creative clearance, language, verified cues, and
              original assets
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {inspectionEntries.length === 0 ? (
              <EmptyState
                title="No delivery inspections"
                description="No creative deliveries were attached to this trace."
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                {inspectionEntries.map(([deliveryId, insp]) => {
                  const delivery = graph.deliveries[deliveryId];
                  const ad = delivery ? graph.ads[delivery.ad_id] : undefined;
                  const assets = ad ? (mediaMap[ad.ad_id] ?? []) : [];

                  return (
                    <div
                      key={deliveryId}
                      className="space-y-3 rounded-md border border-border bg-surface-secondary p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-semibold">
                            {deliveryId}
                          </span>
                          {ad && <Badge>{ad.ad_id}</Badge>}
                          {ad?.ad_source === "peer" && (
                            <Badge variant="outline">PEER</Badge>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={insp.eligible ? "solid" : "outline"}>
                            {insp.eligible ? "Clearance OK" : "Blocked"}
                          </Badge>
                          <Badge variant="muted">{insp.copy_language}</Badge>
                        </div>
                      </div>

                      {ad && (
                        <MediaAssetView
                          caseId={caseId}
                          adId={ad.ad_id}
                          assets={assets}
                        />
                      )}

                      {ad && (
                        <div className="space-y-1 rounded border border-border bg-bg p-2.5 text-xs">
                          <div className="font-mono text-[11px] text-text-secondary">
                            {ad.brand} · CTA: {ad.cta ?? "none"}
                          </div>
                          <p className="text-text-primary">
                            {ad.ad_copy ?? "No ad copy recorded."}
                          </p>
                        </div>
                      )}

                      <div className="space-y-1 text-xs">
                        <div className="font-mono text-[11px] text-text-secondary">
                          Visible content & played window
                        </div>
                        <p className="text-text-secondary">
                          {insp.visible || "—"}
                        </p>
                        {insp.clearance && (
                          <div className="font-mono text-[11px] text-text-secondary">
                            Rule: {insp.clearance}
                          </div>
                        )}
                        {insp.clearance_failures.length > 0 && (
                          <div className="rounded border border-border bg-bg px-2.5 py-1.5 font-mono text-[11px] text-text-primary">
                            Clearance failures:{" "}
                            {insp.clearance_failures.join("; ")}
                          </div>
                        )}
                      </div>

                      {insp.assets.length > 0 && (
                        <div className="space-y-1.5 border-t border-border pt-2 font-mono text-[10px] text-text-secondary">
                          {insp.assets.map((asset, idx) => (
                            <div
                              key={`${asset.sha256}-${idx}`}
                              className="space-y-0.5"
                            >
                              <div>
                                #{idx} · {asset.width}×{asset.height} · sha256:
                                {asset.sha256.slice(0, 12)}…
                              </div>
                              {Object.entries(asset.cues).map(([ms, desc]) => (
                                <div
                                  key={ms}
                                  className="pl-2 text-text-primary"
                                >
                                  • {ms} ms ({(Number(ms) / 1000).toFixed(1)}s):{" "}
                                  {desc}
                                </div>
                              ))}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>
      </details>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Completed A/B Comparisons ({analyzed.length})</CardTitle>
            <CardDescription>
              Recorded experiments, findings and limits on interpretation
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {analyzed.length === 0 ? (
              <EmptyState
                title="No completed A/B tests"
                description="No analyzed comparison exists for this case by the cutoff."
              />
            ) : (
              analyzed.map((comp, idx) => {
                const armRows = graph.arms.filter(
                  (a) => a.comparison_id === comp.comparison_id,
                );
                return (
                  <div
                    key={comp.comparison_id ?? idx}
                    className="space-y-2 rounded-md border border-border bg-surface-secondary p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Badge variant="solid">{comp.comparison_id}</Badge>
                      <Sources
                        ids={comp.evidence}
                        inspect={onInspectEvidence}
                      />
                    </div>
                    <div className="font-mono text-[11px] text-text-secondary">
                      Arms: {comp.arms.join(" vs ")}
                    </div>
                    <div className="text-[11px] text-text-secondary">
                      <strong className="text-text-primary">Varied:</strong>{" "}
                      {comp.varied.join(", ")} ·{" "}
                      <strong className="text-text-primary">Fixed:</strong>{" "}
                      {comp.held_fixed.join(", ")}
                    </div>
                    <p className="leading-relaxed text-text-primary">
                      {comp.finding}
                    </p>
                    {armRows.length > 0 && (
                      <div className="space-y-1 border-t border-border pt-2 font-mono text-[10px] text-text-secondary">
                        {armRows.map((a) => (
                          <div key={`${a.arm_id}-${a.delivery_id}`}>
                            {a.arm_id} → {a.delivery_id} ({a.assignment_method},
                            reported {a.reported_on})
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Proposed Experiments ({proposed.length})</CardTitle>
            <CardDescription>
              Follow-up test designs, switch rules, and feasibility
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {proposed.length === 0 ? (
              <EmptyState
                title="No proposed follow-up tests"
                description="The agent returned no follow-up proposal."
              />
            ) : (
              proposed.map((comp, idx) => (
                <div
                  key={idx}
                  className="space-y-3 rounded-md border border-border bg-surface-secondary p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Badge variant="outline">PROPOSED TEST</Badge>
                    <Sources ids={comp.evidence} inspect={onInspectEvidence} />
                  </div>
                  <div className="font-mono text-[11px] text-text-secondary">
                    <p>
                      <strong>Control</strong> · {comp.arms[0]}
                    </p>
                    <p>
                      <strong>Variation</strong> ·{" "}
                      {comp.arms.slice(1).join(" / ")}
                    </p>
                  </div>
                  <div className="text-[11px] text-text-secondary">
                    <strong className="text-text-primary">Varied:</strong>{" "}
                    {comp.varied.join(", ")} ·{" "}
                    <strong className="text-text-primary">Fixed:</strong>{" "}
                    {comp.held_fixed.join(", ")}
                  </div>
                  <p className="leading-relaxed text-text-primary">
                    <strong>Decision rule:</strong> {comp.decision_rule}
                  </p>

                  {
                    <div className="grid grid-cols-2 gap-2 rounded border border-border bg-bg p-2 font-mono text-[11px]">
                      <div>Est. Cost: {formatUsd(comp.estimated_cost_usd)}</div>
                      <div>
                        Available: {formatUsd(comp.available_for_test_usd)}
                      </div>
                      <div>
                        Fits Budget: {formatBooleanState(comp.fits_budget)}
                      </div>
                      <div>
                        Fits Deadline: {formatBooleanState(comp.fits_deadline)}
                      </div>
                    </div>
                  }

                  {comp.slots && comp.slots.length > 0 && (
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Slot</TableHead>
                          <TableHead>Cost / Avail</TableHead>
                          <TableHead>Schedule</TableHead>
                          <TableHead>Checks</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {comp.slots.map((slot) => (
                          <TableRow key={slot.name}>
                            <TableCell className="font-mono">
                              {slot.name}
                              {slot.recommended && (
                                <Badge variant="solid" className="ml-1.5">
                                  REC
                                </Badge>
                              )}
                            </TableCell>
                            <TableCell className="font-mono text-[11px]">
                              {formatUsd(slot.estimated_cost_usd)} /{" "}
                              {formatUsd(slot.available_for_test_usd)}
                            </TableCell>
                            <TableCell className="font-mono text-[10px] text-text-secondary">
                              {slot.start ?? "—"} → {slot.result_date ?? "—"}{" "}
                              (due {slot.deadline ?? "—"})
                            </TableCell>
                            <TableCell className="font-mono text-[10px]">
                              Budget {formatBooleanState(slot.fits_budget)} ·
                              Inventory{" "}
                              {formatBooleanState(slot.fits_inventory)} ·
                              Deadline {formatBooleanState(slot.fits_deadline)}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  )}
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      {graph.segments.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>
              Video Segment Metrics ({graph.segments.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Segment ID</TableHead>
                  <TableHead>Delivery</TableHead>
                  <TableHead>Window (ms / s)</TableHead>
                  <TableHead>Start → End Playbacks</TableHead>
                  <TableHead>CTA Clicks</TableHead>
                  <TableHead>Reported On</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {graph.segments.map((seg) => (
                  <TableRow key={seg.segment_report_id}>
                    <TableCell className="font-mono">
                      {seg.segment_report_id}
                    </TableCell>
                    <TableCell className="font-mono text-text-secondary">
                      {seg.delivery_id}
                    </TableCell>
                    <TableCell className="font-mono">
                      {formatMsRange(seg.segment_start_ms, seg.segment_end_ms)}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {formatCount(seg.playbacks_at_start)} →{" "}
                      {formatCount(seg.playbacks_at_end)}
                    </TableCell>
                    <TableCell className="font-mono tabular-nums">
                      {formatCount(seg.cta_clicks)}
                    </TableCell>
                    <TableCell className="font-mono text-text-secondary">
                      {seg.reported_on}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
