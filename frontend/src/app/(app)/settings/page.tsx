"use client";

import { AiSettingsForm } from "@/components/analysis/ai-settings-form";
import { PageHeader } from "@/components/layout/page-header";
import { QueryError } from "@/components/query-error";
import { Skeleton } from "@/components/ui/skeleton";
import { useAiSettings } from "@/features/analysis/hooks";
import { useI18n } from "@/lib/i18n/provider";

export default function SettingsPage() {
  const { t } = useI18n();
  const settings = useAiSettings();

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title={t.settings.title} />
      <section>
        <h2 className="text-lg font-semibold">{t.settings.aiTitle}</h2>
        <p className="mt-1 mb-5 text-sm text-muted-foreground">{t.settings.aiSubtitle}</p>
        {settings.isPending ? (
          <Skeleton className="h-80 rounded-xl" />
        ) : settings.isError ? (
          <QueryError error={settings.error} onRetry={() => settings.refetch()} />
        ) : (
          // Remount when saved settings change so the form starts from the stored values.
          <AiSettingsForm key={JSON.stringify(settings.data)} settings={settings.data} />
        )}
      </section>
    </div>
  );
}
