import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowUpRight, ChevronLeft, ChevronRight } from "lucide-react";
import { PageContainer } from "@/components/layout/PageContainer";
import { SafeMarkdown } from "@/components/shared/SafeMarkdown";
import {
  EmptyState,
  ErrorBanner,
  LoadingPanel,
} from "@/components/shared/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Tabs } from "@/components/ui/tabs";
import { formatUsd } from "@/lib/utils";
import type { DatasetKind } from "@/types/api";
import { CreativeGallerySection } from "./components/CreativeGallerySection";
import {
  DeliveriesAndReportsSection,
  ScopesAndLimitsSection,
} from "./components/ScopesDeliveriesSection";
import { useCampaignExplorer } from "./hooks/useCampaignExplorer";

type ExplorerTab = "creatives" | "scopes" | "deliveries";

export function CampaignExplorerPage() {
  const [searchParams] = useSearchParams();
  const exp = useCampaignExplorer(
    searchParams.get("campaignId") ?? undefined,
    searchParams.get("caseId") ?? undefined,
  );
  const [activeTab, setActiveTab] = useState<ExplorerTab>("creatives");

  const campaigns = exp.campaignsQuery.data ?? [];
  const casesPage = exp.casesQuery.data;
  const evidence = exp.evidenceQuery.data;

  return (
    <PageContainer>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="lg:col-span-4">
          <CardHeader>
            <CardTitle>Campaigns ({campaigns.length})</CardTitle>
            <CardDescription>
              Select a client campaign to inspect its brief and cases
            </CardDescription>
          </CardHeader>
          <CardContent className="max-h-[540px] space-y-1.5 overflow-y-auto p-3">
            {exp.campaignsQuery.isLoading ? (
              <LoadingPanel rows={6} />
            ) : exp.campaignsQuery.isError ? (
              <ErrorBanner
                title="Failed to load campaigns"
                error={exp.campaignsQuery.error}
                onRetry={() => void exp.campaignsQuery.refetch()}
              />
            ) : (
              campaigns.map((c) => {
                const active = c.campaign_id === exp.selectedCampaignId;
                return (
                  <button
                    key={c.campaign_id}
                    type="button"
                    onClick={() => exp.selectCampaign(c.campaign_id)}
                    className={`flex w-full flex-col gap-1 rounded-md border px-3 py-2 text-left transition-colors ${
                      active
                        ? "border-accent bg-accent text-accent-foreground"
                        : "border-border bg-surface-secondary text-text-primary hover:bg-muted"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold">
                        {c.campaign_id}
                      </span>
                      <span
                        className={`font-mono text-[10px] ${
                          active
                            ? "text-accent-foreground/80"
                            : "text-text-secondary"
                        }`}
                      >
                        {c.scored_case_count} scored · {c.sample_case_count}{" "}
                        sample
                      </span>
                    </div>
                    <span className="line-clamp-1 text-xs">{c.title}</span>
                  </button>
                );
              })
            )}
          </CardContent>
        </Card>

        <div className="space-y-4 lg:col-span-8">
          <Card>
            <CardHeader>
              <CardTitle>Campaign Brief</CardTitle>
              <CardDescription>
                {exp.briefQuery.data
                  ? exp.briefQuery.data.file
                  : "Select a campaign"}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {exp.briefQuery.isLoading ? (
                <LoadingPanel rows={4} />
              ) : exp.briefQuery.isError ? (
                <ErrorBanner
                  title="Failed to load campaign brief"
                  error={exp.briefQuery.error}
                  onRetry={() => void exp.briefQuery.refetch()}
                />
              ) : exp.briefQuery.data ? (
                <SafeMarkdown content={exp.briefQuery.data.content} />
              ) : (
                <EmptyState
                  title="No brief selected"
                  description="Select a campaign from the list."
                />
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Case Evidence Discovery</CardTitle>
              <CardDescription>
                Browse archived scopes, deliveries, reports, and original
                creative media without running a decision
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <label className="space-y-1">
                  <span className="block text-xs text-text-secondary">
                    Suite
                  </span>
                  <Select
                    aria-label="Filter campaign cases by dataset"
                    value={exp.datasetFilter}
                    onChange={(e) =>
                      exp.selectDataset(e.target.value as "all" | DatasetKind)
                    }
                  >
                    <option value="all">All</option>
                    <option value="scored">Scored</option>
                    <option value="sample">Sample</option>
                  </Select>
                </label>

                <label className="space-y-1 sm:col-span-2">
                  <span className="block text-xs text-text-secondary">
                    Case ({casesPage?.total ?? 0})
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Select
                      aria-label="Select case in campaign"
                      value={exp.selectedCaseId}
                      onChange={(e) => exp.setSelectedCaseId(e.target.value)}
                    >
                      {(casesPage?.items ?? []).map((item) => (
                        <option key={item.case_id} value={item.case_id}>
                          {item.case_id} [{item.dataset}] · as_of {item.as_of} ·{" "}
                          {formatUsd(item.budget_usd)}
                        </option>
                      ))}
                    </Select>
                    <Button
                      variant="outline"
                      size="icon"
                      aria-label="Previous campaign cases"
                      disabled={exp.caseOffset === 0}
                      onClick={() =>
                        exp.setCaseOffset(Math.max(0, exp.caseOffset - 25))
                      }
                    >
                      <ChevronLeft className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      variant="outline"
                      size="icon"
                      aria-label="Next campaign cases"
                      disabled={
                        !casesPage || exp.caseOffset + 25 >= casesPage.total
                      }
                      onClick={() => exp.setCaseOffset(exp.caseOffset + 25)}
                    >
                      <ChevronRight className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </label>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-text-primary">
                  <input
                    type="checkbox"
                    checked={exp.includePeers}
                    onChange={(e) => exp.setIncludePeers(e.target.checked)}
                    className="h-3.5 w-3.5 accent-current"
                  />
                  <span>
                    Include peer benchmark ads & deliveries
                    (`include_peers=true`)
                  </span>
                </label>

                {exp.selectedCaseId && (
                  <Link to={`/workbench?caseId=${exp.selectedCaseId}`}>
                    <Button variant="outline" size="sm">
                      Open in Agent & Decisions
                      <ArrowUpRight className="h-3.5 w-3.5" />
                    </Button>
                  </Link>
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      {exp.evidenceQuery.isLoading ? (
        <LoadingPanel rows={5} label="Loading case evidence" />
      ) : exp.evidenceQuery.isError ? (
        <ErrorBanner
          title="Failed to load case evidence"
          error={exp.evidenceQuery.error}
          onRetry={() => void exp.evidenceQuery.refetch()}
        />
      ) : evidence ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Tabs
              value={activeTab}
              onChange={setActiveTab}
              items={[
                {
                  id: "creatives",
                  label: "Creative Gallery & Video",
                  count: Object.keys(evidence.graph.ads).length,
                },
                {
                  id: "scopes",
                  label: "Scopes & Ad Limits",
                  count: Object.keys(evidence.graph.scopes).length,
                },
                {
                  id: "deliveries",
                  label: "Deliveries & Reports",
                  count: Object.keys(evidence.graph.deliveries).length,
                },
              ]}
            />
            <div className="flex flex-wrap gap-2 font-mono text-[11px]">
              <Badge>as_of: {evidence.graph.request.as_of}</Badge>
              <Badge>
                deadline: {evidence.graph.request.decision_deadline}
              </Badge>
              <Badge variant="outline">
                {evidence.graph.request.secondary_metric}{" "}
                {evidence.graph.request.secondary_operator}{" "}
                {evidence.graph.request.secondary_limit_pct}%
              </Badge>
            </div>
          </div>

          {activeTab === "creatives" && (
            <CreativeGallerySection
              caseId={evidence.graph.request.case_id}
              evidence={evidence}
            />
          )}
          {activeTab === "scopes" && (
            <ScopesAndLimitsSection graph={evidence.graph} />
          )}
          {activeTab === "deliveries" && (
            <DeliveriesAndReportsSection graph={evidence.graph} />
          )}
        </div>
      ) : null}
    </PageContainer>
  );
}
