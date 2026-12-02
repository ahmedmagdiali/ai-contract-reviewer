"use client";

import { useState } from "react";
import { SendHorizontal } from "lucide-react";

import { Button } from "@/components/ui/button";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";

export const MAX_MESSAGE_CHARS = 2000;

export function ChatComposer({ disabled, onSend }: { disabled: boolean; onSend: (content: string) => void }) {
  const { t } = useI18n();
  const [value, setValue] = useState("");
  const trimmed = value.trim();

  function submit() {
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setValue("");
  }

  return (
    <form
      className="border-t bg-background p-3"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <label htmlFor="chat-input" className="sr-only">
        {t.chat.inputLabel}
      </label>
      <div className="flex items-end gap-2">
        <textarea
          id="chat-input"
          value={value}
          maxLength={MAX_MESSAGE_CHARS}
          rows={2}
          dir="auto"
          placeholder={t.chat.placeholder}
          disabled={disabled}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              submit();
            }
          }}
          className="min-h-[2.75rem] flex-1 resize-none rounded-lg border bg-background px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
        />
        <Button type="submit" disabled={disabled || !trimmed} className="h-10">
          <SendHorizontal className="rtl:rotate-180" aria-hidden />
          {disabled ? t.chat.sending : t.chat.send}
        </Button>
      </div>
      <p className="mt-1 text-end text-xs text-muted-foreground tabular-nums">
        {interpolate(t.chat.charCount, { count: value.length, max: MAX_MESSAGE_CHARS })}
      </p>
    </form>
  );
}
