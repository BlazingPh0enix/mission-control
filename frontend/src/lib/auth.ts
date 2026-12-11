import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Me } from "./api";

export const ME_KEY = ["me"] as const;

export function useMe() {
  return useQuery<Me | null>({
    queryKey: ME_KEY,
    queryFn: async () => {
      try {
        return await api.get<Me>("/api/auth/me");
      } catch (error) {
        const status = (error as { status?: number }).status;
        if (status === 401) return null;
        throw error;
      }
    },
  });
}

export function useSetMe() {
  const qc = useQueryClient();
  return (me: Me | null) => qc.setQueryData<Me | null>(ME_KEY, me);
}
