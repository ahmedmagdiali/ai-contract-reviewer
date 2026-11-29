"use client";

import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";
import type { RiskLevel } from "@/types/api";

export const RISK_ORDER: RiskLevel[] = ["critical", "high", "medium", "low"];

export const riskStyles: Record<RiskLevel, { badge: string; bar: string }> = {
  critical: { badge: "bg-red-600 text-white ring-red-700/20", bar: "bg-red-600" },
  high: { badge: "bg-orange-50 text-orange-800 ring-orange-600/25", bar: "bg-orange-500" },
  medium: { badge: "bg-amber-50 text-amber-800 ring-amber-600/25", bar: "bg-amber-400" },
  low: { badge: "bg-slate-100 text-slate-700 ring-slate-500/20", bar: "bg-slate-400" },
};

export function RiskBadge({ level, className }: { level: RiskLevel; className?: string }) {
  const { t } = useI18n();
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset",
        riskStyles[level].badge,
        className,
      )}
    >
      {t.analysis.risk[level]}
    </span>
  );
}
