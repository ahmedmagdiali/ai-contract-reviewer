/**
 * What the server checked about a quoted item, in the terms the UI may use.
 *
 * "found" only means the quoted text exists in the document (and on which page). It says nothing about
 * whether the AI's title, description or risk level follow from it, so the UI must never call an item
 * or an answer "verified" or "supported" because its quote was found.
 */

export interface EvidenceSource {
  source_text: string | null;
  page_number: number | null;
  source_verified: boolean;
  /** Numbers not found anywhere in the contract. */
  unverified_fields?: string[];
  /** Numbers found in the contract, but not in this item's own quote (may come from another clause). */
  not_in_quote_fields?: string[];
  /** Deterministic claim/quote contradictions, e.g. "unlimited_claim_capped_quote". */
  review_flags?: string[];
}

export type QuoteState = "found" | "not_found" | "no_quote";

export function quoteState(source: EvidenceSource): QuoteState {
  if (!source.source_text) return "no_quote";
  return source.source_verified ? "found" : "not_found";
}

/** Whether the item carries any server warning a reader should check before relying on it. */
export function needsReview(source: EvidenceSource): boolean {
  return (
    quoteState(source) !== "found" ||
    Boolean(source.unverified_fields?.length) ||
    Boolean(source.not_in_quote_fields?.length) ||
    Boolean(source.review_flags?.length)
  );
}

// Must match PROVIDER_CHANGED_ERROR in backend/app/services/contract_analysis/engine.py.
export const PROVIDER_CHANGED_ERROR =
  "Your AI provider changed after you started this analysis, so the contract was not sent. " +
  "Start a new analysis to use the current provider.";

/** Pages listed for a message: "3, 7, 9" (Arabic uses its own comma). */
export function pageList(pages: number[], locale: string): string {
  return pages.join(locale === "ar" ? "، " : ", ");
}
