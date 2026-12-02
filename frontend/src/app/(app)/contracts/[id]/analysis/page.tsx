"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { AlertTriangle, ArrowLeft, ArrowRight, History, Info, Loader2 } from "lucide-react";

import { AnalysisStatusBadge } from "@/components/analysis/analysis-status-badge";
import {
  ClausesSection,
  DatesSection,
  MissingClausesSection,
  ObligationsSection,
  PaymentsSection,
  RisksSection,
  SECTION_ICONS,
  SummarySection,
} from "@/components/analysis/analysis-sections";
import { RISK_ORDER, RiskBadge, riskStyles } from "@/components/analysis/risk-badge";
import { StartAnalysisButton } from "@/components/analysis/start-analysis-button";
import { QueryError } from "@/components/query-error";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { isActive, useAnalysisRun, useAnalysisRuns } from "@/features/analysis/hooks";
import { useContract } from "@/features/contracts/hooks";
import { PROVIDER_CHANGED_ERROR, pageList } from "@/lib/evidence";
import { formatDateTime, formatNumber, interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";
import type { AnalysisModuleName, AnalysisRun, Contract, RisksOutput, SummaryOutput } from "@/types/api";

const SECTION_ORDER: AnalysisModuleName[] = [
  "summary",
  "risks",
  "obligations",
  "payments",
  "dates",
  "clauses",
  "missing_clauses",
];

export default function AnalysisPage() {
  return (
    <Suspense fallback={<Skeleton className="h-96 rounded-xl" />}>
      <AnalysisView />
    </Suspense>
  );
}

function AnalysisView() {
  const { t, dir } = useI18n();
  const { id } = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const contract = useContract(id);
  const runs = useAnalysisRuns(id);
  const runId = searchParams.get("run") ?? runs.data?.[0]?.id;
  const run = useAnalysisRun(runId);
  const BackIcon = dir === "rtl" ? ArrowRight : ArrowLeft;

  if (contract.isError) return <QueryError error={contract.error} onRetry={() => contract.refetch()} />;

  return (
    <>
      <Link
        href={`/contracts/${id}`}
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <BackIcon className="size-4" aria-hidden />
        {contract.data?.title ?? t.contract.backToList}
      </Link>

      {contract.isPending || runs.isPending ? (
        <Skeleton className="h-96 rounded-xl" />
      ) : runs.isError ? (
        <QueryError error={runs.error} onRetry={() => runs.refetch()} />
      ) : !runId ? (
        <div className="mx-auto max-w-md rounded-xl border bg-card p-8 text-center">
          <h1 className="text-lg font-semibold">{t.analysis.pageTitle}</h1>
          <p className="mt-2 text-sm text-muted-foreground">{t.analysis.notAnalyzed}</p>
          <div className="mt-6">
            <StartAnalysisButton contract={contract.data} label={t.analysis.start} />
          </div>
        </div>
      ) : run.isPending ? (
        <Skeleton className="h-96 rounded-xl" />
      ) : run.isError ? (
        <QueryError error={run.error} onRetry={() => run.refetch()} />
      ) : (
        <RunView contract={contract.data} run={run.data} history={runs.data} />
      )}
    </>
  );
}

function RunView({ contract, run, history }: { contract: Contract; run: AnalysisRun; history: { id: string; created_at: string; provider_label: string }[] }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const results = Object.fromEntries(run.results.map((result) => [result.module, result])) as Partial<
    Record<AnalysisModuleName, AnalysisRun["results"][number]>
  >;
  const summary = results.summary?.output as SummaryOutput | undefined;
  const risks = (results.risks?.output as RisksOutput | undefined)?.findings ?? [];
  const active = isActive(run.status);

  return (
    <>
      <header className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-semibold tracking-tight">{t.analysis.pageTitle}</h1>
            <AnalysisStatusBadge status={run.status} />
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {interpolate(t.analysis.sentTo, { provider: run.provider_label, model: run.model })} ·{" "}
            {formatDateTime(run.created_at, locale)}
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {history.length > 1 ? (
            <label className="flex items-center gap-2 text-sm">
              <span className="text-muted-foreground">{t.analysis.previousRuns}</span>
              <select
                className="h-8 rounded-lg border bg-background px-2 text-sm"
                value={run.id}
                onChange={(event) => router.replace(`/contracts/${contract.id}/analysis?run=${event.target.value}`)}
              >
                {history.map((item) => (
                  <option key={item.id} value={item.id}>
                    {interpolate(t.analysis.runLabel, { date: formatDateTime(item.created_at, locale), provider: item.provider_label })}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          {!active && contract.extraction_status === "completed" ? (
            <div className="w-full sm:w-auto">
              <StartAnalysisButton contract={contract} label={t.analysis.rerun} variant="outline" />
            </div>
          ) : null}
        </div>
      </header>

      {run.stale ? (
        <Alert className="mb-4 border-amber-300 bg-amber-50 text-amber-900">
          <History aria-hidden />
          <AlertTitle>{t.analysis.staleTitle}</AlertTitle>
          <AlertDescription>{t.analysis.staleBody}</AlertDescription>
        </Alert>
      ) : null}

      {run.pages_without_text?.length ? (
        <Alert className="mb-4 border-amber-300 bg-amber-50 text-amber-900">
          <AlertTriangle aria-hidden />
          <AlertDescription>
            {interpolate(t.analysis.pagesWithoutText, { pages: pageList(run.pages_without_text, locale) })}
          </AlertDescription>
        </Alert>
      ) : null}

      <Alert className="mb-6">
        <Info aria-hidden />
        <AlertDescription>
          <p>{t.analysis.disclaimer}</p>
          <p className="mt-1">{t.analysis.quoteMeaning}</p>
        </AlertDescription>
      </Alert>

      {active ? (
        <div className="flex flex-col items-center gap-3 rounded-xl border bg-card px-6 py-16 text-center" aria-live="polite">
          <Loader2 className="size-8 animate-spin text-primary" aria-hidden />
          <p className="font-medium">{t.analysis.status[run.status]}</p>
          <p className="max-w-md text-sm text-muted-foreground">{t.analysis.inProgressHint}</p>
        </div>
      ) : run.status === "failed" && run.results.every((result) => result.status === "failed") ? (
        <Alert variant="destructive">
          <AlertTriangle aria-hidden />
          <AlertTitle>{t.analysis.status.failed}</AlertTitle>
          <AlertDescription>{run.error === PROVIDER_CHANGED_ERROR ? t.analysis.providerChanged : run.error}</AlertDescription>
        </Alert>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[13rem_minmax(0,1fr)]">
          <nav aria-label={t.analysis.pageTitle} className="hidden lg:block">
            <ul className="sticky top-20 space-y-1 text-sm">
              {SECTION_ORDER.map((module) => {
                const Icon = SECTION_ICONS[module];
                return (
                  <li key={module}>
                    <a href={`#section-${module}`} className="flex items-center gap-2 rounded-md px-2 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground">
                      <Icon className="size-4" aria-hidden />
                      {t.analysis.sections[module]}
                    </a>
                  </li>
                );
              })}
            </ul>
          </nav>

          <div className="min-w-0 space-y-6">
            <RiskOverview overall={summary?.overall_risk} reason={summary?.overall_risk_reason} risks={risks} />
            <SummarySection result={results.summary} contractId={contract.id} />
            <RisksSection result={results.risks} contractId={contract.id} />
            <ObligationsSection result={results.obligations} contractId={contract.id} />
            <PaymentsSection result={results.payments} contractId={contract.id} />
            <DatesSection result={results.dates} contractId={contract.id} />
            <ClausesSection result={results.clauses} contractId={contract.id} />
            <MissingClausesSection
              result={results.missing_clauses}
              contractId={contract.id}
              pagesWithoutText={run.pages_without_text}
            />
          </div>
        </div>
      )}
    </>
  );
}

function RiskOverview({ overall, reason, risks }: { overall?: SummaryOutput["overall_risk"]; reason?: string; risks: RisksOutput["findings"] }) {
  const { t, locale } = useI18n();
  return (
    <section className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
      <div className="rounded-xl border bg-card p-5">
        <p className="text-sm text-muted-foreground">{t.analysis.overallRisk}</p>
        <div className="mt-2">{overall ? <RiskBadge level={overall} className="px-3 py-1 text-sm" /> : "—"}</div>
        {reason ? (
          <p className="mt-3 text-sm leading-relaxed" dir="auto">
            {reason}
          </p>
        ) : null}
      </div>
      <a href="#section-risks" className="grid grid-cols-4 gap-2 rounded-xl border bg-card p-5 hover:bg-muted/40">
        {RISK_ORDER.map((level) => (
          <div key={level} className="text-center">
            <div className={cn("mx-auto h-1.5 w-8 rounded-full", riskStyles[level].bar)} aria-hidden />
            <div className="mt-2 text-2xl font-semibold tabular-nums">
              {formatNumber(risks.filter((finding) => finding.risk_level === level).length, locale)}
            </div>
            <div className="text-xs text-muted-foreground">{t.analysis.risk[level]}</div>
          </div>
        ))}
      </a>
    </section>
  );
}
