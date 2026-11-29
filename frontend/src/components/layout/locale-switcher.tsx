"use client";

import { Languages } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useCurrentUser, useUpdateLocale } from "@/features/authentication/hooks";
import { useI18n } from "@/lib/i18n/provider";

function SwitchButton({ onClick }: { onClick: () => void }) {
  const { t } = useI18n();
  return (
    <Button variant="ghost" size="sm" onClick={onClick} aria-label={t.common.switchLanguageLabel}>
      <Languages aria-hidden />
      {t.common.switchLanguage}
    </Button>
  );
}

/** Language toggle for public pages (no account to save the choice to). */
export function LocaleSwitcher() {
  const { locale, setLocale } = useI18n();
  return <SwitchButton onClick={() => setLocale(locale === "ar" ? "en" : "ar")} />;
}

/** Language toggle inside the app: the choice is also saved to the user's profile. */
export function AccountLocaleSwitcher() {
  const { locale, setLocale } = useI18n();
  const { data: user } = useCurrentUser();
  const updateLocale = useUpdateLocale();
  return (
    <SwitchButton
      onClick={() => {
        const next = locale === "ar" ? "en" : "ar";
        setLocale(next);
        if (user) updateLocale.mutate(next);
      }}
    />
  );
}
