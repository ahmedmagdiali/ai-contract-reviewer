"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";

import { FormField } from "@/components/form-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n/provider";
import type { CodeSent } from "@/types/api";

import { authApi, type RegisterCodeInput } from "./api";
import { CodeStep, codeErrorMessage } from "./code-step";
import { registerSchema, type RegisterValues } from "./schemas";

export function RegisterForm() {
  const { t, locale } = useI18n();
  const schema = useMemo(() => registerSchema(t), [t]);
  const form = useForm<RegisterValues>({ resolver: zodResolver(schema), mode: "onTouched" });
  const [pending, setPending] = useState<{ input: RegisterCodeInput; sent: CodeSent } | null>(null);
  const [error, setError] = useState<unknown>(null);

  if (pending) {
    return (
      <CodeStep
        email={pending.input.email}
        sent={pending.sent}
        redirectTo="/dashboard"
        onResend={() => authApi.requestRegisterCode(pending.input)}
        onChangeEmail={() => setPending(null)}
      />
    );
  }

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    const input = { ...values, email: values.email.trim().toLowerCase(), preferred_locale: locale };
    try {
      setPending({ input, sent: await authApi.requestRegisterCode(input) });
    } catch (caught) {
      setError(caught);
    }
  });

  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight">{t.auth.registerTitle}</h1>
      <p className="mt-1 text-sm text-muted-foreground">{t.auth.registerSubtitle}</p>

      <form className="mt-8 space-y-4" noValidate onSubmit={onSubmit}>
        {error ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{codeErrorMessage(error, t)}</AlertDescription>
          </Alert>
        ) : null}
        <FormField
          id="full_name"
          autoComplete="name"
          autoFocus
          label={t.auth.fullName}
          error={form.formState.errors.full_name?.message}
          {...form.register("full_name")}
        />
        <FormField
          id="email"
          type="email"
          autoComplete="email"
          label={t.auth.email}
          hint={t.auth.registerEmailHint}
          error={form.formState.errors.email?.message}
          dir="ltr"
          {...form.register("email")}
        />
        <Button type="submit" className="h-10 w-full" disabled={form.formState.isSubmitting}>
          {form.formState.isSubmitting ? t.auth.sendingCode : t.auth.continue}
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-muted-foreground">
        {t.auth.haveAccount}{" "}
        <Link href="/login" className="font-medium text-primary hover:underline">
          {t.auth.goLogin}
        </Link>
      </p>
    </div>
  );
}
