import { apiFetch, csrfHeaders, NetworkError, toApiError } from "@/lib/api-client";
import type { ChatConversation, ChatConversationDetail, ChatMessage, SendMessageResponse } from "@/types/api";

const base = (contractId: string) => `/api/contracts/${encodeURIComponent(contractId)}/conversations`;

export const chatApi = {
  list: (contractId: string) => apiFetch<ChatConversation[]>(base(contractId)),
  create: (contractId: string) =>
    apiFetch<ChatConversation>(base(contractId), { method: "POST", body: JSON.stringify({ consent: true }) }),
  get: (contractId: string, conversationId: string) =>
    apiFetch<ChatConversationDetail>(`${base(contractId)}/${encodeURIComponent(conversationId)}`),
  remove: (contractId: string, conversationId: string) =>
    apiFetch<void>(`${base(contractId)}/${encodeURIComponent(conversationId)}`, { method: "DELETE" }),
  send: (contractId: string, conversationId: string, content: string, clientMessageId: string) =>
    apiFetch<SendMessageResponse>(`${base(contractId)}/${encodeURIComponent(conversationId)}/messages`, {
      method: "POST",
      body: JSON.stringify({ content, client_message_id: clientMessageId }),
    }),
};

/** One id per message, reused if the same message is retried, so the server never answers twice. */
export function newClientMessageId(): string {
  return crypto.randomUUID().replace(/-/g, "");
}

export type ChatStreamEvent =
  | { type: "message"; user_message: ChatMessage; assistant_message: ChatMessage }
  /** Unverified answer text while it is generated: never rendered with citations or evidence. */
  | { type: "delta"; text: string }
  /** The stored, verified reply (same shape as in the conversation). */
  | { type: "done"; assistant_message: ChatMessage };

/**
 * Sends a message and reads the answer as Server-Sent Events. Aborting `signal` closes the
 * connection, which stops generation on the server. Throws ApiError for refusals (sent before the
 * stream opens), NetworkError if the connection fails, and the AbortError when aborted.
 */
export async function streamMessage(
  contractId: string,
  conversationId: string,
  content: string,
  clientMessageId: string,
  { signal, onEvent }: { signal: AbortSignal; onEvent: (event: ChatStreamEvent) => void },
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${base(contractId)}/${encodeURIComponent(conversationId)}/messages/stream`, {
      method: "POST",
      headers: { Accept: "text/event-stream", "Content-Type": "application/json", ...csrfHeaders() },
      body: JSON.stringify({ content, client_message_id: clientMessageId }),
      credentials: "same-origin",
      signal,
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new NetworkError();
  }
  if (!response.ok) throw await toApiError(response);
  if (!response.body) throw new NetworkError();

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let finished = false;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      let boundary: number;
      while ((boundary = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const event = parseEvent(block);
        if (event) {
          if (event.type === "done") finished = true;
          onEvent(event);
        }
      }
    }
  } catch (error) {
    if (signal.aborted) throw error;
    throw new NetworkError();
  }
  // The connection closed before the reply was stored: its outcome is unknown.
  if (!finished) throw new NetworkError();
}

function parseEvent(block: string): ChatStreamEvent | null {
  let name = "";
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event: ")) name = line.slice(7);
    else if (line.startsWith("data: ")) data += line.slice(6);
  }
  if (!name || !data) return null;
  return { type: name, ...JSON.parse(data) } as ChatStreamEvent;
}
