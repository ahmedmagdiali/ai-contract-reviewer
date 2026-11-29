"use client";

import { useState } from "react";
import { ChevronLeft, ChevronRight, FileImage, Info, TextSelect } from "lucide-react";

import { QueryError } from "@/components/query-error";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { contractsApi } from "@/features/contracts/api";
import { useContractPages } from "@/features/contracts/hooks";
import { formatNumber, interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";
import type { Contract } from "@/types/api";

type ViewMode = "text" | "image";

interface DocumentViewerProps {
  contract: Contract;
  page: number;
  onPageChange: (page: number) => void;
}

/**
 * Page-by-page viewer. The current page lives in the URL (`?page=N`), so any finding can link
 * directly to the page it cites.
 */
export function DocumentViewer({ contract, page, onPageChange }: DocumentViewerProps) {
  const { t, locale, dir } = useI18n();
  const hasText = contract.extraction_status === "completed" || contract.extraction_status === "no_text";
  const pages = useContractPages(contract.id, hasText);
  const canPreview = contract.has_native_pages && contract.document_format === "pdf";
  const [mode, setMode] = useState<ViewMode>(contract.extraction_status === "no_text" && canPreview ? "image" : "text");
  const total = contract.page_count ?? 0;
  const current = Math.min(Math.max(page, 1), Math.max(total, 1));

  const PrevIcon = dir === "rtl" ? ChevronRight : ChevronLeft;
  const NextIcon = dir === "rtl" ? ChevronLeft : ChevronRight;

  return (
    <section className="overflow-hidden rounded-xl border bg-card" aria-label={t.contract.viewerTitle}>
      <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
        {canPreview ? (
          <div className="flex rounded-lg bg-muted p-0.5" role="group" aria-label={t.contract.viewerTitle}>
            <ModeButton active={mode === "text"} onClick={() => setMode("text")} icon={TextSelect} label={t.contract.viewText} />
            <ModeButton active={mode === "image"} onClick={() => setMode("image")} icon={FileImage} label={t.contract.viewPage} />
          </div>
        ) : (
          <span className="px-1 text-sm font-medium">{t.contract.viewText}</span>
        )}

        {contract.has_native_pages && total > 0 ? (
          <div className="ms-auto flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={t.contract.previousPage}
              disabled={current <= 1}
              onClick={() => onPageChange(current - 1)}
            >
              <PrevIcon aria-hidden />
            </Button>
            <PageInput key={current} current={current} total={total} onChange={onPageChange} />
            <span className="text-sm text-muted-foreground tabular-nums">/ {formatNumber(total, locale)}</span>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={t.contract.nextPage}
              disabled={current >= total}
              onClick={() => onPageChange(current + 1)}
            >
              <NextIcon aria-hidden />
            </Button>
          </div>
        ) : null}
      </div>

      <div className="min-h-[28rem] bg-muted/40 p-4 sm:p-6">
        {!contract.has_native_pages ? (
          <Alert className="mb-4">
            <Info aria-hidden />
            <AlertDescription>{t.contract.docxNotice}</AlertDescription>
          </Alert>
        ) : null}

        {mode === "image" && canPreview ? (
          <PageImage contractId={contract.id} page={current} alt={interpolate(t.contract.pageLabel, { page: current, total })} />
        ) : !hasText ? null : pages.isPending ? (
          <PaperSkeleton />
        ) : pages.isError ? (
          <QueryError error={pages.error} onRetry={() => pages.refetch()} />
        ) : (
          <PageText text={pages.data.find((item) => item.page_number === current)?.text ?? ""} emptyLabel={t.contract.emptyPage} />
        )}
      </div>
    </section>
  );
}

function ModeButton({
  active,
  onClick,
  icon: Icon,
  label,
}: {
  active: boolean;
  onClick: () => void;
  icon: typeof TextSelect;
  label: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "flex items-center gap-1.5 rounded-md px-2.5 py-1 text-sm text-muted-foreground transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring",
        active && "bg-background font-medium text-foreground shadow-sm",
      )}
    >
      <Icon className="size-4" aria-hidden />
      {label}
    </button>
  );
}

function PageInput({ current, total, onChange }: { current: number; total: number; onChange: (page: number) => void }) {
  const { t } = useI18n();
  // Remounted (via `key`) whenever the page changes, so the draft starts from the current page.
  const [draft, setDraft] = useState(String(current));

  const commit = () => {
    const value = Number.parseInt(draft, 10);
    if (Number.isFinite(value) && value >= 1 && value <= total) onChange(value);
    else setDraft(String(current));
  };

  return (
    <Input
      aria-label={t.contract.goToPage}
      inputMode="numeric"
      value={draft}
      onChange={(event) => setDraft(event.target.value.replace(/\D/g, ""))}
      onBlur={commit}
      onKeyDown={(event) => event.key === "Enter" && commit()}
      className="h-7 w-12 text-center tabular-nums"
      dir="ltr"
    />
  );
}

function PageText({ text, emptyLabel }: { text: string; emptyLabel: string }) {
  return (
    <article className="mx-auto max-w-3xl rounded-lg border bg-background px-6 py-8 shadow-sm sm:px-10">
      {text ? (
        <div className="document-text text-[0.94rem] leading-7" dir="auto">
          {text}
        </div>
      ) : (
        <p className="text-center text-sm text-muted-foreground">{emptyLabel}</p>
      )}
    </article>
  );
}

function PageImage({ contractId, page, alt }: { contractId: string; page: number; alt: string }) {
  const [loaded, setLoaded] = useState<number | null>(null);
  return (
    <div className="relative mx-auto max-w-3xl">
      {loaded !== page ? <PaperSkeleton /> : null}
      {/* Authenticated, per-user image: next/image optimisation would cache it server-side. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        key={page}
        src={contractsApi.pageImageUrl(contractId, page)}
        alt={alt}
        onLoad={() => setLoaded(page)}
        className={cn("w-full rounded-lg border bg-white shadow-sm", loaded !== page && "absolute inset-0 opacity-0")}
      />
    </div>
  );
}

function PaperSkeleton() {
  return (
    <div className="mx-auto max-w-3xl space-y-3 rounded-lg border bg-background px-10 py-8">
      {Array.from({ length: 10 }, (_, index) => (
        <Skeleton key={index} className={cn("h-3", index % 4 === 3 ? "w-2/3" : "w-full")} />
      ))}
    </div>
  );
}
