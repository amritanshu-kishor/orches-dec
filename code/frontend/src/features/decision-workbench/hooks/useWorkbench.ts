import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/services/api/endpoints";
import type { ApiMeta, DatasetKind, Trace } from "@/types/api";

export function useWorkbench(initialCaseId?: string, initialRunId?: string) {
  const queryClient = useQueryClient();
  const [selectedCampaignId, setSelectedCampaignId] = useState<string>("");
  const [selectedDataset, setSelectedDataset] = useState<"all" | DatasetKind>(
    "all",
  );
  const [caseOffset, setCaseOffset] = useState(0);
  const [selectedCaseId, setSelectedCaseId] = useState<string>(
    initialCaseId ?? "",
  );
  const [activeRunId, setActiveRunId] = useState<string | null>(
    initialRunId ?? null,
  );
  const [liveTrace, setLiveTrace] = useState<Trace | null>(null);
  const [lastMeta, setLastMeta] = useState<ApiMeta | null>(null);

  useEffect(() => {
    if (initialCaseId) {
      setSelectedCaseId(initialCaseId);
    }
    if (initialRunId) {
      setActiveRunId(initialRunId);
      setLiveTrace(null);
    }
  }, [initialCaseId, initialRunId]);

  const campaignsQuery = useQuery({
    queryKey: ["campaigns"],
    queryFn: ({ signal }) => api.getCampaigns(signal),
  });

  const casesQuery = useQuery({
    queryKey: [
      "cases",
      {
        campaign_id: selectedCampaignId || undefined,
        dataset: selectedDataset === "all" ? undefined : selectedDataset,
        limit: 25,
        offset: caseOffset,
      },
    ],
    queryFn: ({ signal }) =>
      api.getCases(
        {
          campaign_id: selectedCampaignId || undefined,
          dataset: selectedDataset === "all" ? undefined : selectedDataset,
          limit: 25,
          offset: caseOffset,
        },
        signal,
      ),
  });

  useEffect(() => {
    if (!selectedCaseId && casesQuery.data?.items[0]) {
      setSelectedCaseId(casesQuery.data.items[0].case_id);
    }
  }, [selectedCaseId, casesQuery.data]);

  const caseQuery = useQuery({
    queryKey: ["case", selectedCaseId],
    queryFn: ({ signal }) => api.getCase(selectedCaseId, signal),
    enabled: Boolean(selectedCaseId),
  });

  const briefCampaignId = caseQuery.data?.campaign_id ?? selectedCampaignId;
  const briefQuery = useQuery({
    queryKey: ["campaign", briefCampaignId],
    queryFn: ({ signal }) => api.getCampaign(briefCampaignId, signal),
    enabled: Boolean(briefCampaignId),
  });

  const archivedTraceQuery = useQuery({
    queryKey: ["runs", activeRunId, "case", selectedCaseId],
    queryFn: ({ signal }) =>
      api.getRunCaseTrace(activeRunId as string, selectedCaseId, signal),
    enabled: Boolean(activeRunId && selectedCaseId && !liveTrace),
  });

  const activeTrace = liveTrace ?? archivedTraceQuery.data?.data ?? null;
  const effectiveMeta = lastMeta ?? archivedTraceQuery.data?.meta ?? null;

  const hasPeerAds = activeTrace
    ? Object.values(activeTrace.evidence.ads).some(
        (ad) => ad.ad_source === "peer",
      )
    : false;

  const mediaDescriptorsQuery = useQuery({
    queryKey: ["case", selectedCaseId, "evidence-media", hasPeerAds],
    queryFn: ({ signal }) =>
      api.getCaseEvidence(selectedCaseId, hasPeerAds, signal),
    enabled: Boolean(selectedCaseId && activeTrace),
  });

  const executeMutation = useMutation({
    mutationFn: (caseId: string) => api.runDecision(caseId),
    onSuccess: (result) => {
      setLiveTrace(result.data);
      setActiveRunId(result.data.run_id);
      setLastMeta(result.meta);
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
    },
  });

  const selectCampaign = (campaignId: string) => {
    setSelectedCampaignId(campaignId);
    setCaseOffset(0);
  };

  const selectDataset = (dataset: "all" | DatasetKind) => {
    setSelectedDataset(dataset);
    setCaseOffset(0);
  };

  const selectCase = (caseId: string) => {
    setSelectedCaseId(caseId);
    setActiveRunId(null);
    setLiveTrace(null);
    setLastMeta(null);
    executeMutation.reset();
  };

  return {
    selectedCampaignId,
    selectedDataset,
    caseOffset,
    selectedCaseId,
    activeRunId,
    setCaseOffset,
    selectCampaign,
    selectDataset,
    selectCase,
    campaignsQuery,
    casesQuery,
    caseQuery,
    briefQuery,
    archivedTraceQuery,
    mediaDescriptorsQuery,
    executeMutation,
    activeTrace,
    effectiveMeta,
    isSavedReplay: Boolean(
      activeRunId && !liveTrace && archivedTraceQuery.data,
    ),
  };
}
