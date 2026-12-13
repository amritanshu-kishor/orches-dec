import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/services/api/endpoints";
import type { RunKind } from "@/types/api";

export function useRunsEvaluations(initialRunId?: string) {
  const [kindFilter, setKindFilter] = useState<"all" | RunKind>("all");
  const [runsOffset, setRunsOffset] = useState(0);
  const [selectedRunId, setSelectedRunId] = useState<string>(
    initialRunId ?? "",
  );
  const [selectedCaseId, setSelectedCaseId] = useState<string>("");
  const [csvDownloading, setCsvDownloading] = useState(false);
  const [csvError, setCsvError] = useState<unknown>(null);

  useEffect(() => {
    if (initialRunId) {
      setSelectedRunId(initialRunId);
      setSelectedCaseId("");
    }
  }, [initialRunId]);

  const runsQuery = useQuery({
    queryKey: [
      "runs",
      {
        kind: kindFilter === "all" ? undefined : kindFilter,
        limit: 25,
        offset: runsOffset,
      },
    ],
    queryFn: ({ signal }) =>
      api.getRuns(
        {
          kind: kindFilter === "all" ? undefined : kindFilter,
          limit: 25,
          offset: runsOffset,
        },
        signal,
      ),
  });

  useEffect(() => {
    const firstRun = runsQuery.data?.items[0]?.run_id;
    if (!selectedRunId && firstRun) {
      setSelectedRunId(firstRun);
    }
  }, [runsQuery.data, selectedRunId]);

  const runDetailQuery = useQuery({
    queryKey: ["runs", selectedRunId],
    queryFn: ({ signal }) => api.getRunDetail(selectedRunId, signal),
    enabled: Boolean(selectedRunId),
  });

  useEffect(() => {
    const cases = runDetailQuery.data?.cases;
    const firstCase = cases?.[0]?.case_id;
    if (
      firstCase &&
      (!selectedCaseId || !cases.some((c) => c.case_id === selectedCaseId))
    ) {
      setSelectedCaseId(firstCase);
    }
  }, [runDetailQuery.data, selectedCaseId]);

  const traceQuery = useQuery({
    queryKey: ["runs", selectedRunId, "case", selectedCaseId],
    queryFn: ({ signal }) =>
      api.getRunCaseTrace(selectedRunId, selectedCaseId, signal),
    enabled: Boolean(selectedRunId && selectedCaseId),
  });

  const canEvaluate = Boolean(
    runDetailQuery.data && runDetailQuery.data.evaluated,
  );

  const evaluationQuery = useQuery({
    queryKey: ["evaluation", "detail", selectedRunId],
    queryFn: ({ signal }) => api.getRunEvaluation(selectedRunId, signal),
    enabled: canEvaluate,
  });

  const handleDownloadCsv = async () => {
    if (!selectedRunId) return;
    setCsvDownloading(true);
    setCsvError(null);
    try {
      const { blob, filename } = await api.downloadRunOutputCsv(selectedRunId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setCsvError(err);
    } finally {
      setCsvDownloading(false);
    }
  };

  return {
    kindFilter,
    runsOffset,
    selectedRunId,
    selectedCaseId,
    csvDownloading,
    csvError,
    setKindFilter: (next: "all" | RunKind) => {
      setKindFilter(next);
      setRunsOffset(0);
    },
    setRunsOffset,
    setSelectedRunId: (runId: string) => {
      setSelectedRunId(runId);
      setSelectedCaseId("");
      setCsvError(null);
    },
    setSelectedCaseId,
    handleDownloadCsv,
    runsQuery,
    runDetailQuery,
    traceQuery,
    evaluationQuery,
  };
}
