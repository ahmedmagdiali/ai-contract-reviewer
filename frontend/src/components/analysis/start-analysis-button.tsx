"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, Send, Settings, Sparkles } from "lucide-react";
import { toast } from "sonner";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { useAiProvider, useStartAnalysis } from "@/features/analysis/hooks";
import { describeError } from "@/lib/errors";
import { pageList } from "@/lib/evidence";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import type { Contract } from "@/types/api";

/**
 * Starts an analysis only after the user has seen exactly where the contract will be sent.
 * The backend also requires `consent: true` and records the destination on the run.
 */
export function StartAnalysisButton({
  contract,
  label,
  variant = "default",
}: {
  contract: Contract;
  label: string;
  variant?: "default" | "outline";
}) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const unreadable = contract.pages_without_text ?? [];
  const provider = useAiProvider();
  const start = useStartAnalysis(contract.id);

  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button variant={variant} className="w-full" disabled={provider.isPending}>
          <Sparkles aria-hidden />
          {label}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        {provider.data?.available ? (
          <>
            <AlertDialogHeader>
              <AlertDialogTitle>{t.analysis.consentTitle}</AlertDialogTitle>
              <AlertDialogDescription>
                {interpolate(t.analysis.consentBody, {
                  title: contract.title,
                  provider: provider.data.label ?? "",
                  model: provider.data.model ?? "",
                })}{" "}
                {provider.data.mode === "system" ? t.analysis.consentSystemNote : t.analysis.consentOwnNote}
              </AlertDialogDescription>
            </AlertDialogHeader>
            {unreadable.length ? (
              <p className="flex items-start gap-1.5 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
                <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
                {interpolate(t.analysis.consentPagesWithoutText, { pages: pageList(unreadable, locale) })}
              </p>
            ) : null}
            <p className="text-xs text-muted-foreground">{t.analysis.disclaimer}</p>
            <AlertDialogFooter>
              <AlertDialogCancel>{t.common.cancel}</AlertDialogCancel>
              <AlertDialogAction
                disabled={start.isPending}
                onClick={(event) => {
                  event.preventDefault();
                  start.mutate(undefined, {
                    onSuccess: (run) => {
                      toast.success(t.analysis.started);
                      router.push(`/contracts/${contract.id}/analysis?run=${run.id}`);
                    },
                    onError: (error) => toast.error(describeError(error, t)),
                  });
                }}
              >
                <Send aria-hidden />
                {t.analysis.consentConfirm}
              </AlertDialogAction>
            </AlertDialogFooter>
          </>
        ) : (
          <>
            <AlertDialogHeader>
              <AlertDialogTitle>{t.analysis.unavailableTitle}</AlertDialogTitle>
              <AlertDialogDescription>{provider.data?.reason ?? t.common.unknownError}</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>{t.common.cancel}</AlertDialogCancel>
              <AlertDialogAction asChild>
                <Link href="/settings">
                  <Settings aria-hidden />
                  {t.analysis.goToSettings}
                </Link>
              </AlertDialogAction>
            </AlertDialogFooter>
          </>
        )}
      </AlertDialogContent>
    </AlertDialog>
  );
}
