"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, type ReactNode } from "react";
import { ArrowLeft, ArrowRight, Download, RefreshCw, Sparkles } from "lucide-react";
import { toast } from "sonner";

import { ContractStatusBadge } from "@/components/contracts/contract-status-badge";
import { usePageCountLabel } from "@/components/contracts/contracts-table";
import { DeleteContractButton } from "@/components/contracts/delete-contract-button";
import { DocumentViewer } from "@/components/contracts/document-viewer";
import { QueryError } from "@/components/query-error";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { contractsApi } from "@/features/contracts/api";
import { useContract, useReextractContract } from "@/features/contracts/hooks";
import { ApiError } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import { formatDateTime, formatFileSize, formatNumber } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import type { Contract } from "@/types/api";

export default function ContractPage() {
  return (
    <Suspense fallback={<DetailSkeleton />}>
      <ContractDetail />
    </Suspense>
  );
}

function ContractDetail() {
  const { t, dir } = useI18n();
  const { id } = useParams<{ id: string }>();
  const contract = useContract(id);
  const BackIcon = dir === "rtl" ? ArrowRight : ArrowLeft;

  return (
    <>
      <Link
        href="/contracts"
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <BackIcon className="size-4" aria-hidden />
        {t.contract.backToList}
      </Link>
      {contract.isPending ? (
        <DetailSkeleton />
      ) : contract.isError ? (
        contract.error instanceof ApiError && (contract.error.status === 404 || contract.error.status === 422) ? (
          <div className="rounded-xl border bg-card px-6 py-14 text-center">
            <h1 className="font-semibold">{t.contract.notFoundTitle}</h1>
            <p className="mt-1 text-sm text-muted-foreground">{t.contract.notFoundBody}</p>
          </div>
        ) : (
          <QueryError error={contract.error} onRetry={() => contract.refetch()} />
        )
      ) : (
        <LoadedContract contract={contract.data} />
      )}
    </>
  );
}

function LoadedContract({ contract }: { contract: Contract }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const searchParams = useSearchParams();
  const reextract = useReextractContract();
  const pageCountLabel = usePageCountLabel();
  const page = Math.max(1, Number.parseInt(searchParams.get("page") ?? "1", 10) || 1);

  const setPage = (next: number) => router.replace(`/contracts/${contract.id}?page=${next}`, { scroll: false });
  const canRetry = contract.extraction_status === "failed" || contract.extraction_status === "no_text";

  return (
    <>
      <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-semibold tracking-tight break-words">{contract.title}</h1>
            <ContractStatusBadge status={contract.extraction_status} />
          </div>
          <p className="mt-1 truncate text-sm text-muted-foreground" dir="auto">
            {contract.original_filename}
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          {canRetry ? (
            <Button
              variant="outline"
              disabled={reextract.isPending}
              onClick={() =>
                reextract.mutate(contract.id, {
                  onSuccess: () => toast.success(t.contract.reextracted),
                  onError: (error) => toast.error(describeError(error, t)),
                })
              }
            >
              <RefreshCw className={reextract.isPending ? "animate-spin" : undefined} aria-hidden />
              {reextract.isPending ? t.contract.reextracting : t.contract.reextract}
            </Button>
          ) : null}
          <Button variant="outline" asChild>
            <a href={contractsApi.fileUrl(contract.id)} download>
              <Download aria-hidden />
              {t.contract.download}
            </a>
          </Button>
          <DeleteContractButton contract={contract} />
        </div>
      </div>

      {contract.extraction_error ? (
        <Alert variant={contract.extraction_status === "failed" ? "destructive" : "default"} className="mb-6">
          {/* The backend message is a fixed, content-free explanation (English only for now). */}
          <AlertDescription>
            {t.contracts.status[contract.extraction_status]}: <span dir="ltr">{contract.extraction_error}</span>
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <DocumentViewer contract={contract} page={page} onPageChange={setPage} />

        <aside className="space-y-6">
          <section className="rounded-xl border bg-card p-5">
            <h2 className="text-sm font-semibold">{t.contract.details}</h2>
            <dl className="mt-4 space-y-3 text-sm">
              <DetailRow label={t.contract.format}>{contract.document_format.toUpperCase()}</DetailRow>
              <DetailRow label={t.contract.fileSize}>{formatFileSize(contract.file_size_bytes, locale)}</DetailRow>
              <DetailRow label={t.contract.pages}>{pageCountLabel(contract)}</DetailRow>
              {contract.character_count != null ? (
                <DetailRow label={t.contract.characters}>{formatNumber(contract.character_count, locale)}</DetailRow>
              ) : null}
              <DetailRow label={t.contract.uploadedAt}>{formatDateTime(contract.created_at, locale)}</DetailRow>
              {contract.extracted_at ? (
                <DetailRow label={t.contract.extractedAt}>{formatDateTime(contract.extracted_at, locale)}</DetailRow>
              ) : null}
            </dl>
          </section>

          <section className="rounded-xl border bg-card p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <Sparkles className="size-4 text-primary" aria-hidden />
              {t.contract.analysisTitle}
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{t.contract.analysisBody}</p>
          </section>
        </aside>
      </div>
    </>
  );
}

function DetailRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-end font-medium tabular-nums">{children}</dd>
    </div>
  );
}

function DetailSkeleton() {
  return (
    <div className="space-y-6">
      <Skeleton className="h-8 w-80 max-w-full" />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Skeleton className="h-[32rem] rounded-xl" />
        <Skeleton className="h-64 rounded-xl" />
      </div>
    </div>
  );
}
