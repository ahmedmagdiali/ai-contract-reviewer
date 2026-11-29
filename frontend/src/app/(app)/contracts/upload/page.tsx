"use client";

import { UploadForm } from "@/components/contracts/upload-form";
import { PageHeader } from "@/components/layout/page-header";
import { QueryError } from "@/components/query-error";
import { Skeleton } from "@/components/ui/skeleton";
import { usePublicConfig } from "@/features/contracts/hooks";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";

export default function UploadPage() {
  const { t } = useI18n();
  const config = usePublicConfig();

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader
        title={t.upload.title}
        description={config.data ? interpolate(t.upload.subtitle, { size: config.data.max_upload_size_mb }) : undefined}
      />
      {config.isPending ? (
        <Skeleton className="h-72 rounded-xl" />
      ) : config.isError ? (
        <QueryError error={config.error} onRetry={() => config.refetch()} />
      ) : (
        <UploadForm maxSizeMb={config.data.max_upload_size_mb} />
      )}
    </div>
  );
}
