"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { AnalysisStatus } from "@/types/api";

import { analysisApi } from "./api";

const POLL_MS = 2500;

export const analysisKeys = {
  provider: ["ai", "provider"] as const,
  settings: ["ai", "settings"] as const,
  runs: (contractId: string) => ["analyses", "contract", contractId] as const,
  run: (runId: string) => ["analyses", "run", runId] as const,
};

export function isActive(status: AnalysisStatus | undefined): boolean {
  return status === "queued" || status === "running";
}

export function useAiProvider() {
  return useQuery({ queryKey: analysisKeys.provider, queryFn: analysisApi.provider });
}

export function useAnalysisRuns(contractId: string) {
  return useQuery({
    queryKey: analysisKeys.runs(contractId),
    queryFn: () => analysisApi.list(contractId),
    // Keep polling while the newest run is still being processed by the worker.
    refetchInterval: (query) => (isActive(query.state.data?.[0]?.status) ? POLL_MS : false),
  });
}

export function useAnalysisRun(runId: string | undefined) {
  return useQuery({
    queryKey: analysisKeys.run(runId ?? ""),
    queryFn: () => analysisApi.get(runId as string),
    enabled: Boolean(runId),
    refetchInterval: (query) => (isActive(query.state.data?.status) ? POLL_MS : false),
  });
}

export function useStartAnalysis(contractId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => analysisApi.start(contractId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: analysisKeys.runs(contractId) }),
  });
}

export function useAiSettings() {
  return useQuery({ queryKey: analysisKeys.settings, queryFn: analysisApi.settings });
}

export function useSaveAiSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: analysisApi.saveSettings,
    onSuccess: (settings) => {
      queryClient.setQueryData(analysisKeys.settings, settings);
      return queryClient.invalidateQueries({ queryKey: analysisKeys.provider });
    },
  });
}

export function useTestAiSettings() {
  return useMutation({ mutationFn: analysisApi.testSettings });
}
