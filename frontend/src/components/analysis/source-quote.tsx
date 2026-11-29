"use client";

import Link from "next/link";
import { AlertTriangle, FileText } from "lucide-react";

import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import type { SourceRef } from "@/types/api";

/** Warning listing factual fields whose numbers could not be found in the contract text. */
export function UnverifiedDetails({ fields }: { fields?: string[] }) {
  const { t, locale } = useI18n();
  if (!fields?.length) return null;
  const names = fields.map((field) => t.analysis.fieldNames[field] ?? field).join(locale === "ar" ? "، " : ", ");
  return (
    <p className="flex items-start gap-1.5 rounded-md bg-amber-50 px-2 py-1.5 text-xs text-amber-800">
      <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      {interpolate(t.analysis.unverifiedDetails, { fields: names })}
    </p>
  );
}

/** The verbatim contract text behind a finding, linked to its page in the document viewer. */
export function SourceQuote({ source, contractId }: { source: SourceRef; contractId: string }) {
  const { t } = useI18n();
  if (!source.source_text) {
    // No quote: nothing in the contract backs this item, so it must not read as extracted fact.
    return (
      <div className="space-y-1.5">
        <p className="flex items-start gap-1.5 text-xs text-amber-700">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          {t.analysis.noQuoteWarning}
        </p>
        <UnverifiedDetails fields={source.unverified_fields} />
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
        {source.source_verified && source.page_number ? (
          <Link
            href={`/contracts/${contractId}?page=${source.page_number}`}
            className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
          >
            <FileText className="size-3.5" aria-hidden />
            {interpolate(t.analysis.openPage, { page: source.page_number })}
          </Link>
        ) : null}
        {!source.source_verified ? (
          <span className="inline-flex items-center gap-1 text-amber-700">
            <AlertTriangle className="size-3.5 shrink-0" aria-hidden />
            {t.analysis.unverified}
          </span>
        ) : null}
      </figcaption>
      <UnverifiedDetails fields={source.unverified_fields} />
    </figure>
  );
}
