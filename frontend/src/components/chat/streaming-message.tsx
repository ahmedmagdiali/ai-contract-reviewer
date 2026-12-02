"use client";

import { Square } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n/provider";

import { RichText } from "./rich-text";

const PAGE_MARKER = /\[\[\s*Page\s+(\d+)\s*\]\]/gi;
const FIRST_LETTER = /[A-Za-z؀-ۿ]/;

/** Same conversion the server applies to the stored answer, so text doesn't change when it lands. */
function readablePageMarkers(text: string): string {
  const first = text.match(FIRST_LETTER)?.[0];
  const label = first && first >= "؀" && first <= "ۿ" ? "صفحة" : "p.";
  return text.replace(PAGE_MARKER, (_, page: string) => `(${label} ${page})`);
}

/**
 * An answer while it is being written. It is unverified, so it carries no evidence badge and no
 * citations: those appear only on the stored reply, after the server has checked every quote.
 */
export function StreamingMessage({ text, onStop }: { text: string; onStop: () => void }) {
  const { t } = useI18n();
  return (
    <article className="max-w-[92%] space-y-3 rounded-2xl rounded-es-sm border bg-card px-4 py-3" aria-busy="true">
      {text ? <RichText text={readablePageMarkers(text)} /> : null}
      <div className="flex items-center gap-3">
        <span className="animate-pulse text-xs text-muted-foreground motion-reduce:animate-none">
          {text ? t.chat.generating : t.chat.sending}
        </span>
        <Button size="sm" variant="outline" onClick={onStop}>
          <Square aria-hidden />
          {t.chat.stop}
        </Button>
      </div>
    </article>
  );
}
