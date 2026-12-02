"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { AlertTriangle, FileText } from "lucide-react";

import { needsReview, quoteState, type EvidenceSource } from "@/lib/evidence";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";

/** Warning listing factual fields whose numbers could not be found anywhere in the contract text. */
export function UnverifiedDetails({ fields }: { fields?: string[] }) {
  const { t } = useI18n();
  const names = useFieldNames(fields ?? []);
  if (!fields?.length) return null;
  return <Warning>{interpolate(t.analysis.unverifiedDetails, { fields: names })}</Warning>;
}

function useFieldNames(fields: string[]): string {
  const { t, locale } = useI18n();
  return fields.map((field) => t.analysis.fieldNames[field] ?? field).join(locale === "ar" ? "، " : ", ");
}

function Warning({ children }: { children: ReactNode }) {
  return (
    <p className="flex items-start gap-1.5 rounded-md bg-amber-50 px-2 py-1.5 text-xs text-amber-800">
      <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      {children}
    </p>
  );
}

/** Numbers in the contract but not in the item's own quote, and claim/quote contradictions. */
function QuoteChecks({ source }: { source: EvidenceSource }) {
  const { t } = useI18n();
  const notInQuote = useFieldNames(source.not_in_quote_fields ?? []);
  return (
    <>
      <UnverifiedDetails fields={source.unverified_fields} />
      {source.not_in_quote_fields?.length ? <Warning>{interpolate(t.analysis.notInQuote, { fields: notInQuote })}</Warning> : null}
      {source.review_flags?.map((flag) => (
        <Warning key={flag}>{t.analysis.reviewFlags[flag] ?? t.analysis.needsReview}</Warning>
      ))}
    </>
  );
}

/** Small badge for items the server could not fully check against the document. */
export function NeedsReviewBadge({ source }: { source: EvidenceSource }) {
  const { t } = useI18n();
  if (!needsReview(source)) return null;
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-amber-600/25 ring-inset">
      <AlertTriangle className="size-3" aria-hidden />
      {t.analysis.needsReview}
    </span>
  );
}

/**
 * The verbatim contract text behind a finding, linked to its page in the document viewer. "Found"
 * means the quote exists in the document; it never vouches for the interpretation beside it.
 */
export function SourceQuote({ source, contractId }: { source: EvidenceSource; contractId: string }) {
  const { t } = useI18n();
  const state = quoteState(source);
  if (state === "no_quote") {
    // No quote: nothing in the contract backs this item, so it must not read as extracted fact.
    return (
      <div className="space-y-1.5">
        <Warning>{t.analysis.noQuoteWarning}</Warning>
        <QuoteChecks source={source} />
      </div>
    );
  }

  return (
    <figure className="space-y-1.5">
      <blockquote
        dir="auto"
        className="border-s-2 border-primary/40 bg-muted/50 py-2 ps-3 pe-2 text-sm leading-relaxed text-foreground/90"
      >
        “{source.source_text}”
      </blockquote>
      <figcaption className="flex flex-wrap items-center gap-2 text-xs">
        {state === "found" && source.page_number ? (
          <Link
            href={`/contracts/${contractId}?page=${source.page_number}`}
            className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
          >
            <FileText className="size-3.5" aria-hidden />
            {interpolate(t.analysis.quoteFound, { page: source.page_number })}
          </Link>
        ) : state === "found" ? (
          <span className="inline-flex items-center gap-1 text-muted-foreground">
            <FileText className="size-3.5" aria-hidden />
            {t.analysis.quoteFoundNoPage}
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 text-amber-700">
            <AlertTriangle className="size-3.5 shrink-0" aria-hidden />
            {t.analysis.unverified}
          </span>
        )}
      </figcaption>
      <QuoteChecks source={source} />
    </figure>
  );
}
