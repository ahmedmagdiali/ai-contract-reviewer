"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { ApiError, readCookie } from "@/lib/api-client";
import { isLocale, LOCALE_COOKIE } from "@/lib/i18n/config";
import { useI18n } from "@/lib/i18n/provider";
import type { User } from "@/types/api";

import { authApi } from "./api";

export const currentUserKey = ["auth", "me"] as const;

export function useCurrentUser() {
  return useQuery({
    queryKey: currentUserKey,
    queryFn: authApi.me,
    retry: (count, error) => !(error instanceof ApiError && error.status === 401) && count < 2,
    staleTime: 5 * 60 * 1000,
  });
}

/**
 * Reconcile the interface language after sign-in. A language explicitly chosen on this device
 * (the locale cookie) wins and is saved to the profile; otherwise the profile language applies.
 */
function useApplyUserLocale() {
  const { setLocale } = useI18n();
  const queryClient = useQueryClient();
  return (user: User) => {
    const chosen = readCookie(LOCALE_COOKIE);
    if (isLocale(chosen)) {
      if (chosen !== user.preferred_locale) {
        authApi.updateLocale(chosen).then((updated) => queryClient.setQueryData(currentUserKey, updated), () => {});
      }
    } else {
      setLocale(user.preferred_locale);
    }
  };
}

export function useVerifyCode(redirectTo: string) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const applyLocale = useApplyUserLocale();
  return useMutation({
    mutationFn: authApi.verifyCode,
    onSuccess: (user) => {
      queryClient.setQueryData(currentUserKey, user);
      applyLocale(user);
      router.replace(redirectTo);
    },
  });
}

export function useLogout() {
  return useMutation({
    mutationFn: authApi.logout,
    onSettled: () => {
      // A full page load (not client navigation) discards every cached query, so no contract data
      // from this account stays in memory. Clearing the cache in place would instead make mounted
      // queries refetch, get 401 and be treated as an expired session.
      window.location.replace("/login");
    },
  });
}

export function useUpdateLocale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: authApi.updateLocale,
    onSuccess: (user) => queryClient.setQueryData(currentUserKey, user),
  });
}
