import { useEffect, useRef, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { CampaignEntry } from "@/types/api";

const modes = ["All", "Scored", "Samples"] as const;
type Mode = (typeof modes)[number];

export function CampaignDistributionChart({
  campaigns,
  motion,
}: {
  campaigns: CampaignEntry[];
  motion: boolean;
}) {
  const [mode, setMode] = useState<Mode>("All");
  const [index, setIndex] = useState(0);
  const [inspecting, setInspecting] = useState(false);
  const [visible, setVisible] = useState(false);
  const chart = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) =>
      setVisible(entry?.isIntersecting ?? false),
    );
    if (chart.current) observer.observe(chart.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!visible || !motion || inspecting || campaigns.length < 2) return;
    const timer = window.setInterval(() => {
      setIndex((i) => (i + 1) % campaigns.length);
    }, 2400);
    return () => window.clearInterval(timer);
  }, [motion, visible, inspecting, campaigns.length]);

  const data = campaigns.map((c) => ({
    id: c.campaign_id.replace("campaign_", "C"),
    title: c.title,
    scored: mode === "Samples" ? 0 : c.scored_case_count,
    sample: mode === "Scored" ? 0 : c.sample_case_count,
  }));
  const step = Math.max(
    1,
    Math.ceil(Math.max(...data.map((c) => c.scored + c.sample)) / 4),
  );
  const active = index < data.length ? index : 0;
  const current = data[active];
  if (!current) return null;

  return (
    <Card className="glass flex h-full flex-col" ref={chart}>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
        <CardTitle>Cases by campaign</CardTitle>
        <div role="group" aria-label="Case type" className="case-filter">
          {modes.map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={mode === m}
              onClick={() => setMode(m)}
            >
              {m}
            </button>
          ))}
        </div>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-5">
        <div className="plot-summary items-center gap-2 text-xs">
          <div className="flex min-w-0 items-center gap-2">
            <strong className="campaign-key">{current.id}</strong>
            <span className="truncate" title={current.title}>
              {current.title}
            </span>
          </div>
          <div className="flex gap-4 text-text-secondary tabular-nums">
            {mode !== "Samples" && (
              <span className="scored-key">{current.scored} scored</span>
            )}
            {mode !== "Scored" && (
              <span className="sample-key">{current.sample} sample</span>
            )}
          </div>
        </div>
        <div
          className="distribution"
          data-mode={mode}
          data-visible={visible || !motion}
        >
          {[4, 3, 2, 1, 0].map((tick) => (
            <div
              className="gridline"
              key={tick}
              style={{ bottom: `${tick * 25}%` }}
            >
              <span>{tick * step}</span>
            </div>
          ))}
          <div
            className="plot"
            role="group"
            aria-label="Campaign case counts"
            onPointerEnter={() => setInspecting(true)}
            onPointerLeave={(e) =>
              setInspecting(e.currentTarget.contains(document.activeElement))
            }
            onFocus={() => setInspecting(true)}
            onBlur={(e) => setInspecting(e.currentTarget.matches(":hover"))}
          >
            {data.map((c, i) => (
              <button
                type="button"
                key={c.id}
                className="case-bar"
                data-selected={active === i}
                tabIndex={active === i ? 0 : -1}
                aria-label={`${c.id} ${c.title}, ${mode !== "Samples" ? `${c.scored} scored` : ""} ${mode !== "Scored" ? `${c.sample} sample` : ""}`}
                onFocus={() => setIndex(i)}
                onPointerEnter={() => setIndex(i)}
                onClick={() => setIndex(i)}
                onKeyDown={(e) => {
                  const next =
                    e.key === "ArrowRight"
                      ? e.currentTarget.nextElementSibling
                      : e.key === "ArrowLeft"
                        ? e.currentTarget.previousElementSibling
                        : null;
                  if (next instanceof HTMLButtonElement) next.focus();
                }}
              >
                <span
                  className="sample-fill"
                  style={{ height: `${(c.sample * 25) / step}%` }}
                />
                <span
                  className="scored-fill"
                  style={{ height: `${(c.scored * 25) / step}%` }}
                />
                <span className="bar-label">{c.id}</span>
              </button>
            ))}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
