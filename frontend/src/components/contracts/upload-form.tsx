"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type DragEvent } from "react";
import { FileText, FileUp, Lock } from "lucide-react";
import { toast } from "sonner";

import { FormField } from "@/components/form-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { uploadContract } from "@/features/contracts/api";
import { contractKeys } from "@/features/contracts/hooks";
import { ApiError } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import { formatFileSize, interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

const ACCEPT = ".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document";

type Phase = { name: "idle" } | { name: "uploading"; percent: number } | { name: "processing" };

export function UploadForm({ maxSizeMb }: { maxSizeMb: number }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const queryClient = useQueryClient();
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [phase, setPhase] = useState<Phase>({ name: "idle" });
  const busy = phase.name !== "idle";

  // Cancel an in-flight upload if the user navigates away.
  useEffect(() => () => abortRef.current?.abort(), []);

  function validate(candidate: File): string | null {
    const extension = candidate.name.toLowerCase().split(".").pop();
    if (extension !== "pdf" && extension !== "docx") return t.upload.errors.wrongType;
    if (candidate.size === 0) return t.upload.errors.empty;
    if (candidate.size > maxSizeMb * 1024 * 1024) return interpolate(t.upload.errors.tooLarge, { size: maxSizeMb });
    return null;
  }

  function selectFile(candidate: File | undefined) {
    if (!candidate) return;
    const problem = validate(candidate);
    setError(problem);
    setFile(problem ? null : candidate);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (!busy) selectFile(event.dataTransfer.files[0]);
  }

  async function onSubmit() {
    if (!file) {
      setError(t.upload.errors.noFile);
      return;
    }
    setError(null);
    setPhase({ name: "uploading", percent: 0 });
    abortRef.current = new AbortController();
    try {
      const contract = await uploadContract(
        file,
        title.trim() || undefined,
        {
          onProgress: (percent) => setPhase({ name: "uploading", percent }),
          onUploaded: () => setPhase({ name: "processing" }),
        },
        abortRef.current.signal,
      );
      await queryClient.invalidateQueries({ queryKey: contractKeys.all });
      toast.success(t.upload.success);
      router.push(`/contracts/${contract.id}`);
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === "AbortError") return;
      setPhase({ name: "idle" });
      setError(uploadErrorMessage(caught));
    }
  }

  function uploadErrorMessage(caught: unknown): string {
    if (caught instanceof ApiError) {
      if (caught.code === "file_too_large") return interpolate(t.upload.errors.tooLarge, { size: maxSizeMb });
      if (caught.code === "unsupported_file") return t.upload.errors.invalidContent;
      if (caught.code === "empty_file") return t.upload.errors.empty;
    }
    return describeError(caught, t);
  }

  return (
    <form
      className="space-y-6"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void onSubmit();
      }}
    >
      <div className="space-y-1.5">
        <Label htmlFor={inputId}>{t.upload.fileLabel}</Label>
        <div
          onDragOver={(event) => {
            event.preventDefault();
            if (!busy) setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn(
            "rounded-xl border-2 border-dashed bg-card px-6 py-10 text-center transition-colors",
            dragging ? "border-primary bg-primary/5" : "border-border",
            error && "border-destructive/50",
          )}
        >
          <input
            ref={inputRef}
            id={inputId}
            type="file"
            accept={ACCEPT}
            className="sr-only"
            disabled={busy}
            aria-describedby={error ? `${inputId}-error` : undefined}
            onChange={(event) => {
              selectFile(event.target.files?.[0]);
              event.target.value = "";
            }}
          />
          {file ? (
            <div className="flex flex-col items-center gap-3">
              <FileText className="size-8 text-primary" aria-hidden />
              <div>
                <p className="font-medium break-all" dir="auto">
                  {file.name}
                </p>
                <p className="text-sm text-muted-foreground">{formatFileSize(file.size, locale)}</p>
              </div>
              <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => inputRef.current?.click()}>
                {t.upload.replaceFile}
              </Button>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-3">
              <span className="grid size-11 place-items-center rounded-full bg-primary/10 text-primary">
                <FileUp className="size-5" aria-hidden />
              </span>
              <div>
                <p className="font-medium">{t.upload.dropTitle}</p>
                <p className="text-sm text-muted-foreground">{interpolate(t.upload.dropHint, { size: maxSizeMb })}</p>
              </div>
              <Button type="button" variant="outline" size="sm" onClick={() => inputRef.current?.click()}>
                {t.upload.chooseFile}
              </Button>
            </div>
          )}
        </div>
        {error ? (
          <p id={`${inputId}-error`} role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
      </div>

      <FormField
        id="contract-title"
        label={t.upload.titleLabel}
        hint={t.upload.titleHint}
        value={title}
        maxLength={300}
        disabled={busy}
        onChange={(event) => setTitle(event.target.value)}
      />

      <Alert>
        <Lock aria-hidden />
        <AlertDescription>{t.upload.privacyNote}</AlertDescription>
      </Alert>

      {phase.name !== "idle" ? (
        <div className="space-y-2" aria-live="polite">
          <Progress value={phase.name === "uploading" ? phase.percent : 100} />
          <p className="text-sm text-muted-foreground">
            {phase.name === "uploading" ? interpolate(t.upload.uploading, { percent: phase.percent }) : t.upload.processing}
          </p>
        </div>
      ) : null}

      <Button type="submit" className="h-10 w-full sm:w-auto" disabled={busy}>
        {t.upload.submit}
      </Button>
    </form>
  );
}
