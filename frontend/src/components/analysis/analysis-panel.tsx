"use client";

import Link from "next/link";
import { ArrowUpRight, Sparkles } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { isActive, useAnalysisRuns } from "@/features/analysis/hooks";
import { formatDateTime } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import type { Contract } from "@/types/api";

import { AnalysisStatusBadge } from "./analysis-status-badge";
import { StartAnalysisButton } from "./start-analysis-button";

/** Sidebar card on the contract page: latest analysis status and the entry point to run one. */
export function AnalysisPanel({ contract }: { contract: Contract }) {
  const { t, locale } = useI18n();
  const runs = useAnalysisRuns(contract.id);
  const latest = runs.data?.[0];
  const canAnalyze = contract.extraction_status === "completed";

  return (
    <section className="rounded-xl border bg-card p-5">
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <Sparkles className="size-4 text-primary" aria-hidden />
        {t.analysis.title}
      </h2>

      {runs.isPending ? (
        <Skeleton className="mt-4 h-16" />
      ) : latest ? (
        <div className="mt-3 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <AnalysisStatusBadge status={latest.status} />
            <span className="text-xs text-muted-foreground">{formatDateTime(latest.created_at, locale)}</span>
          </div>
          {latest.stale ? <p className="text-xs text-amber-800">{t.analysis.staleTitle}</p> : null}
          <Button asChild className="w-full">
            <Link href={`/contracts/${contract.id}/analysis?run=${latest.id}`}>
              {t.analysis.view}
              <ArrowUpRight aria-hidden />
            </Link>
          </Button>
          {canAnalyze && !isActive(latest.status) ? (
            <StartAnalysisButton contract={contract} label={t.analysis.rerun} variant="outline" />
          ) : null}
        </div>
      ) : (
        <div className="mt-2 space-y-4">
          <p className="text-sm leading-relaxed text-muted-foreground">
            {canAnalyze ? t.analysis.notAnalyzed : t.analysis.needsText}
          </p>
          {canAnalyze ? <StartAnalysisButton contract={contract} label={t.analysis.start} /> : null}
        </div>
      )}
    </section>
  );
}
