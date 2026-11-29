"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";

import { FormField } from "@/components/form-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import { safeRedirectPath } from "@/lib/routes";

import { useLogin } from "./hooks";
import { loginSchema, type LoginValues } from "./schemas";

export function LoginForm() {
  const { t } = useI18n();
  const searchParams = useSearchParams();
  const login = useLogin(safeRedirectPath(searchParams.get("next")));
  const schema = useMemo(() => loginSchema(t), [t]);
  const form = useForm<LoginValues>({ resolver: zodResolver(schema), mode: "onTouched" });
  const { errors } = form.formState;

  const errorMessage = login.error ? loginErrorMessage(login.error, t) : null;
  const sessionExpired = searchParams.has("expired") && !login.error;

  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight">{t.auth.loginTitle}</h1>
      <p className="mt-1 text-sm text-muted-foreground">{t.auth.loginSubtitle}</p>

      <form className="mt-8 space-y-4" noValidate onSubmit={form.handleSubmit((values) => login.mutate(values))}>
        {sessionExpired ? (
          <Alert>
            <AlertDescription>{t.auth.errors.sessionExpired}</AlertDescription>
          </Alert>
        ) : null}
        {errorMessage ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{errorMessage}</AlertDescription>
          </Alert>
        ) : null}
        <FormField
          id="email"
          type="email"
          autoComplete="email"
          label={t.auth.email}
          error={errors.email?.message}
          dir="ltr"
          {...form.register("email")}
        />
        <FormField
          id="password"
          type="password"
          autoComplete="current-password"
          label={t.auth.password}
          error={errors.password?.message}
          {...form.register("password")}
        />
        <Button type="submit" className="h-10 w-full" disabled={login.isPending}>
          {login.isPending ? t.auth.signingIn : t.auth.signIn}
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

function loginErrorMessage(error: Error, t: ReturnType<typeof useI18n>["t"]): string {
  if (error instanceof ApiError) {
    if (error.code === "invalid_credentials") return t.auth.errors.invalidCredentials;
    if (error.status === 429) {
      const seconds = (error.details as { retry_after_seconds?: number } | null)?.retry_after_seconds ?? 900;
      return interpolate(t.auth.errors.tooManyAttempts, { minutes: Math.ceil(seconds / 60) });
    }
  }
  return describeError(error, t);
}
