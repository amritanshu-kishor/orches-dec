import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api/endpoints";

export function useServiceStatus() {
  const healthQuery = useQuery({
    queryKey: ["service", "health"],
    queryFn: ({ signal }) => api.getHealth(signal),
    refetchInterval: 30_000,
    retry: 0,
  });

  const readyQuery = useQuery({
    queryKey: ["service", "ready"],
    queryFn: ({ signal }) => api.getReady(signal),
    refetchInterval: 30_000,
    retry: 0,
  });

  return {
    healthQuery,
    readyQuery,
    isLive: healthQuery.data?.data.ready === true,
    isReady: readyQuery.data?.data.ready === true,
  };
}
