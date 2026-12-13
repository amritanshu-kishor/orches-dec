import { useState } from "react";
import { formatUsd } from "@/lib/utils";
import { useQuery } from "@tanstack/react-query";
import { batches } from "@/services/api/batches";
import { useBatch } from "@/features/processing/useBatch";
import type { ApiMeta, AssetLink, Trace } from "@/types/api";
import { api } from "@/services/api/endpoints";
import { Link, useSearchParams } from "react-router-dom";
import { PanelRightOpen } from "lucide-react";
import { PageContainer } from "@/components/layout/PageContainer";
import { EvidenceDrawer } from "@/components/shared/EvidenceDrawer";
import {
  EmptyState,
  ErrorBanner,
  LoadingPanel,
} from "@/components/shared/StateViews";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";

import { AllocationsSection } from "./components/AllocationsSection";
import { CaseSelectorBar } from "./components/CaseSelectorBar";
import { CreativeComparisonsSection } from "./components/CreativeComparisonsSection";
import { MetricsSection } from "./components/MetricsSection";
import { RequestSummaryCard } from "./components/RequestSummaryCard";
import { TraceTimelineSection } from "./components/TraceTimelineSection";
import { useWorkbench } from "./hooks/useWorkbench";

export function DecisionWorkbenchPage() {
  const [params] = useSearchParams();
  const batchId = params.get("batchId");
  const caseId = params.get("caseId") ?? "";
  return batchId ? (
    <SavedReport key={batchId + caseId} id={batchId} caseId={caseId} />
  ) : (
    <Workbench />
  );
}

function SavedReport({ id, caseId }: { id: string; caseId: string }) {
  const batch = useBatch(id);
  const row = batch.data?.results.find((r) => r.case_id === caseId);
  const saved = useQuery({
    queryKey: ["batch", id, caseId],
    queryFn: ({ signal }) =>
      row
        ? batches.trace(id, row, signal)
        : Promise.reject(new Error("No case selected")),
    enabled: !!row,
  });
  const media = useQuery({
    queryKey: ["media", id, caseId],
    queryFn: ({ signal }) =>
      api.getCaseEvidence(row?.evidence_case_id ?? "", true, signal),
    enabled: !!row,
  });
  return (
    <PageContainer>
      <div className="flex justify-between text-sm underline">
        <Link to={"/processing?batchId=" + id}>Back to results</Link>
        <Link to={"/runs?batchId=" + id}>Review evaluation</Link>
      </div>
      {batch.error || saved.error || (!batch.isLoading && !row) ? (
        <p role="alert">Unable to reopen this case in the selected batch.</p>
      ) : saved.data && row ? (
        <>
          <div>
            <h2 className="text-xl font-medium">
              {caseId} · {row.verdict ?? row.status}
            </h2>
            {caseId !== row.evidence_case_id && (
              <p className="text-sm text-text-secondary">
                Archive evidence from {row.evidence_case_id} · CSV row {row.row}
              </p>
            )}
          </div>
          {media.error && <p>Original media unavailable</p>}
          <DecisionReport
            trace={saved.data.data}
            meta={saved.data.meta}
            mediaMap={media.data?.media ?? {}}
          />
        </>
      ) : (
        <LoadingPanel />
      )}
    </PageContainer>
  );
}

function Workbench() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialCaseId = searchParams.get("caseId") ?? undefined;
  const initialRunId = searchParams.get("runId") ?? undefined;

  const wb = useWorkbench(initialCaseId, initialRunId);
  const [confirmRerunOpen, setConfirmRerunOpen] = useState(false);

  const handleSelectCase = (caseId: string) => {
    wb.selectCase(caseId);
    setSearchParams(caseId ? { caseId } : {});
  };

  const handleExecute = () => {
    if (wb.isSavedReplay) {
      setConfirmRerunOpen(true);
      return;
    }
    if (wb.selectedCaseId) {
      wb.executeMutation.mutate(wb.selectedCaseId);
    }
  };

  const trace = wb.activeTrace;
  const mediaMap = wb.mediaDescriptorsQuery.data?.media ?? {};

  return (
    <PageContainer>
      <CaseSelectorBar
        campaigns={wb.campaignsQuery.data ?? []}
        casesPage={wb.casesQuery.data}
        selectedCampaignId={wb.selectedCampaignId}
        selectedDataset={wb.selectedDataset}
        selectedCaseId={wb.selectedCaseId}
        caseOffset={wb.caseOffset}
        isExecuting={wb.executeMutation.isPending}
        isSavedReplay={wb.isSavedReplay}
        activeRunId={wb.activeRunId}
        onSelectCampaign={wb.selectCampaign}
        onSelectDataset={wb.selectDataset}
        onSelectCase={handleSelectCase}
        onChangeOffset={wb.setCaseOffset}
        onExecute={handleExecute}
      />

      {wb.casesQuery.isError && (
        <ErrorBanner
          title="Failed to load case catalog"
          error={wb.casesQuery.error}
          onRetry={() => void wb.casesQuery.refetch()}
        />
      )}

      {trace ? null : wb.caseQuery.isLoading ? (
        <LoadingPanel rows={3} label="Loading case request" />
      ) : wb.caseQuery.isError ? (
        <ErrorBanner
          title="Failed to load selected case"
          error={wb.caseQuery.error}
          onRetry={() => void wb.caseQuery.refetch()}
        />
      ) : wb.caseQuery.data ? (
        <RequestSummaryCard
          request={wb.caseQuery.data}
          brief={wb.briefQuery.data}
        />
      ) : null}

      {wb.executeMutation.isError && (
        <ErrorBanner
          title="Decision execution failed"
          error={wb.executeMutation.error}
          onRetry={() => {
            if (wb.selectedCaseId) wb.executeMutation.mutate(wb.selectedCaseId);
          }}
        />
      )}

      {wb.archivedTraceQuery.isError && (
        <ErrorBanner
          title="Unable to reopen archived decision"
          error={wb.archivedTraceQuery.error}
          onRetry={() => void wb.archivedTraceQuery.refetch()}
        />
      )}

      {wb.executeMutation.isPending || wb.archivedTraceQuery.isLoading ? (
        <LoadingPanel rows={6} label="Running or loading decision trace" />
      ) : !trace ? (
        <EmptyState
          title="Ready to execute decision"
          description="Choose a request to review its budget, evidence and recommendations."
        />
      ) : (
        <DecisionReport
          trace={trace}
          mediaMap={mediaMap}
          meta={wb.effectiveMeta}
        />
      )}
      <Dialog
        open={confirmRerunOpen}
        onClose={() => setConfirmRerunOpen(false)}
        title="Re-run live decision?"
        description="You are currently inspecting an archived trace. Executing a live decision will create a new standalone run in history."
        footer={
          <>
            <Button
              variant="outline"
              onClick={() => setConfirmRerunOpen(false)}
            >
              Cancel
            </Button>
            <Button
              variant="default"
              onClick={() => {
                setConfirmRerunOpen(false);
                if (wb.selectedCaseId) {
                  setSearchParams({ caseId: wb.selectedCaseId });
                  wb.executeMutation.mutate(wb.selectedCaseId);
                }
              }}
            >
              Execute Live Decision
            </Button>
          </>
        }
      />
    </PageContainer>
  );
}

function DecisionReport({
  trace,
  mediaMap,
  meta,
}: {
  trace: Trace;
  mediaMap: Record<string, AssetLink[]>;
  meta: ApiMeta | null;
}) {
  const [drawer, setDrawer] = useState(false);
  const [source, setSource] = useState<string | null>(null);
  const inspect = (id: string) => {
    setSource(id || null);
    setDrawer(true);
  };
  const { plan, evidence } = trace;
  const rows = plan.decision_metrics_json;
  const offers = rows.filter(
    (m) =>
      m.primary.name === "net_value" &&
      m.quote_usd != null &&
      m.contribution_per_unit != null,
  );
  return (
    <div className="space-y-5 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-medium">
          {evidence.brief.content.split("\n")[0]?.replace(/^# /, "")}
        </h2>
        <Button variant="outline" size="sm" onClick={() => inspect("")}>
          <PanelRightOpen className="h-4 w-4" />
          Inspect evidence
        </Button>
      </div>
      <AllocationsSection plan={plan} graph={evidence} />
      {offers.length > 0 && evidence.request.incentive_cost_usd != null && (
        <section className="space-y-3">
          <h3 className="text-base font-medium">Reservation economics</h3>
          {offers.some((m) => m.net_contribution_per_unit == null) ? (
            <p className="rounded-lg border p-4 text-text-secondary">
              This archived report shows contribution after incentives. New runs
              show both the signed and adjusted amounts.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-xl border">
              <table className="batch-table">
                <thead>
                  <tr>
                    {[
                      "Ad",
                      "Signed per order",
                      "Incentive",
                      "After incentive",
                      "Projected orders",
                      "Booking",
                      "Projected net",
                      "Historical net per $1",
                    ].map((label) => (
                      <th key={label}>{label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {offers.map((m) => (
                    <tr key={m.scope.scope_id + m.ad_variant_id}>
                      <td>{m.ad_variant_id}</td>
                      <td>{formatUsd(m.contribution_per_unit)}</td>
                      <td>{formatUsd(m.incentive_cost_usd)}</td>
                      <td>{formatUsd(m.net_contribution_per_unit)}</td>
                      <td>{m.projected_outcomes ?? "Unavailable"}</td>
                      <td>{formatUsd(m.quote_usd)}</td>
                      <td className="font-semibold">
                        {formatUsd(m.primary.value)}
                      </td>
                      <td>{m.net_per_dollar?.toFixed(4) ?? "Unavailable"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
      <RequestSummaryCard request={evidence.request} brief={evidence.brief} />
      <section className="space-y-2">
        <h3 className="font-medium">Placement decisions and constraints</h3>
        <div className="overflow-x-auto rounded-xl border">
          <table className="batch-table">
            <thead>
              <tr>
                <th>Market</th>
                <th>Ad</th>
                <th>Decision or reason to hold</th>
                <th>Secondary limit</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((m, i) => (
                <tr key={i}>
                  <td>{m.market}</td>
                  <td>{m.ad_variant_id}</td>
                  <td>{m.decision}</td>
                  <td>
                    {m.secondary.meets_limit === null
                      ? m.secondary.status === "projected"
                        ? "Rollout-level check"
                        : "Unresolved"
                      : m.secondary.meets_limit
                        ? "Satisfied"
                        : "Failed"}{" "}
                    · {m.secondary.status.replaceAll("_", " ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <details>
        <summary className="cursor-pointer py-2 font-medium">
          Performance evidence ({rows.length} placements)
        </summary>
        <MetricsSection rows={rows} onInspectEvidence={inspect} />
      </details>
      <CreativeComparisonsSection
        caseId={plan.case_id}
        graph={evidence}
        inspections={trace.inspections}
        mediaMap={mediaMap}
        recommendations={plan.creative_recommendations_json}
        comparisons={plan.comparisons_json}
        onInspectEvidence={inspect}
      />
      <details>
        <summary className="cursor-pointer py-2 font-medium">
          Audit trail and citations
        </summary>
        <TraceTimelineSection
          trace={trace}
          meta={meta}
          onInspectEvidence={inspect}
        />
      </details>
      <EvidenceDrawer
        open={drawer}
        onClose={() => setDrawer(false)}
        graph={evidence}
        evidenceRefs={plan.evidence_refs_json}
        selectedSourceId={source}
        onSelectSourceId={setSource}
      />
    </div>
  );
}
