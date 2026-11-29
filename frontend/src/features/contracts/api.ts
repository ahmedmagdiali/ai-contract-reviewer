import { apiFetch, csrfHeaders, NetworkError, toApiError } from "@/lib/api-client";
import type { Contract, ContractList, ContractPage, ContractStats, PublicConfig } from "@/types/api";

export const contractsApi = {
  config: () => apiFetch<PublicConfig>("/api/config"),
  list: (limit: number, offset: number) =>
    apiFetch<ContractList>(`/api/contracts?limit=${limit}&offset=${offset}`),
  stats: () => apiFetch<ContractStats>("/api/contracts/stats"),
  get: (id: string) => apiFetch<Contract>(`/api/contracts/${encodeURIComponent(id)}`),
  pages: (id: string) => apiFetch<ContractPage[]>(`/api/contracts/${encodeURIComponent(id)}/pages`),
  remove: (id: string) => apiFetch<void>(`/api/contracts/${encodeURIComponent(id)}`, { method: "DELETE" }),
  reextract: (id: string) =>
    apiFetch<Contract>(`/api/contracts/${encodeURIComponent(id)}/extract`, { method: "POST" }),
  fileUrl: (id: string) => `/api/contracts/${encodeURIComponent(id)}/file`,
  pageImageUrl: (id: string, page: number) => `/api/contracts/${encodeURIComponent(id)}/pages/${page}/image`,
};

/**
 * Upload with progress reporting. `fetch` cannot report upload progress, so this uses XHR.
 * `onUploaded` fires when the bytes are sent and the server starts extracting text.
 */
export function uploadContract(
  file: File,
  title: string | undefined,
  callbacks: { onProgress: (percent: number) => void; onUploaded: () => void },
  signal?: AbortSignal,
): Promise<Contract> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("file", file);
    if (title) form.append("title", title);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/contracts");
    xhr.setRequestHeader("Accept", "application/json");
    for (const [key, value] of Object.entries(csrfHeaders())) xhr.setRequestHeader(key, value);

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) callbacks.onProgress(Math.round((event.loaded / event.total) * 100));
    };
    xhr.upload.onload = () => callbacks.onUploaded();
    xhr.onerror = () => reject(new NetworkError());
    xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    xhr.onload = async () => {
      const response = new Response(xhr.responseText || null, {
        status: xhr.status,
        headers: { "Content-Type": xhr.getResponseHeader("Content-Type") ?? "application/json" },
      });
      if (response.ok) resolve((await response.json()) as Contract);
      else reject(await toApiError(response));
    };
    signal?.addEventListener("abort", () => xhr.abort());
    xhr.send(form);
  });
}
