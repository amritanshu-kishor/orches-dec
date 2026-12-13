import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Pause, Play } from "lucide-react";
import { PageContainer } from "@/components/layout/PageContainer";
import MarbleSprite from "@/components/shared/MarbleSprite";
import { MetricTile } from "@/components/shared/MetricTile";
import {
  EmptyState,
  ErrorBanner,
  LoadingPanel,
} from "@/components/shared/StateViews";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useTheme } from "@/hooks/useTheme";
import { formatCount, formatTimestamp } from "@/lib/utils";
import { CampaignDistributionChart } from "./components/CampaignDistributionChart";
import { HeroSection } from "./components/HeroSection";
import { useOverviewData } from "./hooks/useOverviewData";

import "./overview.css";
import { LiquidBackdrop } from "./components/LiquidBackdrop";

function clamp01(v: number): number {
  return Math.max(0, Math.min(1, v));
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

function smoothstep(t: number): number {
  const x = clamp01(t);
  return x * x * (3 - 2 * x);
}

export function OverviewPage() {
  const { theme } = useTheme();
  const [paused, setPaused] = useState(false);
  const [reduced, setReduced] = useState(
    () => window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const motion = !paused && !reduced;
  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  const pageRef = useRef<HTMLDivElement | null>(null);
  const [scrollProgress, setScrollProgress] = useState(0);

  const {
    healthQuery,
    readyQuery,
    campaignsQuery,
    latestScoredQuery,
    recentRunsQuery,
    currentEvalQuery,
    currentEvalDetailQuery,
  } = useOverviewData();

  useEffect(() => {
    if (!motion) return;
    let raf = 0;
    const update = () => {
      raf = 0;
      const el = pageRef.current;
      if (!el) return;
      const scroller = el.closest("main");
      const useMain =
        scroller !== null && scroller.scrollHeight > scroller.clientHeight + 2;
      const scrollTop = useMain ? scroller.scrollTop : window.scrollY;
      const maxScroll = useMain
        ? Math.max(1, scroller.scrollHeight - scroller.clientHeight)
        : Math.max(
            1,
            document.documentElement.scrollHeight - window.innerHeight,
          );
      setScrollProgress(clamp01(scrollTop / maxScroll));
    };

    const onScroll = () => {
      if (!raf) {
        raf = window.requestAnimationFrame(update);
      }
    };

    const scroller = pageRef.current?.closest("main");
    scroller?.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll, { passive: true });
    update();

    return () => {
      scroller?.removeEventListener("scroll", onScroll);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (raf) window.cancelAnimationFrame(raf);
    };
  }, [motion]);

  const campaigns = campaignsQuery.data ?? [];
  const totalCampaigns = campaigns.length;
  const totalScored = campaigns.reduce(
    (sum, c) => sum + c.scored_case_count,
    0,
  );
  const totalSample = campaigns.reduce(
    (sum, c) => sum + c.sample_case_count,
    0,
  );

  const latestScoredRun = latestScoredQuery.data?.items[0] ?? null;
  const recentRuns = recentRunsQuery.data?.items ?? [];
  const currentEval = currentEvalQuery.data;
  const evalDetail = currentEvalDetailQuery.data;
  const latestEval =
    currentEval?.run_id === latestScoredRun?.run_id ? evalDetail : undefined;
  const evaluated = latestEval ? latestEval.passed + latestEval.failed : 0;

  const isReady = Boolean(
    healthQuery.data?.data.ready && readyQuery.data?.data.ready,
  );

  const spriteMotion = useMemo(() => {
    const p = reduced ? 0 : scrollProgress;
    let leftPct = 74;
    let topPct = 0;
    let scaleRatio = 1;

    if (p < 0.38) {
      const t = smoothstep(p / 0.38);
      leftPct = lerp(74, 18, t);
      topPct = lerp(0, 60, t);
      scaleRatio = lerp(1, 0.52, t);
    } else if (p < 0.72) {
      const t = smoothstep((p - 0.38) / 0.34);
      leftPct = lerp(18, 82, t);
      topPct = lerp(60, 64, t);
      scaleRatio = lerp(0.52, 0.44, t);
    } else {
      const t = smoothstep((p - 0.72) / 0.28);
      leftPct = lerp(82, 85, t);
      topPct = lerp(64, 78, t);
      scaleRatio = lerp(0.44, 0.36, t);
    }

    const rollDeg = -10 + p * 360;
    const seamAngle = 55 + p * 145;
    const seamTilt = 64 + Math.sin(p * Math.PI) * 20;
    const restX = 12 - Math.sin(p * Math.PI * 2) * 18;
    const restY = 10 + Math.sin(p * Math.PI) * 8;
    const lightAngle = p * 90;
    const tiltYDeg = Math.sin(p * Math.PI * 2) * 18;
    const tiltXDeg = -Math.sin(p * Math.PI) * 10;

    return {
      leftPct,
      topPct,
      scaleRatio,
      rollDeg,
      seamAngle,
      seamTilt,
      restX,
      restY,
      lightAngle,
      tiltYDeg,
      tiltXDeg,
    };
  }, [scrollProgress, reduced]);

  const spriteColor = theme === "charcoal-beige" ? "#bc5c18" : "#1400F6";

  return (
    <div
      ref={pageRef}
      className="overview relative isolate"
      data-motion={motion}
    >
      <LiquidBackdrop />
      {/* Scroll-linked 3D MarbleSprite stage on desktop */}
      <div
        className="pointer-events-none fixed inset-y-0 right-0 left-0 z-0 hidden mix-blend-screen lg:block"
        aria-hidden="true"
      >
        <div
          className="absolute h-[364px] w-[364px] will-change-transform"
          style={{
            left: `${spriteMotion.leftPct}%`,
            top: `calc(${spriteMotion.topPct}% + ${(1 - smoothstep(scrollProgress / 0.38)) * 245}px)`,
            transform: `translate3d(-50%, -50%, 0) perspective(1100px) rotateX(${spriteMotion.tiltXDeg}deg) rotateY(${spriteMotion.tiltYDeg}deg) scale(${spriteMotion.scaleRatio})`,
          }}
        >
          <MarbleSprite
            background="#000000"
            spriteColor={spriteColor}
            scale={90}
            frost={5}
            follow={motion ? "page" : "off"}
            reach={10}
            lean={motion ? 10 : 0}
            blink={motion ? 10 : 0}
            float={motion ? 15 : 0}
            advanced={{
              roll: spriteMotion.rollDeg,
              seamAngle: spriteMotion.seamAngle,
              seamTilt: spriteMotion.seamTilt,
              restX: spriteMotion.restX,
              restY: spriteMotion.restY,
              lightAngle: spriteMotion.lightAngle,
            }}
          />
        </div>
      </div>

      <HeroSection />
      <div className="relative z-10">
        <PageContainer className="space-y-6 pb-12 pt-0 md:pt-0">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-medium">Campaign overview</h2>
            {!reduced && (
              <button
                type="button"
                className="glass motion-control"
                onClick={() => setPaused(!paused)}
              >
                {motion ? <Pause size={13} /> : <Play size={13} />}
                {motion ? "Pause motion" : "Resume motion"}
              </button>
            )}
          </div>
          {(healthQuery.isError || readyQuery.isError) && (
            <ErrorBanner
              title="Backend service unavailable"
              error={readyQuery.error ?? healthQuery.error}
              onRetry={() => {
                void healthQuery.refetch();
                void readyQuery.refetch();
              }}
            />
          )}

          <div className="overview-tiles grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-4">
            <MetricTile
              className="glass"
              label="Service status"
              value={
                healthQuery.isLoading || readyQuery.isLoading
                  ? "Checking"
                  : isReady
                    ? "Ready"
                    : healthQuery.data?.data.ready
                      ? "Degraded"
                      : "Offline"
              }
              sublabel={
                <span className="font-mono">
                  Health {healthQuery.data?.meta.status ?? "—"} · Archive{" "}
                  {readyQuery.data?.meta.status ?? "—"}
                </span>
              }
            />

            <MetricTile
              className="glass"
              label="Campaigns"
              value={
                campaignsQuery.isLoading ? "…" : formatCount(totalCampaigns)
              }
              sublabel="Client briefs in archive"
            />

            <MetricTile
              className="glass"
              label="Scored requests"
              value={campaignsQuery.isLoading ? "…" : formatCount(totalScored)}
              sublabel={
                <span className="font-mono tabular-nums">
                  {formatCount(totalSample)} sample baselines
                </span>
              }
            />

            <MetricTile
              className="glass"
              label="Scored evaluation"
              value={
                currentEvalQuery.isLoading
                  ? "…"
                  : currentEval
                    ? evalDetail
                      ? `${evalDetail.passed}/${evalDetail.passed + evalDetail.failed}`
                      : "Published"
                    : "Pending"
              }
              sublabel={
                currentEval ? (
                  <span className="font-mono">
                    Run {currentEval.run_id.slice(0, 12)}
                  </span>
                ) : (
                  "Awaiting evaluation report"
                )
              }
            />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <div className="min-w-0 lg:col-span-2">
              {campaignsQuery.isLoading ? (
                <LoadingPanel rows={5} label="Loading campaigns" />
              ) : campaignsQuery.isError ? (
                <ErrorBanner
                  title="Failed to load campaign catalog"
                  error={campaignsQuery.error}
                  onRetry={() => void campaignsQuery.refetch()}
                />
              ) : campaigns.length === 0 ? (
                <EmptyState
                  title="No campaigns returned"
                  description="The archive returned zero campaigns."
                />
              ) : (
                <CampaignDistributionChart
                  campaigns={campaigns}
                  motion={motion}
                />
              )}
            </div>

            <Card className="glass min-w-0 flex flex-col justify-between">
              <CardHeader>
                <CardTitle>Latest scored run</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col justify-between gap-6">
                {latestScoredQuery.isLoading ? (
                  <LoadingPanel rows={3} />
                ) : latestScoredQuery.isError ? (
                  <ErrorBanner
                    title="Unable to fetch latest scored run"
                    error={latestScoredQuery.error}
                    onRetry={() => void latestScoredQuery.refetch()}
                  />
                ) : !latestScoredRun ? (
                  <EmptyState
                    title="No scored batch archived"
                    description="Run python code/main.py to publish a scored batch."
                  />
                ) : (
                  <dl className="space-y-3 font-mono text-xs">
                    {latestEval && evaluated > 0 && (
                      <div className="flex items-center gap-4 pb-1 font-sans">
                        <dt className="order-last text-sm">
                          Pass rate
                          <span className="mt-1 block text-xs text-text-secondary">
                            {formatCount(evaluated)} cases evaluated
                          </span>
                        </dt>
                        <dd className="pass-ring">
                          <svg viewBox="0 0 80 80" aria-hidden="true">
                            <circle cx="40" cy="40" r="35" />
                            <circle
                              cx="40"
                              cy="40"
                              r="35"
                              pathLength="100"
                              strokeDasharray={`${(100 * latestEval.passed) / evaluated} 100`}
                            />
                          </svg>
                          {(latestEval.passed / evaluated).toLocaleString(
                            undefined,
                            { style: "percent", maximumFractionDigits: 2 },
                          )}
                        </dd>
                      </div>
                    )}
                    <div className="flex items-center justify-between gap-3 border-b border-border pb-2">
                      <dt className="text-text-secondary">Run</dt>
                      <dd className="truncate text-text-primary">
                        {latestScoredRun.run_id}
                      </dd>
                    </div>
                    <div className="flex items-center justify-between gap-3 border-b border-border pb-2">
                      <dt className="text-text-secondary">Cases</dt>
                      <dd className="text-text-primary tabular-nums">
                        {formatCount(latestScoredRun.case_count)}
                      </dd>
                    </div>
                    <div className="flex items-center justify-between gap-3 border-b border-border pb-2">
                      <dt className="text-text-secondary">Evaluation</dt>
                      <dd className="text-text-primary">
                        {latestEval
                          ? `${latestEval.passed} pass, ${latestEval.failed} fail`
                          : latestScoredRun.evaluated
                            ? "Verified"
                            : "Pending"}
                      </dd>
                    </div>
                    <div className="flex items-center justify-between gap-3 border-b border-border pb-2">
                      <dt className="text-text-secondary">Published</dt>
                      <dd className="text-text-primary">
                        {formatTimestamp(latestScoredRun.timestamp)}
                      </dd>
                    </div>
                    {latestScoredRun.csv_sha256 && (
                      <div className="flex items-center justify-between gap-3">
                        <dt className="text-text-secondary">CSV digest</dt>
                        <dd className="text-text-primary">
                          {latestScoredRun.csv_sha256.slice(0, 14)}
                        </dd>
                      </div>
                    )}
                  </dl>
                )}

                <div className="flex flex-wrap gap-2">
                  <Link to="/workbench" className="flex-1">
                    <Button className="w-full" variant="default">
                      Open workbench
                    </Button>
                  </Link>
                  {latestScoredRun && (
                    <Link
                      to={`/runs?runId=${latestScoredRun.run_id}`}
                      className="flex-1"
                    >
                      <Button className="w-full" variant="outline">
                        Inspect run
                        <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.5} />
                      </Button>
                    </Link>
                  )}
                </div>
              </CardContent>
            </Card>
          </div>

          <Card className="glass overflow-hidden">
            <CardHeader className="flex flex-row items-center justify-between gap-2">
              <CardTitle>Recent runs</CardTitle>
              <Link
                to="/runs"
                className="inline-flex items-center gap-1 text-xs text-text-secondary transition-colors duration-150 hover:text-text-primary"
              >
                All runs
                <ArrowRight className="h-3 w-3" strokeWidth={1.5} />
              </Link>
            </CardHeader>
            <CardContent className="p-0">
              {recentRunsQuery.isLoading ? (
                <div className="p-5">
                  <LoadingPanel rows={4} />
                </div>
              ) : recentRunsQuery.isError ? (
                <div className="p-5">
                  <ErrorBanner
                    title="Failed to load archived runs"
                    error={recentRunsQuery.error}
                    onRetry={() => void recentRunsQuery.refetch()}
                  />
                </div>
              ) : recentRuns.length === 0 ? (
                <div className="p-5">
                  <EmptyState
                    title="No archived runs"
                    description="Execute a case in the Agent & Decisions or run a CLI batch."
                  />
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Run ID</TableHead>
                      <TableHead>Kind</TableHead>
                      <TableHead>Cases</TableHead>
                      <TableHead>Evaluated</TableHead>
                      <TableHead>CSV digest</TableHead>
                      <TableHead>Timestamp</TableHead>
                      <TableHead className="text-right">Action</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {recentRuns.map((run) => (
                      <TableRow key={run.run_id}>
                        <TableCell className="font-mono text-xs">
                          {run.run_id}
                        </TableCell>
                        <TableCell className="font-mono text-xs text-text-secondary">
                          {run.kind}
                        </TableCell>
                        <TableCell className="font-mono text-xs tabular-nums">
                          {formatCount(run.case_count)}
                        </TableCell>
                        <TableCell className="text-xs text-text-secondary">
                          {run.evaluated ? "Verified" : "No"}
                        </TableCell>
                        <TableCell className="font-mono text-xs text-text-secondary">
                          {run.csv_sha256 ? run.csv_sha256.slice(0, 12) : "—"}
                        </TableCell>
                        <TableCell className="font-mono text-xs text-text-secondary">
                          {formatTimestamp(run.timestamp)}
                        </TableCell>
                        <TableCell className="text-right">
                          <Link
                            to={`/runs?runId=${run.run_id}`}
                            className="text-xs text-text-secondary transition-colors hover:text-text-primary"
                          >
                            Open
                          </Link>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </PageContainer>
      </div>
    </div>
  );
}
