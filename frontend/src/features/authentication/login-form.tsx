"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";

import { FormField } from "@/components/form-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n/provider";
import { safeRedirectPath } from "@/lib/routes";
import type { CodeSent } from "@/types/api";

import { authApi } from "./api";
import { CodeStep, codeErrorMessage } from "./code-step";
import { emailSchema, type EmailValues } from "./schemas";

export function LoginForm() {
  const { t } = useI18n();
  const searchParams = useSearchParams();
  const schema = useMemo(() => emailSchema(t), [t]);
  const form = useForm<EmailValues>({ resolver: zodResolver(schema), mode: "onTouched" });
  const [pending, setPending] = useState<{ email: string; sent: CodeSent } | null>(null);
  const [error, setError] = useState<unknown>(null);

  if (pending) {
    return (
      <CodeStep
        email={pending.email}
        sent={pending.sent}
        redirectTo={safeRedirectPath(searchParams.get("next"))}
        onResend={() => authApi.requestLoginCode(pending.email)}
        onChangeEmail={() => setPending(null)}
      />
    );
  }

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    const email = values.email.trim().toLowerCase();
    try {
      setPending({ email, sent: await authApi.requestLoginCode(email) });
    } catch (caught) {
      setError(caught);
    }
  });

  const sessionExpired = searchParams.has("expired") && !error;

  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight">{t.auth.loginTitle}</h1>
      <p className="mt-1 text-sm text-muted-foreground">{t.auth.loginSubtitle}</p>

      <form className="mt-8 space-y-4" noValidate onSubmit={onSubmit}>
        {sessionExpired ? (
          <Alert>
            <AlertDescription>{t.auth.errors.sessionExpired}</AlertDescription>
          </Alert>
        ) : null}
        {error ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{codeErrorMessage(error, t)}</AlertDescription>
          </Alert>
        ) : null}
        <FormField
          id="email"
          type="email"
          autoComplete="email"
          autoFocus
          label={t.auth.email}
          error={form.formState.errors.email?.message}
          dir="ltr"
          {...form.register("email")}
        />
        <Button type="submit" className="h-10 w-full" disabled={form.formState.isSubmitting}>
          {form.formState.isSubmitting ? t.auth.sendingCode : t.auth.sendCode}
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-muted-foreground">
        {t.auth.noAccount}{" "}
        <Link href="/register" className="font-medium text-primary hover:underline">
          {t.auth.goRegister}
        </Link>
      </p>
    </div>
  );
}
