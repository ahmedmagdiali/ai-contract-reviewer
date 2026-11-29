"use client";

import { Button } from "@/components/ui/button";
import { describeError } from "@/lib/errors";
import { useI18n } from "@/lib/i18n/provider";

export function QueryError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { t } = useI18n();
  return (
    <div role="alert" className="rounded-xl border bg-card px-6 py-10 text-center">
      <p className="text-sm text-muted-foreground">{describeError(error, t)}</p>
      <Button variant="outline" className="mt-4" onClick={onRetry}>
        {t.common.retry}
      </Button>
    </div>
  );
}
