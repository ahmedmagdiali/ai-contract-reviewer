"use client";

import Link from "next/link";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";

import { FormField } from "@/components/form-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import { useI18n } from "@/lib/i18n/provider";

import { useRegister } from "./hooks";
import { registerSchema, type RegisterValues } from "./schemas";

export function RegisterForm() {
  const { t, locale } = useI18n();
  const registerUser = useRegister();
  const schema = useMemo(() => registerSchema(t), [t]);
  const form = useForm<RegisterValues>({ resolver: zodResolver(schema), mode: "onTouched" });
  const { errors } = form.formState;

  const error = registerUser.error;
  const errorMessage = error
    ? error instanceof ApiError && error.code === "email_taken"
      ? t.auth.errors.emailTaken
      : describeError(error, t)
    : null;

  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight">{t.auth.registerTitle}</h1>
      <p className="mt-1 text-sm text-muted-foreground">{t.auth.registerSubtitle}</p>

      <form
        className="mt-8 space-y-4"
        noValidate
        onSubmit={form.handleSubmit((values) => registerUser.mutate({ ...values, preferred_locale: locale }))}
      >
        {errorMessage ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>
              {errorMessage}{" "}
              {error instanceof ApiError && error.code === "email_taken" ? (
                <Link href="/login" className="font-medium underline">
                  {t.auth.goLogin}
                </Link>
              ) : null}
            </AlertDescription>
          </Alert>
        ) : null}
        <FormField
          id="full_name"
          autoComplete="name"
          label={t.auth.fullName}
          error={errors.full_name?.message}
          {...form.register("full_name")}
        />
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
          autoComplete="new-password"
          label={t.auth.password}
          hint={t.auth.passwordHint}
          error={errors.password?.message}
          {...form.register("password")}
        />
        <Button type="submit" className="h-10 w-full" disabled={registerUser.isPending}>
          {registerUser.isPending ? t.auth.creatingAccount : t.auth.createAccount}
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
