"use client";

import { useState, type ReactNode } from "react";
import { AlertTriangle, CalendarClock, CircleDollarSign, FileWarning, ListChecks, ScrollText, ShieldAlert } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { pageList } from "@/lib/evidence";
import { formatDate, interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";
import type {
  AnalysisModuleName,
  AnalysisResult,
  ClausesOutput,
  DatesOutput,
  Finding,
  MissingClausesOutput,
  ObligationsOutput,
  PaymentsOutput,
  RiskLevel,
  RisksOutput,
  SummaryOutput,
} from "@/types/api";

import { RISK_ORDER, RiskBadge, riskStyles } from "./risk-badge";
import { NeedsReviewBadge, SourceQuote, UnverifiedDetails } from "./source-quote";

export const SECTION_ICONS: Record<AnalysisModuleName, typeof ShieldAlert> = {
  summary: ScrollText,
  risks: ShieldAlert,
  obligations: ListChecks,
  payments: CircleDollarSign,
  dates: CalendarClock,
  clauses: ScrollText,
  missing_clauses: FileWarning,
};

function Section({ module, result, children }: { module: AnalysisModuleName; result?: AnalysisResult; children: (output: never) => ReactNode }) {
  const { t } = useI18n();
  const Icon = SECTION_ICONS[module];
  return (
    <section id={`section-${module}`} className="scroll-mt-24 rounded-xl border bg-card">
      <h2 className="flex items-center gap-2 border-b px-5 py-3.5 font-semibold">
        <Icon className="size-4 text-primary" aria-hidden />
        {t.analysis.sections[module]}
      </h2>
      <div className="p-5">
        {!result ? null : result.status === "failed" || !result.output ? (
          <Alert variant="destructive">
            <AlertTriangle aria-hidden />
            <AlertDescription>{interpolate(t.analysis.moduleFailed, { error: result.error ?? "" })}</AlertDescription>
          </Alert>
        ) : (
          children(result.output as never)
        )}
      </div>
    </section>
  );
}

function Empty() {
  const { t } = useI18n();
  return <p className="text-sm text-muted-foreground">{t.analysis.none}</p>;
}

function Labelled({ label, children, tone }: { label: string; children: ReactNode; tone?: "interpretation" }) {
  return (
    <div className={cn("text-sm", tone === "interpretation" && "rounded-lg bg-primary/5 px-3 py-2")}>
      <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{label}</p>
      <p className="mt-0.5 leading-relaxed" dir="auto">
        {children}
      </p>
    </div>
  );
}

/** Card for any finding-like item: facts, quote with page link, then interpretation and action. */
function FindingCard({
  contractId,
  title,
  level,
  meta,
  facts,
  item,
}: {
  contractId: string;
  title: string;
  level?: RiskLevel;
  meta?: ReactNode;
  facts?: ReactNode;
  item: Partial<Finding> & {
    source_text?: string | null;
    page_number?: number | null;
    source_verified?: boolean;
    unverified_fields?: string[];
    not_in_quote_fields?: string[];
    review_flags?: string[];
  };
}) {
  const { t } = useI18n();
  const source = {
    source_text: item.source_text ?? null,
    page_number: item.page_number ?? null,
    source_verified: Boolean(item.source_verified),
    unverified_fields: item.unverified_fields,
    not_in_quote_fields: item.not_in_quote_fields,
    review_flags: item.review_flags,
  };
  return (
    <article className="relative overflow-hidden rounded-lg border bg-background p-4 ps-5">
      {level ? <span className={cn("absolute inset-y-0 start-0 w-1", riskStyles[level].bar)} aria-hidden /> : null}
      <header className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="font-medium" dir="auto">
          {title}
        </h3>
        <div className="flex flex-wrap items-center gap-1.5">
          {item.source_text !== undefined ? <NeedsReviewBadge source={source} /> : null}
          {level ? <RiskBadge level={level} /> : null}
        </div>
      </header>
      {meta ? <div className="mt-1 text-xs text-muted-foreground">{meta}</div> : null}
      <div className="mt-3 space-y-3">
        {facts}
        {item.description ? <Labelled label={t.analysis.contractSays}>{item.description}</Labelled> : null}
        {item.source_text !== undefined ? <SourceQuote contractId={contractId} source={source} /> : null}
        {item.explanation ? (
          <Labelled label={t.analysis.interpretation} tone="interpretation">
            {item.explanation}
          </Labelled>
        ) : null}
        {item.suggested_action ? <Labelled label={t.analysis.suggestedAction}>{item.suggested_action}</Labelled> : null}
      </div>
    </article>
  );
}

export function SummarySection({ result }: { result?: AnalysisResult; contractId: string }) {
  const { t } = useI18n();
  return (
    <Section module="summary" result={result}>
      {(output: SummaryOutput) => (
        <div className="space-y-5">
          <p className="leading-relaxed" dir="auto">
            {output.summary}
          </p>
          <dl className="grid gap-4 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-muted-foreground">{t.analysis.contractType}</dt>
              <dd className="mt-0.5 font-medium" dir="auto">{output.contract_type ?? t.analysis.notStated}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">{t.analysis.governingLaw}</dt>
              <dd className="mt-0.5 font-medium" dir="auto">{output.governing_law ?? t.analysis.notStated}</dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-muted-foreground">{t.analysis.parties}</dt>
              <dd className="mt-1 flex flex-wrap gap-2">
                {output.parties.length === 0
                  ? t.analysis.notStated
                  : output.parties.map((party) => (
                      <span key={party.name} className="rounded-md border px-2 py-1" dir="auto">
                        <span className="font-medium">{party.name}</span>
                        {party.role ? <span className="text-muted-foreground"> · {party.role}</span> : null}
                      </span>
                    ))}
              </dd>
            </div>
          </dl>
          {output.key_points.length ? (
            <div>
              <h3 className="text-sm font-medium text-muted-foreground">{t.analysis.keyPoints}</h3>
              <ul className="mt-2 list-disc space-y-1 ps-5 text-sm leading-relaxed">
                {output.key_points.map((point) => (
                  <li key={point} dir="auto">{point}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      )}
    </Section>
  );
}

export function RisksSection({ result, contractId }: { result?: AnalysisResult; contractId: string }) {
  const { t } = useI18n();
  const [filter, setFilter] = useState<RiskLevel | "all">("all");
  return (
    <Section module="risks" result={result}>
      {(output: RisksOutput) => {
        const sorted = [...output.findings].sort((a, b) => RISK_ORDER.indexOf(a.risk_level) - RISK_ORDER.indexOf(b.risk_level));
        const visible = filter === "all" ? sorted : sorted.filter((finding) => finding.risk_level === filter);
        const levels = RISK_ORDER.filter((level) => sorted.some((finding) => finding.risk_level === level));
        if (sorted.length === 0) return <Empty />;
        return (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2" role="group" aria-label={t.analysis.sections.risks}>
              {(["all", ...levels] as const).map((level) => (
                <button
                  key={level}
                  type="button"
                  aria-pressed={filter === level}
                  onClick={() => setFilter(level)}
                  className={cn(
                    "rounded-full border px-3 py-1 text-sm transition-colors",
                    filter === level ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted",
                  )}
                >
                  {level === "all"
                    ? `${t.analysis.all} (${sorted.length})`
                    : `${t.analysis.risk[level]} (${sorted.filter((f) => f.risk_level === level).length})`}
                </button>
              ))}
            </div>
            {visible.map((finding, index) => (
              <FindingCard key={index} contractId={contractId} title={finding.title} level={finding.risk_level} item={finding} />
            ))}
          </div>
        );
      }}
    </Section>
  );
}

export function ObligationsSection({ result, contractId }: { result?: AnalysisResult; contractId: string }) {
  const { t } = useI18n();
  return (
    <Section module="obligations" result={result}>
      {(output: ObligationsOutput) =>
        output.obligations.length === 0 ? (
          <Empty />
        ) : (
          <div className="space-y-4">
            {output.obligations.map((item, index) => (
              <FindingCard
                key={index}
                contractId={contractId}
                title={item.obligation}
                level={item.risk_level}
                meta={
                  <span dir="auto">
                    {t.analysis.party}: <strong className="font-medium text-foreground">{item.party}</strong>
                    {item.deadline ? ` · ${t.analysis.deadline}: ${item.deadline}` : ""}
                  </span>
                }
                item={item}
              />
            ))}
          </div>
        )
      }
    </Section>
  );
}

export function PaymentsSection({ result, contractId }: { result?: AnalysisResult; contractId: string }) {
  const { t } = useI18n();
  return (
    <Section module="payments" result={result}>
      {(output: PaymentsOutput) => (
        <div className="space-y-4">
          <dl className="grid gap-4 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-muted-foreground">{t.analysis.totalValue}</dt>
              <dd className="mt-0.5 text-lg font-semibold" dir="auto">{output.total_contract_value ?? t.analysis.notStated}</dd>
              <div className="mt-1">
                <UnverifiedDetails fields={output.unverified_fields} />
              </div>
            </div>
            <div>
              <dt className="text-muted-foreground">{t.analysis.currency}</dt>
              <dd className="mt-0.5 text-lg font-semibold" dir="auto">{output.currency ?? t.analysis.notStated}</dd>
            </div>
          </dl>
          {output.terms.length === 0 ? (
            <Empty />
          ) : (
            output.terms.map((term, index) => (
              <FindingCard
                key={index}
                contractId={contractId}
                title={`${t.analysis.paymentKinds[term.kind] ?? term.kind}${term.amount ? ` · ${term.amount}` : ""}`}
                level={term.risk_level}
                meta={
                  <span dir="auto">
                    {[term.payer && `${t.analysis.payer}: ${term.payer}`, term.due && `${t.analysis.due}: ${term.due}`]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                }
                item={term}
              />
            ))
          )}
        </div>
      )}
    </Section>
  );
}

export function DatesSection({ result, contractId }: { result?: AnalysisResult; contractId: string }) {
  const { t, locale } = useI18n();
  return (
    <Section module="dates" result={result}>
      {(output: DatesOutput) => (
        <div className="space-y-5">
          <dl className="grid gap-4 text-sm sm:grid-cols-2">
            {[
              [t.analysis.termLength, output.term_length],
              [t.analysis.noticePeriod, output.notice_period],
              [t.analysis.autoRenewal, output.auto_renewal == null ? null : output.auto_renewal ? t.analysis.yes : t.analysis.no],
              [t.analysis.renewalTerms, output.renewal_terms],
            ].map(([label, value]) => (
              <div key={label}>
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="mt-0.5 font-medium" dir="auto">{value ?? t.analysis.notStated}</dd>
              </div>
            ))}
          </dl>
          <UnverifiedDetails fields={output.unverified_fields} />
          {output.dates.length === 0 ? (
            <Empty />
          ) : (
            <ol className="space-y-3 border-s ps-5">
              {output.dates.map((item, index) => (
                <li key={index} className="relative">
                  <span className="absolute -start-[1.6rem] top-1.5 size-2.5 rounded-full border-2 border-background bg-primary" aria-hidden />
                  <div className="flex flex-wrap items-baseline gap-x-3">
                    <span className="font-semibold tabular-nums">
                      {item.date ? formatDate(item.date, locale) : (item.date_text ?? t.analysis.notStated)}
                    </span>
                    <span className="text-xs font-medium text-muted-foreground">{t.analysis.dateKinds[item.kind] ?? item.kind}</span>
                    <NeedsReviewBadge source={item} />
                  </div>
                  <p className="mt-0.5 text-sm" dir="auto">{item.description}</p>
                  {item.date && item.date_text ? <p className="text-xs text-muted-foreground" dir="auto">{item.date_text}</p> : null}
                  <div className="mt-2">
                    <SourceQuote contractId={contractId} source={item} />
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </Section>
  );
}

export function ClausesSection({ result, contractId }: { result?: AnalysisResult; contractId: string }) {
  const { t } = useI18n();
  return (
    <Section module="clauses" result={result}>
      {(output: ClausesOutput) =>
        output.clauses.length === 0 ? (
          <Empty />
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {output.clauses.map((clause, index) => (
              <FindingCard
                key={index}
                contractId={contractId}
                title={clause.title}
                meta={t.analysis.clauseCategories[clause.category] ?? clause.category}
                facts={<Labelled label={t.analysis.contractSays}>{clause.summary}</Labelled>}
                item={{
                  source_text: clause.source_text,
                  page_number: clause.page_number,
                  source_verified: clause.source_verified,
                  unverified_fields: clause.unverified_fields,
                  not_in_quote_fields: clause.not_in_quote_fields,
                  review_flags: clause.review_flags,
                }}
              />
            ))}
          </div>
        )
      }
    </Section>
  );
}

export function MissingClausesSection({
  result,
  contractId,
  pagesWithoutText,
}: {
  result?: AnalysisResult;
  contractId: string;
  /** Pages the analysis couldn't read: a "missing" clause may be on one of them. */
  pagesWithoutText?: number[] | null;
}) {
  const { t, locale } = useI18n();
  return (
    <Section module="missing_clauses" result={result}>
      {(output: MissingClausesOutput) => (
        <div className="space-y-4">
          <p className="text-sm text-muted-foreground">{t.analysis.missingIntro}</p>
          {pagesWithoutText?.length ? (
            <p className="flex items-start gap-1.5 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
              {interpolate(t.analysis.missingMaybeUnreadable, { pages: pageList(pagesWithoutText, locale) })}
            </p>
          ) : null}
          {output.missing.length === 0 ? (
            <Empty />
          ) : (
            output.missing.map((item, index) => (
              <FindingCard
                key={index}
                contractId={contractId}
                title={item.clause}
                level={item.risk_level}
                facts={
                  <>
                    {item.found_pages?.length ? (
                      <p className="flex items-start gap-1.5 rounded-md bg-amber-50 px-2 py-1.5 text-xs text-amber-800">
                        <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                        {interpolate(t.analysis.missingClauseFound, { pages: pageList(item.found_pages, locale) })}
                      </p>
                    ) : null}
                    <Labelled label={t.analysis.whyItMatters} tone="interpretation">
                      {item.why_it_matters}
                    </Labelled>
                  </>
                }
                item={{ suggested_action: item.suggested_action }}
              />
            ))
          )}
        </div>
      )}
    </Section>
  );
}
