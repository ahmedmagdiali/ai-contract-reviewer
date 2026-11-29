"use client";

import Link from "next/link";
import { FileText, FileType2 } from "lucide-react";

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatDate, interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import type { Contract } from "@/types/api";

import { ContractStatusBadge } from "./contract-status-badge";

export function usePageCountLabel() {
  const { t } = useI18n();
  return (contract: Contract) => {
    if (!contract.has_native_pages) return t.contracts.notPaginated;
    if (contract.page_count == null) return "—";
    return contract.page_count === 1 ? t.contracts.onePage : interpolate(t.contracts.pagesCount, { count: contract.page_count });
  };
}

export function ContractsTable({ contracts }: { contracts: Contract[] }) {
  const { t, locale } = useI18n();
  const pageCountLabel = usePageCountLabel();

  return (
    <div className="overflow-hidden rounded-xl border bg-card">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="ps-4">{t.contracts.columnTitle}</TableHead>
            <TableHead className="hidden sm:table-cell">{t.contracts.columnPages}</TableHead>
            <TableHead>{t.contracts.columnStatus}</TableHead>
            <TableHead className="hidden pe-4 md:table-cell">{t.contracts.columnUploaded}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {contracts.map((contract) => {
            const Icon = contract.document_format === "pdf" ? FileText : FileType2;
            return (
              <TableRow key={contract.id} className="relative">
                <TableCell className="max-w-0 ps-4">
                  <div className="flex items-center gap-3">
                    <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                    <div className="min-w-0">
                      {/* The link's ::after covers the whole row, making it clickable. */}
                      <Link
                        href={`/contracts/${contract.id}`}
                        className="block truncate font-medium after:absolute after:inset-0 hover:underline focus-visible:outline-none"
                      >
                        {contract.title}
                      </Link>
                      <p className="truncate text-xs text-muted-foreground" dir="auto">
                        {contract.original_filename}
                      </p>
                    </div>
                  </div>
                </TableCell>
                <TableCell className="hidden text-sm text-muted-foreground sm:table-cell">
                  {pageCountLabel(contract)}
                </TableCell>
                <TableCell>
                  <ContractStatusBadge status={contract.extraction_status} />
                </TableCell>
                <TableCell className="hidden pe-4 text-sm text-muted-foreground md:table-cell">
                  {formatDate(contract.created_at, locale)}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
