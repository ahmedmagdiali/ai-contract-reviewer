"use client";

import { AlertTriangle, BookOpen, CheckCircle2, CircleHelp, FileQuestion, RotateCcw } from "lucide-react";

import { SourceQuote } from "@/components/analysis/source-quote";
import { Button } from "@/components/ui/button";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";

import { RichText } from "./rich-text";
import { cn } from "@/lib/utils";
import type { ChatEvidence, ChatMessage } from "@/types/api";

// Must match STOPPED_ERROR in backend/app/services/chat.py.
const STOPPED_ERROR = "The answer was stopped before it finished.";

// No badge for conversational replies: a greeting needs no evidence label.
const evidenceStyle: Record<Exclude<ChatEvidence, "conversational">, { className: string; icon: typeof CheckCircle2 }> = {
  supported: { className: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", icon: CheckCircle2 },
  unsupported: { className: "bg-amber-50 text-amber-800 ring-amber-600/25", icon: AlertTriangle },
  not_stated: { className: "bg-slate-100 text-slate-700 ring-slate-500/20", icon: FileQuestion },
  uncertain: { className: "bg-amber-50 text-amber-800 ring-amber-600/25", icon: CircleHelp },
  general: { className: "bg-slate-50 text-slate-600 ring-slate-400/20", icon: BookOpen },
};

export function ChatMessageView({
  message,
  contractId,
  onRetry,
}: {
  message: ChatMessage;
  contractId: string;
  onRetry?: () => void;
}) {
  const { t } = useI18n();

  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-2xl rounded-ee-sm bg-primary px-4 py-2.5 text-sm text-primary-foreground" dir="auto">
          {message.content}
        </p>
      </div>
    );
  }

  if (message.status === "pending") {
    return <p className="animate-pulse text-sm text-muted-foreground">{t.chat.sending}</p>;
  }

  if (message.status === "failed" && message.error === STOPPED_ERROR) {
    return (
      <div className="flex flex-wrap items-center gap-3 rounded-xl border bg-card px-4 py-3 text-sm text-muted-foreground">
        <span>{t.chat.stopped}</span>
        {onRetry ? (
          <Button size="sm" variant="outline" onClick={onRetry}>
            <RotateCcw aria-hidden />
            {t.chat.retry}
          </Button>
        ) : null}
      </div>
    );
  }

  if (message.status === "failed") {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm">
        <AlertTriangle className="size-4 text-destructive" aria-hidden />
        <span>{interpolate(t.chat.failed, { error: message.error ?? "" })}</span>
        {onRetry ? (
          <Button size="sm" variant="outline" onClick={onRetry}>
            <RotateCcw aria-hidden />
            {t.chat.retry}
          </Button>
        ) : null}
      </div>
    );
  }

  const answer = message.answer;
  const evidence = answer?.evidence ?? "unsupported";
  const badge = evidence === "conversational" ? null : evidenceStyle[evidence];
  const Icon = badge?.icon;
  const numbersNote = answer?.kind === "mixed" ? t.chat.calculatedNumbers : t.chat.unverifiedNumbers;
  return (
    <article className="max-w-[92%] space-y-3 rounded-2xl rounded-es-sm border bg-card px-4 py-3">
      {badge && Icon ? (
        <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", badge.className)}>
          <Icon className="size-3" aria-hidden />
          {t.chat.evidence[evidence]}
        </span>
      ) : null}
      <RichText text={message.content} />
      {answer?.unverified_numbers?.length ? (
        <p className="flex items-start gap-1.5 rounded-md bg-amber-50 px-2 py-1.5 text-xs text-amber-800">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          {interpolate(numbersNote, { numbers: answer.unverified_numbers.join(", ") })}
        </p>
      ) : null}
      {answer?.citations?.length ? (
        <div className="space-y-2">
          <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{t.chat.sources}</p>
          {/* Same component as the analysis: unverified quotes always carry a warning, never a page link. */}
          {answer.citations.map((citation, index) => (
            <SourceQuote key={index} source={citation} contractId={contractId} />
          ))}
        </div>
      ) : null}
    </article>
  );
}
