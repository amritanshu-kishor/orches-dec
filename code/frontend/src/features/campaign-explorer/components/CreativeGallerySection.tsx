import { useState } from "react";
import { PlayCircle } from "lucide-react";
import { MediaAssetView } from "@/components/shared/MediaAssetView";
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
import { formatCount, formatMsRange } from "@/lib/utils";
import type { CaseEvidence } from "@/types/api";

export function CreativeGallerySection({
  caseId,
  evidence,
}: {
  caseId: string;
  evidence: CaseEvidence;
}) {
  const [seekTarget, setSeekTarget] = useState<{
    adId: string;
    ms: number;
  } | null>(null);
  const ads = Object.values(evidence.graph.ads);
  const deliveries = Object.values(evidence.graph.deliveries);

  if (ads.length === 0) {
    return (
      <EmptyState
        title="No creatives in case scope"
        description="No client or peer advertisements were linked to this case's evidence graph."
      />
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      {ads.map((ad) => {
        const assets = evidence.media[ad.ad_id] ?? [];
        const adDeliveries = deliveries.filter((d) => d.ad_id === ad.ad_id);
        const adSegments = evidence.graph.segments.filter((s) =>
          adDeliveries.some((d) => d.delivery_id === s.delivery_id),
        );
        const hasVideo = assets.some((a) => a.content_type === "video/mp4");
        const activeSeekMs =
          seekTarget?.adId === ad.ad_id ? seekTarget.ms : null;

        return (
          <Card key={ad.ad_id}>
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle>{ad.ad_id}</CardTitle>
                  <Badge
                    variant={ad.ad_source === "peer" ? "outline" : "solid"}
                  >
                    {ad.ad_source}
                  </Badge>
                  <span className="text-xs text-text-secondary">
                    {ad.brand}
                  </span>
                </div>
                <CardDescription>
                  CTA: {ad.cta ?? "none"} · Deliveries:{" "}
                  {adDeliveries.map((d) => d.delivery_id).join(", ") || "none"}
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              <MediaAssetView
                caseId={caseId}
                adId={ad.ad_id}
                assets={assets}
                seekMs={activeSeekMs}
                onClearSeek={() => setSeekTarget(null)}
              />

              <div className="space-y-1 rounded-md border border-border bg-surface-secondary p-3 text-xs">
                <div className="font-mono text-[11px] text-text-secondary">
                  Ad copy
                </div>
                <p className="leading-relaxed text-text-primary">
                  {ad.ad_copy ?? "No ad copy provided."}
                </p>
              </div>

              {adSegments.length > 0 && (
                <div className="space-y-2 border-t border-border pt-3">
                  <div className="text-xs font-medium text-text-secondary">
                    Video segment timeline ({adSegments.length})
                  </div>
                  <div className="space-y-1.5">
                    {adSegments.map((seg) => (
                      <div
                        key={seg.segment_report_id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-bg px-2.5 py-2 font-mono text-[11px]"
                      >
                        <div className="space-y-0.5">
                          <div className="text-text-primary">
                            {seg.segment_report_id} ·{" "}
                            {formatMsRange(
                              seg.segment_start_ms,
                              seg.segment_end_ms,
                            )}
                          </div>
                          <div className="text-[10px] text-text-secondary">
                            {seg.delivery_id} · Starts{" "}
                            {formatCount(seg.playbacks_at_start)} → Ends{" "}
                            {formatCount(seg.playbacks_at_end)} · CTA clicks:{" "}
                            {formatCount(seg.cta_clicks)} · Reported{" "}
                            {seg.reported_on}
                          </div>
                        </div>
                        {hasVideo && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() =>
                              setSeekTarget({
                                adId: ad.ad_id,
                                ms: seg.segment_start_ms,
                              })
                            }
                          >
                            <PlayCircle className="h-3.5 w-3.5" />
                            Seek {(seg.segment_start_ms / 1000).toFixed(1)}s
                          </Button>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
