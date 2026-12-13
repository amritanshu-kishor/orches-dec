import { useEffect, useRef, useState } from "react";
import {
  FileText,
  Film,
  ImageOff,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/services/api/endpoints";
import type { AssetLink } from "@/types/api";

export function MediaAssetView({
  caseId,
  adId,
  assets,
  seekMs,
  onClearSeek,
}: {
  caseId: string;
  adId: string;
  assets: AssetLink[];
  seekMs?: number | null;
  onClearSeek?: () => void;
}) {
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [loadError, setLoadError] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    setSelectedIndex(0);
    setLoadError(false);
  }, [caseId, adId]);

  useEffect(() => {
    setLoadError(false);
  }, [selectedIndex]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || seekMs === null || seekMs === undefined) return;
    const targetSec = seekMs / 1000;
    const seek = () => {
      video.currentTime = targetSec;
    };
    if (video.readyState >= 1) {
      seek();
    } else {
      video.addEventListener("loadedmetadata", seek, { once: true });
    }
  }, [seekMs]);

  if (assets.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center gap-1.5 rounded-md border border-dashed border-border bg-surface-secondary px-4 py-8 text-center">
        <FileText className="h-5 w-5 text-text-secondary" />
        <span className="text-xs font-medium text-text-primary">
          Text-only creative
        </span>
        <span className="text-[11px] text-text-secondary">
          No visual or video asset attached
        </span>
      </div>
    );
  }

  const clampedIndex = Math.min(selectedIndex, assets.length - 1);
  const current = assets[clampedIndex];
  if (!current) return null;
  const src = api.getMediaUrl(caseId, adId, current.index);

  return (
    <div className="space-y-2">
      <div className="overflow-hidden rounded-md border border-border bg-bg">
        {loadError ? (
          <div className="flex flex-col items-center justify-center gap-1.5 px-4 py-10 text-center">
            <ImageOff className="h-5 w-5 text-text-secondary" />
            <span className="text-xs font-medium text-text-primary">
              Media asset unavailable
            </span>
            <span className="font-mono text-[11px] text-text-secondary">
              {adId} · asset #{current.index} ({current.content_type})
            </span>
          </div>
        ) : current.content_type === "image/jpeg" ? (
          <img
            src={src}
            alt={`${adId} creative asset ${current.index}`}
            className="max-h-72 w-full object-contain"
            onError={() => setLoadError(true)}
          />
        ) : (
          <video
            ref={videoRef}
            key={src}
            src={src}
            controls
            preload="metadata"
            className="max-h-72 w-full bg-black"
            onError={() => setLoadError(true)}
          />
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-text-secondary">
        <div className="flex items-center gap-1.5 font-mono">
          {current.content_type === "video/mp4" && (
            <Film className="h-3.5 w-3.5" />
          )}
          <span>
            Asset {clampedIndex + 1}/{assets.length} · {current.content_type}
          </span>
          {seekMs !== null &&
            seekMs !== undefined &&
            current.content_type === "video/mp4" && (
              <button
                type="button"
                onClick={onClearSeek}
                className="rounded border border-border bg-surface-secondary px-1.5 py-0.5 text-[10px] text-text-primary hover:bg-muted"
              >
                Seeked to {seekMs} ms ({(seekMs / 1000).toFixed(2)}s) ×
              </button>
            )}
        </div>

        {assets.length > 1 && (
          <div className="flex items-center gap-1">
            <Button
              variant="outline"
              size="sm"
              aria-label="Previous asset"
              disabled={clampedIndex === 0}
              onClick={() => setSelectedIndex((prev) => Math.max(0, prev - 1))}
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </Button>
            <Button
              variant="outline"
              size="sm"
              aria-label="Next asset"
              disabled={clampedIndex >= assets.length - 1}
              onClick={() =>
                setSelectedIndex((prev) =>
                  Math.min(assets.length - 1, prev + 1),
                )
              }
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
