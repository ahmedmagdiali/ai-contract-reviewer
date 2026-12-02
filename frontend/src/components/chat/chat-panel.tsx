"use client";

import Link from "next/link";
import { MessagesSquare } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n/provider";
import type { Contract } from "@/types/api";

/** Contract-page card linking to the contract's chat. */
export function ChatPanel({ contract }: { contract: Contract }) {
  const { t } = useI18n();
  if (contract.extraction_status !== "completed") return null;
  return (
    <section className="rounded-xl border bg-card p-5">
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <MessagesSquare className="size-4 text-primary" aria-hidden />
        {t.chat.title}
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{t.chat.panelBody}</p>
      <Button asChild variant="outline" className="mt-4 w-full">
        <Link href={`/contracts/${contract.id}/chat`}>{t.chat.open}</Link>
      </Button>
    </section>
  );
}
