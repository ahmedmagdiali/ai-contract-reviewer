"use client";

import Link from "next/link";
import { AlertTriangle, FileText } from "lucide-react";

import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import type { SourceRef } from "@/types/api";

/** The verbatim contract text behind a finding, linked to its page in the document viewer. */
export function SourceQuote({ source, contractId }: { source: SourceRef; contractId: string }) {
  const { t } = useI18n();
  if (!source.source_text) return null;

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
    </figure>
  );
}
