"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ChevronLeft, ChevronRight, Upload } from "lucide-react";

import { ContractsTable } from "@/components/contracts/contracts-table";
import { EmptyContracts } from "@/components/contracts/empty-contracts";
import { PageHeader } from "@/components/layout/page-header";
import { QueryError } from "@/components/query-error";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useContracts } from "@/features/contracts/hooks";
import { formatNumber, interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";

const PAGE_SIZE = 20;

export default function ContractsPage() {
  const { t } = useI18n();
  return (
    <>
      <PageHeader
        title={t.contracts.title}
        description={t.contracts.subtitle}
        actions={
          <Button asChild>
            <Link href="/contracts/upload">
              <Upload aria-hidden />
              {t.contracts.uploadCta}
            </Link>
          </Button>
        }
      />
      <Suspense fallback={<Skeleton className="h-96 rounded-xl" />}>
        <ContractsListing />
      </Suspense>
    </>
  );
}

function ContractsListing() {
  const { t, locale, dir } = useI18n();
  const router = useRouter();
  const searchParams = useSearchParams();
  const page = Math.max(1, Number.parseInt(searchParams.get("page") ?? "1", 10) || 1);
  const offset = (page - 1) * PAGE_SIZE;
  const contracts = useContracts(PAGE_SIZE, offset);

  if (contracts.isPending) return <Skeleton className="h-96 rounded-xl" />;
  if (contracts.isError) return <QueryError error={contracts.error} onRetry={() => contracts.refetch()} />;

  const { items, total } = contracts.data;
  if (total === 0) return <EmptyContracts />;

  const goTo = (target: number) => router.push(target <= 1 ? "/contracts" : `/contracts?page=${target}`);
  const PrevIcon = dir === "rtl" ? ChevronRight : ChevronLeft;
  const NextIcon = dir === "rtl" ? ChevronLeft : ChevronRight;

  return (
    <>
      <ContractsTable contracts={items} />
      {total > PAGE_SIZE ? (
        <nav className="mt-4 flex items-center justify-between" aria-label="Pagination">
          <p className="text-sm text-muted-foreground tabular-nums">
            {interpolate(t.contracts.pageOf, {
              from: formatNumber(offset + 1, locale),
              to: formatNumber(offset + items.length, locale),
              total: formatNumber(total, locale),
            })}
          </p>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => goTo(page - 1)}>
              <PrevIcon aria-hidden />
              {t.contracts.previous}
            </Button>
            <Button variant="outline" size="sm" disabled={offset + items.length >= total} onClick={() => goTo(page + 1)}>
              {t.contracts.next}
              <NextIcon aria-hidden />
            </Button>
          </div>
        </nav>
      ) : null}
    </>
  );
}
