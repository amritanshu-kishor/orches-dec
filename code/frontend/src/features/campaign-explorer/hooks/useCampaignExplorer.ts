import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/services/api/endpoints";
import type { DatasetKind } from "@/types/api";

export function useCampaignExplorer(
  initialCampaignId?: string,
  initialCaseId?: string,
) {
  const [selectedCampaignId, setSelectedCampaignId] = useState(
    initialCampaignId ?? "",
  );
  const [datasetFilter, setDatasetFilter] = useState<"all" | DatasetKind>(
    "all",
  );
  const [caseOffset, setCaseOffset] = useState(0);
  const [selectedCaseId, setSelectedCaseId] = useState(initialCaseId ?? "");
  const [includePeers, setIncludePeers] = useState(false);

  const campaignsQuery = useQuery({
    queryKey: ["campaigns"],
    queryFn: ({ signal }) => api.getCampaigns(signal),
  });

  useEffect(() => {
    if (!selectedCampaignId && campaignsQuery.data?.[0]) {
      setSelectedCampaignId(campaignsQuery.data[0].campaign_id);
    }
  }, [selectedCampaignId, campaignsQuery.data]);

  const briefQuery = useQuery({
    queryKey: ["campaign", selectedCampaignId],
    queryFn: ({ signal }) => api.getCampaign(selectedCampaignId, signal),
    enabled: Boolean(selectedCampaignId),
  });

  const casesQuery = useQuery({
    queryKey: [
      "cases",
      {
        campaign_id: selectedCampaignId,
        dataset: datasetFilter === "all" ? undefined : datasetFilter,
        limit: 25,
        offset: caseOffset,
      },
    ],
    queryFn: ({ signal }) =>
      api.getCases(
        {
          campaign_id: selectedCampaignId,
          dataset: datasetFilter === "all" ? undefined : datasetFilter,
          limit: 25,
          offset: caseOffset,
        },
        signal,
      ),
    enabled: Boolean(selectedCampaignId),
  });

  useEffect(() => {
    const items = casesQuery.data?.items;
    const first = items?.[0]?.case_id;
    if (
      first &&
      (!selectedCaseId || !items.some((c) => c.case_id === selectedCaseId))
    ) {
      setSelectedCaseId(first);
    }
  }, [casesQuery.data, selectedCaseId]);

  const evidenceQuery = useQuery({
    queryKey: ["case", selectedCaseId, "evidence", includePeers],
    queryFn: ({ signal }) =>
      api.getCaseEvidence(selectedCaseId, includePeers, signal),
    enabled: Boolean(selectedCaseId),
  });

  const selectCampaign = (campaignId: string) => {
    setSelectedCampaignId(campaignId);
    setSelectedCaseId("");
    setCaseOffset(0);
  };

  const selectDataset = (dataset: "all" | DatasetKind) => {
    setDatasetFilter(dataset);
    setSelectedCaseId("");
    setCaseOffset(0);
  };

  return {
    selectedCampaignId,
    datasetFilter,
    caseOffset,
    selectedCaseId,
    includePeers,
    setCaseOffset,
    setSelectedCaseId,
    setIncludePeers,
    selectCampaign,
    selectDataset,
    campaignsQuery,
    briefQuery,
    casesQuery,
    evidenceQuery,
  };
}
