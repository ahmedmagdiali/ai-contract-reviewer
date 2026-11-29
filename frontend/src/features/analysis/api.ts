import { apiFetch } from "@/lib/api-client";
import type {
  AiProviderInfo,
  AiSettings,
  AiSettingsUpdate,
  AiTestResult,
  AnalysisRun,
  AnalysisRunSummary,
} from "@/types/api";

export const analysisApi = {
  provider: () => apiFetch<AiProviderInfo>("/api/ai/provider"),
  start: (contractId: string) =>
    apiFetch<AnalysisRunSummary>(`/api/contracts/${encodeURIComponent(contractId)}/analyses`, {
      method: "POST",
      body: JSON.stringify({ consent: true }),
    }),
  list: (contractId: string) =>
    apiFetch<AnalysisRunSummary[]>(`/api/contracts/${encodeURIComponent(contractId)}/analyses`),
  get: (runId: string) => apiFetch<AnalysisRun>(`/api/analyses/${encodeURIComponent(runId)}`),
  settings: () => apiFetch<AiSettings>("/api/ai/settings"),
  saveSettings: (input: AiSettingsUpdate) =>
    apiFetch<AiSettings>("/api/ai/settings", { method: "PUT", body: JSON.stringify(input) }),
  testSettings: () => apiFetch<AiTestResult>("/api/ai/settings/test", { method: "POST" }),
};
