"use client";

import { AlertTriangle, CheckCircle2, Loader2, ScanText } from "lucide-react";

import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";
import type { ExtractionStatus } from "@/types/api";

const styles: Record<ExtractionStatus, { className: string; icon: typeof CheckCircle2 }> = {
  completed: { className: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", icon: CheckCircle2 },
  pending: { className: "bg-sky-50 text-sky-700 ring-sky-600/20", icon: Loader2 },
  no_text: { className: "bg-amber-50 text-amber-800 ring-amber-600/20", icon: ScanText },
  failed: { className: "bg-red-50 text-red-700 ring-red-600/20", icon: AlertTriangle },
};

export function ContractStatusBadge({ status }: { status: ExtractionStatus }) {
  const { t } = useI18n();
  const { className, icon: Icon } = styles[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset",
        className,
      )}
    >
      <Icon className={cn("size-3", status === "pending" && "animate-spin")} aria-hidden />
      {t.contracts.status[status]}
    </span>
  );
}
