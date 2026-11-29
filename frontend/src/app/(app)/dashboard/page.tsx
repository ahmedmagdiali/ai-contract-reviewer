"use client";

import Link from "next/link";
import { AlertTriangle, CheckCircle2, FileText, ScanText, Upload } from "lucide-react";

import { ContractsTable } from "@/components/contracts/contracts-table";
import { EmptyContracts } from "@/components/contracts/empty-contracts";
import { PageHeader } from "@/components/layout/page-header";
import { QueryError } from "@/components/query-error";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentUser } from "@/features/authentication/hooks";
import { useContracts, useContractStats } from "@/features/contracts/hooks";
import { formatNumber, interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";

const RECENT_LIMIT = 5;

export default function DashboardPage() {
  const { t, locale } = useI18n();
  const { data: user } = useCurrentUser();
  const stats = useContractStats();
  const recent = useContracts(RECENT_LIMIT, 0);

  const statCards = [
    { label: t.dashboard.statTotal, value: stats.data?.total, icon: FileText, tone: "text-primary bg-primary/10" },
    { label: t.dashboard.statReady, value: stats.data?.completed, icon: CheckCircle2, tone: "text-emerald-700 bg-emerald-50" },
    { label: t.dashboard.statNoText, value: stats.data?.no_text, icon: ScanText, tone: "text-amber-800 bg-amber-50" },
    { label: t.dashboard.statFailed, value: stats.data?.failed, icon: AlertTriangle, tone: "text-red-700 bg-red-50" },
  ];

  return (
    <>
      <PageHeader
        title={interpolate(t.dashboard.greeting, { name: user?.full_name.split(" ")[0] ?? "" })}
        description={t.dashboard.subtitle}
        actions={
          <Button asChild>
            <Link href="/contracts/upload">
              <Upload aria-hidden />
              {t.contracts.uploadCta}
            </Link>
          </Button>
        }
      />

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label={t.dashboard.statTotal}>
        {statCards.map(({ label, value, icon: Icon, tone }) => (
          <div key={label} className="rounded-xl border bg-card p-5">
            <div className="flex items-center justify-between">
              <span className="text-sm text-muted-foreground">{label}</span>
              <span className={`grid size-8 place-items-center rounded-lg ${tone}`}>
                <Icon className="size-4" aria-hidden />
              </span>
            </div>
            <div className="mt-3 text-2xl font-semibold tabular-nums">
              {stats.isPending ? <Skeleton className="h-8 w-12" /> : stats.isError ? "—" : formatNumber(value ?? 0, locale)}
            </div>
          </div>
        ))}
      </section>

      <section className="mt-10">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-semibold">{t.dashboard.recentTitle}</h2>
          {recent.data && recent.data.total > RECENT_LIMIT ? (
            <Button variant="link" asChild className="h-auto p-0">
              <Link href="/contracts">{t.dashboard.viewAll}</Link>
            </Button>
          ) : null}
        </div>
        {recent.isPending ? (
          <Skeleton className="h-64 rounded-xl" />
        ) : recent.isError ? (
          <QueryError error={recent.error} onRetry={() => recent.refetch()} />
        ) : recent.data.items.length === 0 ? (
          <EmptyContracts />
        ) : (
          <ContractsTable contracts={recent.data.items} />
        )}
      </section>
    </>
  );
}
