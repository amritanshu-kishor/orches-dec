import { Drawer } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/badge";
import { formatCount, formatMsRange, formatUsd } from "@/lib/utils";
import type { EvidenceRef, Graph } from "@/types/api";
import { EmptyState } from "./StateViews";

interface ResolvedRecord {
  kind: string;
  id: string;
  data: unknown;
}

function resolveFromGraph(graph: Graph, sourceId: string): ResolvedRecord[] {
  const matches: ResolvedRecord[] = [];
  if (graph.scopes[sourceId]) {
    matches.push({ kind: "scope", id: sourceId, data: graph.scopes[sourceId] });
  }
  if (graph.ads[sourceId]) {
    matches.push({ kind: "ad", id: sourceId, data: graph.ads[sourceId] });
  }
  if (graph.deliveries[sourceId]) {
    matches.push({
      kind: "delivery",
      id: sourceId,
      data: graph.deliveries[sourceId],
    });
  }
  for (const o of graph.outcomes) {
    if (o.report_id === sourceId || o.delivery_id === sourceId) {
      matches.push({ kind: "outcome_report", id: o.report_id, data: o });
    }
  }
  for (const r of graph.reviews) {
    if (r.report_id === sourceId || r.delivery_id === sourceId) {
      matches.push({ kind: "secondary_report", id: r.report_id, data: r });
    }
  }
  for (const l of graph.limits) {
    if (
      l.limit_id === sourceId ||
      l.ad_id === sourceId ||
      l.scope_id === sourceId
    ) {
      matches.push({ kind: "ad_limit", id: l.limit_id, data: l });
    }
  }
  for (const a of graph.arms) {
    if (
      a.comparison_id === sourceId ||
      a.delivery_id === sourceId ||
      a.arm_id === sourceId
    ) {
      matches.push({
        kind: "ab_arm",
        id: `${a.comparison_id}/${a.arm_id}`,
        data: a,
      });
    }
  }
  for (const s of graph.segments) {
    if (s.segment_report_id === sourceId || s.delivery_id === sourceId) {
      matches.push({
        kind: "video_segment",
        id: s.segment_report_id,
        data: {
          ...s,
          range: formatMsRange(s.segment_start_ms, s.segment_end_ms),
        },
      });
    }
  }
  if (graph.brief.campaign_id === sourceId || graph.brief.file === sourceId) {
    matches.push({
      kind: "campaign_brief",
      id: graph.brief.campaign_id,
      data: graph.brief,
    });
  }
  if (graph.request.case_id === sourceId) {
    matches.push({
      kind: "request",
      id: graph.request.case_id,
      data: {
        ...graph.request,
        budget: formatUsd(graph.request.budget_usd),
      },
    });
  }
  return matches;
}

export function EvidenceDrawer({
  open,
  onClose,
  graph,
  evidenceRefs,
  selectedSourceId,
  onSelectSourceId,
}: {
  open: boolean;
  onClose: () => void;
  graph: Graph | null;
  evidenceRefs: EvidenceRef[];
  selectedSourceId: string | null;
  onSelectSourceId: (sourceId: string | null) => void;
}) {
  const activeRef = selectedSourceId
    ? (evidenceRefs.find((r) => r.source_id === selectedSourceId) ?? null)
    : null;
  const resolved =
    graph && selectedSourceId ? resolveFromGraph(graph, selectedSourceId) : [];

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title="Evidence Inspector"
      subtitle={
        graph
          ? `Trace graph · ${graph.request.case_id} (cutoff ${graph.request.as_of})`
          : "No active trace graph"
      }
    >
      {!graph ? (
        <EmptyState
          title="No trace loaded"
          description="Execute or open a decision trace to inspect its scoped evidence graph."
        />
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-2 rounded-md border border-border bg-surface-secondary p-3 font-mono text-[11px]">
            <div>Scopes: {formatCount(Object.keys(graph.scopes).length)}</div>
            <div>Ads: {formatCount(Object.keys(graph.ads).length)}</div>
            <div>
              Deliveries: {formatCount(Object.keys(graph.deliveries).length)}
            </div>
            <div>Outcomes: {formatCount(graph.outcomes.length)}</div>
            <div>Reviews: {formatCount(graph.reviews.length)}</div>
            <div>Limits: {formatCount(graph.limits.length)}</div>
          </div>

          {selectedSourceId && (
            <div className="space-y-2 rounded-md border border-border bg-surface-secondary p-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Badge variant="solid">{selectedSourceId}</Badge>
                  {activeRef && (
                    <span className="font-mono text-[11px] text-text-secondary">
                      {activeRef.source}
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => onSelectSourceId(null)}
                  className="text-[11px] text-text-secondary underline hover:text-text-primary"
                >
                  Show all citations
                </button>
              </div>
              {activeRef && (
                <p className="text-xs text-text-primary">{activeRef.detail}</p>
              )}
              {resolved.length === 0 ? (
                <p className="text-[11px] text-text-secondary">
                  Citation prose is grounded in the trace provenance summary; no
                  standalone SQLite row matches ID{" "}
                  <code className="font-mono">{selectedSourceId}</code>.
                </p>
              ) : (
                <div className="space-y-2">
                  {resolved.map((rec, idx) => (
                    <div
                      key={`${rec.kind}-${rec.id}-${idx}`}
                      className="rounded border border-border bg-bg p-2.5"
                    >
                      <div className="mb-1 flex items-center gap-2">
                        <Badge>{rec.kind}</Badge>
                        <span className="font-mono text-[11px] text-text-secondary">
                          {rec.id}
                        </span>
                      </div>
                      <pre className="overflow-x-auto font-mono text-[11px] text-text-primary">
                        {JSON.stringify(rec.data, null, 2)}
                      </pre>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="space-y-2">
            <h4 className="text-xs font-medium text-text-secondary">
              Citations in this decision ({evidenceRefs.length})
            </h4>
            {evidenceRefs.length === 0 ? (
              <p className="text-xs text-text-secondary">
                No citations recorded.
              </p>
            ) : (
              <div className="divide-y divide-border rounded-md border border-border">
                {evidenceRefs.map((ref) => (
                  <button
                    key={`${ref.source_id}-${ref.source}`}
                    type="button"
                    onClick={() => onSelectSourceId(ref.source_id)}
                    className="flex w-full flex-col gap-1 px-3 py-2.5 text-left transition-colors hover:bg-surface-secondary"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-medium text-text-primary">
                        {ref.source_id}
                      </span>
                      <span className="truncate font-mono text-[10px] text-text-secondary">
                        {ref.source}
                      </span>
                    </div>
                    <p className="text-xs text-text-secondary">{ref.detail}</p>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </Drawer>
  );
}
