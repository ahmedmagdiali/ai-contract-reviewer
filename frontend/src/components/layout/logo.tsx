"use client";

import Link from "next/link";
import { FileSearch } from "lucide-react";

import { useI18n } from "@/lib/i18n/provider";

export function Logo({ href = "/" }: { href?: string }) {
  const { t } = useI18n();
  return (
    <Link href={href} className="flex items-center gap-2 font-semibold tracking-tight text-foreground">
      <span className="grid size-8 place-items-center rounded-lg bg-primary text-primary-foreground">
        <FileSearch className="size-4" aria-hidden />
      </span>
      <span>{t.common.appName}</span>
    </Link>
  );
}
