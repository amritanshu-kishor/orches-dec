import { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { SafeMarkdown } from "@/components/shared/SafeMarkdown";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { formatUsd } from "@/lib/utils";
import type { Brief, MarketingRequest } from "@/types/api";

export function RequestSummaryCard({
  request,
  brief,
}: {
  request: MarketingRequest;
  brief: Brief | undefined;
}) {
  const [showBrief, setShowBrief] = useState(false);

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle>{request.case_id}</CardTitle>
            <Badge>{request.campaign_id}</Badge>
            <Badge variant="solid">
              {request.objective.replaceAll("_", " ")}
            </Badge>
          </div>
          <CardDescription>Client request, budget and dates</CardDescription>
        </div>
        {brief && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => setShowBrief((prev) => !prev)}
          >
            {showBrief ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
            {showBrief ? "Hide Brief" : "Campaign Brief"}
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="rounded-md border border-border bg-surface-secondary p-3 text-xs leading-relaxed text-text-primary">
          {request.question}
        </div>

        <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3 lg:grid-cols-6">
          <div className="space-y-0.5">
            <div className="text-[11px] text-text-secondary">Budget</div>
            <div className="font-mono font-semibold tabular-nums">
              {formatUsd(request.budget_usd)}
            </div>
          </div>
          <div className="space-y-0.5">
            <div className="text-[11px] text-text-secondary">As-of cutoff</div>
            <div className="font-mono tabular-nums">{request.as_of}</div>
          </div>
          <div className="space-y-0.5">
            <div className="text-[11px] text-text-secondary">Deadline</div>
            <div className="font-mono tabular-nums">
              {request.decision_deadline}
            </div>
          </div>
          <div className="space-y-0.5">
            <div className="text-[11px] text-text-secondary">Success event</div>
            <div className="break-words">
              {request.success_event.replaceAll("_", " ")}
            </div>
          </div>
          <div className="space-y-0.5">
            <div className="text-[11px] text-text-secondary">
              Secondary limit
            </div>
            <div className="font-mono tabular-nums">
              {request.secondary_metric.replaceAll("_", " ")}{" "}
              {request.secondary_operator} {request.secondary_limit_pct}%
            </div>
          </div>
          <div className="space-y-0.5">
            <div className="text-[11px] text-text-secondary">
              Value / incentive
            </div>
            <div className="font-mono tabular-nums">
              {request.outcome_value_usd !== null
                ? formatUsd(request.outcome_value_usd)
                : "Unspecified"}{" "}
              /{" "}
              {request.incentive_cost_usd !== null
                ? formatUsd(request.incentive_cost_usd)
                : "Unspecified"}
            </div>
          </div>
        </div>

        {showBrief && brief && (
          <div className="rounded-md border border-border bg-bg p-4">
            <div className="mb-2 font-mono text-[11px] text-text-secondary">
              Source: {brief.file}
            </div>
            <SafeMarkdown content={brief.content} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}
