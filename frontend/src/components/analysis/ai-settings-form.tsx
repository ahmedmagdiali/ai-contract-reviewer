"use client";

import { useState } from "react";
import { CheckCircle2, Cpu, KeyRound, Server, XCircle } from "lucide-react";
import { toast } from "sonner";

import { FormField } from "@/components/form-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useSaveAiSettings, useTestAiSettings } from "@/features/analysis/hooks";
import { describeError } from "@/lib/errors";
import { interpolate } from "@/lib/i18n/format";
import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";
import type { AiProviderMode, AiSettings } from "@/types/api";

export function AiSettingsForm({ settings }: { settings: AiSettings }) {
  const { t } = useI18n();
  const save = useSaveAiSettings();
  const test = useTestAiSettings();
  const [mode, setMode] = useState<AiProviderMode>(settings.mode);
  const [apiKey, setApiKey] = useState("");
  const [removeKey, setRemoveKey] = useState(false);
  const [model, setModel] = useState(settings.mode === "system" ? "" : (settings.model ?? ""));
  const [baseUrl, setBaseUrl] = useState(settings.base_url ?? "");
  const [error, setError] = useState<string | null>(null);

  const options: { value: AiProviderMode; title: string; description: string; icon: typeof Cpu; disabled?: boolean }[] = [
    {
      value: "system",
      title: t.settings.modeSystem,
      description: settings.system_available
        ? interpolate(t.settings.modeSystemDescription, { model: settings.system_model ?? "" })
        : t.settings.modeSystemUnavailable,
      icon: Cpu,
      disabled: !settings.system_available,
    },
    { value: "openai", title: t.settings.modeOpenai, description: t.settings.modeOpenaiDescription, icon: KeyRound },
    { value: "custom", title: t.settings.modeCustom, description: t.settings.modeCustomDescription, icon: Server },
  ];

  function validate(): string | null {
    if (mode === "openai" && !apiKey.trim() && (!settings.has_api_key || removeKey)) return t.settings.errors.keyRequired;
    if (mode === "custom" && !baseUrl.trim()) return t.settings.errors.urlRequired;
    if (mode === "custom" && !model.trim()) return t.settings.errors.modelRequired;
    return null;
  }

  function onSave() {
    const problem = validate();
    setError(problem);
    if (problem) return;
    save.mutate(
      {
        mode,
        model: mode === "system" ? null : model.trim() || null,
        base_url: mode === "custom" ? baseUrl.trim() : null,
        // undefined keeps the stored key; "" removes it.
        api_key: apiKey.trim() ? apiKey.trim() : removeKey ? "" : undefined,
      },
      {
        onSuccess: () => {
          setApiKey("");
          setRemoveKey(false);
          test.reset();
          toast.success(t.settings.saved);
        },
        onError: (caught) => setError(describeError(caught, t)),
      },
    );
  }

  const keyHint = settings.has_api_key && !removeKey
    ? settings.api_key_hint
      ? interpolate(t.settings.apiKeySaved, { hint: settings.api_key_hint })
      : t.settings.apiKeySavedNoHint
    : t.settings.apiKeyHint;
  const dirty = mode !== settings.mode || apiKey !== "" || removeKey || (mode !== "system" && model !== (settings.model ?? "")) || (mode === "custom" && baseUrl !== (settings.base_url ?? ""));

  return (
    <form
      noValidate
      className="space-y-6"
      onSubmit={(event) => {
        event.preventDefault();
        onSave();
      }}
    >
      <fieldset className="space-y-3">
        <legend className="sr-only">{t.settings.aiTitle}</legend>
        {options.map(({ value, title, description, icon: Icon, disabled }) => (
          <label
            key={value}
            className={cn(
              "flex cursor-pointer gap-3 rounded-xl border bg-card p-4 transition-colors",
              mode === value ? "border-primary ring-1 ring-primary" : "hover:bg-muted/40",
              disabled && "cursor-not-allowed opacity-60",
            )}
          >
            <input
              type="radio"
              name="mode"
              value={value}
              checked={mode === value}
              disabled={disabled}
              onChange={() => {
                setMode(value);
                setError(null);
                test.reset();
              }}
              className="mt-1 size-4 accent-[var(--primary)]"
            />
            <Icon className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden />
            <span>
              <span className="block font-medium">{title}</span>
              <span className="block text-sm text-muted-foreground">{description}</span>
            </span>
          </label>
        ))}
      </fieldset>

      {mode === "custom" ? (
        <div className="space-y-4 rounded-xl border bg-card p-5">
          <FormField
            id="base_url"
            label={t.settings.baseUrl}
            hint={t.settings.baseUrlHint}
            value={baseUrl}
            placeholder="https://…/v1"
            dir="ltr"
            inputMode="url"
            onChange={(event) => setBaseUrl(event.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            {settings.private_endpoints_allowed ? t.settings.privateAllowed : t.settings.privateBlocked}
          </p>
          <FormField
            id="model"
            label={t.settings.model}
            value={model}
            placeholder={t.settings.modelPlaceholder}
            dir="ltr"
            onChange={(event) => setModel(event.target.value)}
          />
        </div>
      ) : null}

      {mode === "openai" || mode === "custom" ? (
        <div className="space-y-4 rounded-xl border bg-card p-5">
          <FormField
            id="api_key"
            type="password"
            autoComplete="off"
            label={mode === "openai" ? t.settings.apiKey : t.settings.apiKeyOptional}
            hint={keyHint}
            value={apiKey}
            placeholder={mode === "openai" ? "sk-…" : undefined}
            dir="ltr"
            onChange={(event) => setApiKey(event.target.value)}
          />
          {settings.has_api_key && !removeKey ? (
            <Button type="button" variant="link" className="h-auto p-0 text-destructive" onClick={() => setRemoveKey(true)}>
              {t.settings.removeKey}
            </Button>
          ) : null}
          {mode === "openai" ? (
            <FormField
              id="openai_model"
              label={interpolate(t.settings.modelOptional, { model: settings.system_model ?? "" })}
              value={model}
              dir="ltr"
              onChange={(event) => setModel(event.target.value)}
            />
          ) : null}
        </div>
      ) : null}

      {error ? (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      {test.data ? (
        <Alert variant={test.data.ok ? "default" : "destructive"} aria-live="polite">
          {test.data.ok ? <CheckCircle2 className="text-emerald-600" aria-hidden /> : <XCircle aria-hidden />}
          <AlertDescription>
            {test.data.ok
              ? interpolate(t.settings.testOk, { provider: test.data.label ?? "", model: test.data.model ?? "" })
              : interpolate(t.settings.testFailed, { message: test.data.message ?? "" })}
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={save.isPending}>
          {save.isPending ? t.settings.saving : t.settings.save}
        </Button>
        <Button type="button" variant="outline" disabled={test.isPending || dirty} onClick={() => test.mutate()}>
          {test.isPending ? t.settings.testing : t.settings.test}
        </Button>
      </div>
    </form>
  );
}
