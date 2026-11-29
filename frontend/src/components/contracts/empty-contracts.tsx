"use client";

import Link from "next/link";
import { FileUp } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n/provider";

export function EmptyContracts() {
  const { t } = useI18n();
  return (
    <div className="rounded-xl border border-dashed bg-card px-6 py-14 text-center">
      <span className="mx-auto grid size-11 place-items-center rounded-full bg-primary/10 text-primary">
        <FileUp className="size-5" aria-hidden />
      </span>
      <h2 className="mt-4 font-medium">{t.dashboard.emptyTitle}</h2>
      <p className="mx-auto mt-1 max-w-sm text-sm text-muted-foreground">{t.dashboard.emptyBody}</p>
      <Button asChild className="mt-6">
        <Link href="/contracts/upload">{t.dashboard.emptyCta}</Link>
      </Button>
    </div>
  );
}
