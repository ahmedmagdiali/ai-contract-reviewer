"use client";

import Link from "next/link";
import { useState } from "react";
import { MessageSquarePlus, Settings } from "lucide-react";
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
import { useAiProvider } from "@/features/analysis/hooks";
import { useCreateConversation } from "@/features/chat/hooks";
import { describeError } from "@/lib/errors";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import type { ChatConversation, Contract } from "@/types/api";

/**
 * Starts a chat only after the user has seen exactly where messages and contract excerpts go.
 * The backend also requires `consent: true` and refuses messages if the provider later changes.
 */
export function StartChatButton({
  contract,
  onCreated,
  variant = "default",
  className,
}: {
  contract: Contract;
  onCreated: (conversation: ChatConversation) => void;
  variant?: "default" | "outline";
  className?: string;
}) {
  const { t } = useI18n();
  const provider = useAiProvider();
  const create = useCreateConversation(contract.id);
  // Controlled: the page doesn't navigate away after creating a chat, so the dialog closes itself.
  const [open, setOpen] = useState(false);

  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      <AlertDialogTrigger asChild>
        <Button variant={variant} className={className} disabled={provider.isPending}>
          <MessageSquarePlus aria-hidden />
          {t.chat.newChat}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        {provider.data?.available ? (
          <>
            <AlertDialogHeader>
              <AlertDialogTitle>{t.chat.consentTitle}</AlertDialogTitle>
              <AlertDialogDescription>
                {interpolate(t.chat.consentBody, {
                  title: contract.title,
                  provider: provider.data.label ?? "",
                  model: provider.data.chat_model ?? provider.data.model ?? "",
                })}{" "}
                {provider.data.mode === "system" ? t.analysis.consentSystemNote : t.analysis.consentOwnNote}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <p className="text-xs text-muted-foreground">{t.chat.disclaimer}</p>
            <AlertDialogFooter>
              <AlertDialogCancel>{t.common.cancel}</AlertDialogCancel>
              <AlertDialogAction
                disabled={create.isPending}
                onClick={(event) => {
                  event.preventDefault();
                  create.mutate(undefined, {
                    onSuccess: (conversation) => {
                      setOpen(false);
                      onCreated(conversation);
                    },
                    onError: (error) => toast.error(describeError(error, t)),
                  });
                }}
              >
                {t.chat.consentConfirm}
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
