import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api/endpoints";
import { ApiError } from "@/services/api/errors";

export function useOverviewData() {
  const healthQuery = useQuery({
    queryKey: ["service", "health"],
    queryFn: ({ signal }) => api.getHealth(signal),
    retry: 0,
  });

  const readyQuery = useQuery({
    queryKey: ["service", "ready"],
    queryFn: ({ signal }) => api.getReady(signal),
    retry: 0,
  });

  const campaignsQuery = useQuery({
    queryKey: ["campaigns"],
    queryFn: ({ signal }) => api.getCampaigns(signal),
  });

  const latestScoredQuery = useQuery({
    queryKey: ["runs", { kind: "scored", limit: 1, offset: 0 }],
    queryFn: ({ signal }) =>
      api.getRuns({ kind: "scored", limit: 1, offset: 0 }, signal),
  });

  const recentRunsQuery = useQuery({
    queryKey: ["runs", { limit: 8, offset: 0 }],
    queryFn: ({ signal }) => api.getRuns({ limit: 8, offset: 0 }, signal),
  });

  const currentEvalQuery = useQuery({
    queryKey: ["evaluation", "current"],
    queryFn: async ({ signal }) => {
      try {
        return await api.getCurrentEvaluation(signal);
      } catch (err) {
        if (err instanceof ApiError && err.isNotFound) {
          return null;
        }
        throw err;
      }
    },
  });

  const evalRunId = currentEvalQuery.data?.run_id;

  const currentEvalDetailQuery = useQuery({
    queryKey: ["evaluation", "detail", evalRunId],
    queryFn: ({ signal }) => api.getRunEvaluation(evalRunId as string, signal),
    enabled: Boolean(evalRunId),
  });

  return {
    healthQuery,
    readyQuery,
    campaignsQuery,
    latestScoredQuery,
    recentRunsQuery,
    currentEvalQuery,
    currentEvalDetailQuery,
  };
}
