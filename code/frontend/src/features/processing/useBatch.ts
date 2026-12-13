import { useQuery } from "@tanstack/react-query";
import { batches } from "@/services/api/batches";
export function useBatch(id: string) {
  return useQuery({
    queryKey: ["batch", id],
    queryFn: ({ signal }) => batches.get(id, signal),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data?.pending ? 1000 : false),
  });
}
