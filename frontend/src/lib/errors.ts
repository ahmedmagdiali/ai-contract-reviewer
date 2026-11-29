import { ApiError, NetworkError } from "@/lib/api-client";
import type { Dictionary } from "@/lib/i18n/dictionaries";

/** Translate an error into a user-facing message. Backend messages are English-only, so known codes map to the dictionary. */
export function describeError(error: unknown, t: Dictionary): string {
  if (error instanceof NetworkError) return t.common.networkError;
  if (error instanceof ApiError) return t.errorCodes[error.code] ?? t.common.unknownError;
  return t.common.unknownError;
}
