"use client";

import { useRouter } from "next/navigation";
import { Trash2 } from "lucide-react";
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
import { useDeleteContract } from "@/features/contracts/hooks";
import { describeError } from "@/lib/errors";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import type { Contract } from "@/types/api";

export function DeleteContractButton({ contract }: { contract: Contract }) {
  const { t } = useI18n();
  const router = useRouter();
  const deleteContract = useDeleteContract();

  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button variant="destructive">
          <Trash2 aria-hidden />
          {t.contract.delete}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{interpolate(t.contract.deleteTitle, { title: contract.title })}</AlertDialogTitle>
          <AlertDialogDescription>{t.contract.deleteBody}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t.common.cancel}</AlertDialogCancel>
          <AlertDialogAction
            variant="destructive"
            disabled={deleteContract.isPending}
            onClick={(event) => {
              // Keep the dialog open until the request finishes.
              event.preventDefault();
              deleteContract.mutate(contract.id, {
                onSuccess: () => {
                  toast.success(t.contract.deleted);
                  router.replace("/contracts");
                },
                onError: (error) => toast.error(describeError(error, t)),
              });
            }}
          >
            {t.contract.deleteConfirm}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
