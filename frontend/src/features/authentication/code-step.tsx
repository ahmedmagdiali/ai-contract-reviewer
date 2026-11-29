"use client";

import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { MailCheck } from "lucide-react";

import { FormField } from "@/components/form-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import type { CodeSent } from "@/types/api";

import { useVerifyCode } from "./hooks";
import { codeSchema, type CodeValues } from "./schemas";

interface CodeStepProps {
  email: string;
  sent: CodeSent;
  redirectTo: string;
  onResend: () => Promise<CodeSent>;
  onChangeEmail: () => void;
}

/** Second step of sign-in and registration: enter the 6-digit code that was emailed. */
export function CodeStep({ email, sent, redirectTo, onResend, onChangeEmail }: CodeStepProps) {
  const { t } = useI18n();
  const verify = useVerifyCode(redirectTo);
  const schema = useMemo(() => codeSchema(t), [t]);
  const form = useForm<CodeValues>({ resolver: zodResolver(schema), mode: "onSubmit" });
  const [secondsLeft, setSecondsLeft] = useState(sent.resend_after_seconds);
  const [resending, setResending] = useState(false);
  const [resendError, setResendError] = useState<unknown>(null);
  const [resent, setResent] = useState(false);

  useEffect(() => {
    if (secondsLeft <= 0) return;
    const timer = setTimeout(() => setSecondsLeft((value) => value - 1), 1000);
    return () => clearTimeout(timer);
  }, [secondsLeft]);

  const submit = form.handleSubmit((values) => verify.mutate({ email, code: values.code }));

  async function resend() {
    setResending(true);
    setResendError(null);
    try {
      const next = await onResend();
      setSecondsLeft(next.resend_after_seconds);
      setResent(true);
      form.reset({ code: "" });
      verify.reset();
    } catch (error) {
      setResendError(error);
    } finally {
      setResending(false);
    }
  }

  const error = verify.error ?? resendError;
  const errorMessage = error ? codeErrorMessage(error, t) : null;
  const codeField = form.register("code");

  return (
    <div>
      <span className="grid size-11 place-items-center rounded-full bg-primary/10 text-primary">
        <MailCheck className="size-5" aria-hidden />
      </span>
      <h1 className="mt-4 text-2xl font-semibold tracking-tight">{t.auth.codeTitle}</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        {t.auth.codeSentTo}{" "}
        <span className="font-medium text-foreground" dir="ltr">
          {email}
        </span>
      </p>

      <form className="mt-8 space-y-4" noValidate onSubmit={submit}>
        {errorMessage ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{errorMessage}</AlertDescription>
          </Alert>
        ) : resent ? (
          <Alert>
            <AlertDescription>{t.auth.codeResent}</AlertDescription>
          </Alert>
        ) : null}
        <FormField
          id="code"
          label={t.auth.codeLabel}
          hint={interpolate(t.auth.codeHint, { minutes: Math.round(sent.expires_in_seconds / 60) })}
          error={form.formState.errors.code?.message}
          inputMode="numeric"
          autoComplete="one-time-code"
          autoFocus
          maxLength={6}
          dir="ltr"
          className="h-12 text-center font-mono text-2xl tracking-[0.5em]"
          {...codeField}
          onChange={(event) => {
            event.target.value = event.target.value.replace(/\D/g, "").slice(0, 6);
            void codeField.onChange(event);
            // Submit as soon as the full code is entered (also covers paste and OS autofill).
            if (event.target.value.length === 6 && !verify.isPending) void submit();
          }}
        />
        <Button type="submit" className="h-10 w-full" disabled={verify.isPending}>
          {verify.isPending ? t.auth.verifying : t.auth.verify}
        </Button>
      </form>

      <div className="mt-6 flex flex-wrap items-center justify-between gap-2 text-sm">
        <Button variant="link" className="h-auto p-0" onClick={onChangeEmail}>
          {t.auth.changeEmail}
        </Button>
        {secondsLeft > 0 ? (
          <span className="text-muted-foreground tabular-nums">
            {interpolate(t.auth.resendIn, { seconds: secondsLeft })}
          </span>
        ) : (
          <Button variant="link" className="h-auto p-0" disabled={resending} onClick={() => void resend()}>
            {t.auth.resend}
          </Button>
        )}
      </div>
      <p className="mt-6 text-xs leading-relaxed text-muted-foreground">{t.auth.codeHelp}</p>
    </div>
  );
}

export function codeErrorMessage(error: unknown, t: ReturnType<typeof useI18n>["t"]): string {
  if (error instanceof ApiError) {
    if (error.code === "invalid_code") return t.auth.errors.invalidCode;
    if (error.status === 429) {
      const seconds = (error.details as { retry_after_seconds?: number } | null)?.retry_after_seconds ?? 900;
      return interpolate(t.auth.errors.tooManyAttempts, { minutes: Math.ceil(seconds / 60) });
    }
  }
  return describeError(error, t);
}
