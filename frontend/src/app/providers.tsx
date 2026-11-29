"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { DirectionProvider } from "@/components/ui/direction";
import { Toaster } from "@/components/ui/sonner";
import { ApiError } from "@/lib/api-client";
import { directionFor, type Locale } from "@/lib/i18n/config";
import { I18nProvider } from "@/lib/i18n/provider";
import { PUBLIC_PATHS, loginPathFor } from "@/lib/routes";

function redirectToLoginOnExpiredSession(error: unknown) {
  if (!(error instanceof ApiError) || error.status !== 401) return;
  const { pathname, search } = window.location;
  if (PUBLIC_PATHS.includes(pathname)) return;
  window.location.assign(loginPathFor(pathname + search, true));
}

export function Providers({ locale, children }: { locale: Locale; children: ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        queryCache: new QueryCache({ onError: redirectToLoginOnExpiredSession }),
        mutationCache: new MutationCache({ onError: redirectToLoginOnExpiredSession }),
        defaultOptions: {
          queries: {
            staleTime: 30 * 1000,
            refetchOnWindowFocus: false,
            retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
          },
        },
      }),
  );

  return (
    <QueryClientProvider client={queryClient}>
      <I18nProvider locale={locale}>
        <DirectionProvider dir={directionFor(locale)}>
          {children}
          <Toaster position={locale === "ar" ? "bottom-left" : "bottom-right"} richColors />
        </DirectionProvider>
      </I18nProvider>
    </QueryClientProvider>
  );
}
