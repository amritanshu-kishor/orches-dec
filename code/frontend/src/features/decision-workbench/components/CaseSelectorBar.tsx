import { ChevronLeft, ChevronRight, Play, RotateCcw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import type { CampaignEntry, CaseEntry, DatasetKind, Page } from "@/types/api";

export function CaseSelectorBar({
  campaigns,
  casesPage,
  selectedCampaignId,
  selectedDataset,
  selectedCaseId,
  caseOffset,
  isExecuting,
  isSavedReplay,
  activeRunId,
  onSelectCampaign,
  onSelectDataset,
  onSelectCase,
  onChangeOffset,
  onExecute,
}: {
  campaigns: CampaignEntry[];
  casesPage: Page<CaseEntry> | undefined;
  selectedCampaignId: string;
  selectedDataset: "all" | DatasetKind;
  selectedCaseId: string;
  caseOffset: number;
  isExecuting: boolean;
  isSavedReplay: boolean;
  activeRunId: string | null;
  onSelectCampaign: (campaignId: string) => void;
  onSelectDataset: (dataset: "all" | DatasetKind) => void;
  onSelectCase: (caseId: string) => void;
  onChangeOffset: (nextOffset: number) => void;
  onExecute: () => void;
}) {
  const items = casesPage?.items ?? [];
  const total = casesPage?.total ?? 0;
  const limit = casesPage?.limit ?? 25;

  return (
    <Card>
      <CardContent className="flex flex-col gap-3 p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <label className="space-y-1">
            <span className="block text-xs font-medium text-text-secondary">
              Campaign
            </span>
            <Select
              aria-label="Filter by campaign"
              value={selectedCampaignId}
              onChange={(e) => onSelectCampaign(e.target.value)}
            >
              <option value="">All campaigns ({campaigns.length})</option>
              {campaigns.map((c) => (
                <option key={c.campaign_id} value={c.campaign_id}>
                  {c.campaign_id} · {c.title}
                </option>
              ))}
            </Select>
          </label>

          <label className="space-y-1">
            <span className="block text-xs font-medium text-text-secondary">
              Dataset suite
            </span>
            <Select
              aria-label="Filter by dataset"
              value={selectedDataset}
              onChange={(e) =>
                onSelectDataset(e.target.value as "all" | DatasetKind)
              }
            >
              <option value="all">All (Scored + Sample)</option>
              <option value="scored">Scored requests</option>
              <option value="sample">Sample requests</option>
            </Select>
          </label>

          <label className="space-y-1 md:col-span-2">
            <span className="block text-xs font-medium text-text-secondary">
              Case request ({total} matching)
            </span>
            <div className="flex items-center gap-1.5">
              <Select
                aria-label="Select case request"
                value={selectedCaseId}
                onChange={(e) => onSelectCase(e.target.value)}
              >
                {selectedCaseId &&
                  !items.some((i) => i.case_id === selectedCaseId) && (
                    <option value={selectedCaseId}>
                      {selectedCaseId} (direct selection)
                    </option>
                  )}
                {items.map((item) => (
                  <option key={item.case_id} value={item.case_id}>
                    {item.case_id} [{item.dataset}] · {item.campaign_id} ·{" "}
                    {item.objective} ($
                    {item.budget_usd})
                  </option>
                ))}
              </Select>
              <Button
                variant="outline"
                size="icon"
                aria-label="Previous case page"
                disabled={caseOffset === 0}
                onClick={() => onChangeOffset(Math.max(0, caseOffset - limit))}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </Button>
              <Button
                variant="outline"
                size="icon"
                aria-label="Next case page"
                disabled={caseOffset + limit >= total}
                onClick={() => onChangeOffset(caseOffset + limit)}
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          </label>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-text-secondary">
            <span>Selected: {selectedCaseId || "—"}</span>
            {isSavedReplay && activeRunId && (
              <Badge variant="solid">
                Saved Trace Replay · {activeRunId.slice(0, 12)}…
              </Badge>
            )}
            {!isSavedReplay && activeRunId && (
              <Badge variant="default">
                Live Run · {activeRunId.slice(0, 12)}…
              </Badge>
            )}
          </div>

          <Button
            variant="default"
            disabled={!selectedCaseId || isExecuting}
            onClick={onExecute}
          >
            {isSavedReplay ? (
              <RotateCcw className="h-3.5 w-3.5" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            {isExecuting
              ? "Executing decision..."
              : isSavedReplay
                ? "Re-run Live Decision"
                : "Execute Decision"}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
