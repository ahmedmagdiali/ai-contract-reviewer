"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { contractsApi } from "./api";

export const contractKeys = {
  all: ["contracts"] as const,
  list: (limit: number, offset: number) => ["contracts", "list", limit, offset] as const,
  stats: ["contracts", "stats"] as const,
  detail: (id: string) => ["contracts", "detail", id] as const,
  pages: (id: string) => ["contracts", "pages", id] as const,
};

export function usePublicConfig() {
  return useQuery({ queryKey: ["config"], queryFn: contractsApi.config, staleTime: Infinity });
}

export function useContracts(limit: number, offset: number) {
  return useQuery({
    queryKey: contractKeys.list(limit, offset),
    queryFn: () => contractsApi.list(limit, offset),
    placeholderData: keepPreviousData,
  });
}

export function useContractStats() {
  return useQuery({ queryKey: contractKeys.stats, queryFn: contractsApi.stats });
}

export function useContract(id: string) {
  return useQuery({ queryKey: contractKeys.detail(id), queryFn: () => contractsApi.get(id) });
}

export function useContractPages(id: string, enabled: boolean) {
  return useQuery({ queryKey: contractKeys.pages(id), queryFn: () => contractsApi.pages(id), enabled });
}

export function useDeleteContract() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: contractsApi.remove,
    onSuccess: (_, id) => {
      queryClient.removeQueries({ queryKey: contractKeys.detail(id) });
      queryClient.removeQueries({ queryKey: contractKeys.pages(id) });
      return queryClient.invalidateQueries({ queryKey: contractKeys.all });
    },
  });
}

export function useReextractContract() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: contractsApi.reextract,
    onSuccess: (contract) => {
      queryClient.setQueryData(contractKeys.detail(contract.id), contract);
      return queryClient.invalidateQueries({ queryKey: contractKeys.all });
    },
  });
}
