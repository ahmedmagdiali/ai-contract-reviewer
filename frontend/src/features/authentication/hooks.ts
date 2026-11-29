"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { ApiError } from "@/lib/api-client";
import { useI18n } from "@/lib/i18n/provider";
import type { User } from "@/types/api";

import { authApi, type LoginInput, type RegisterInput } from "./api";

export const currentUserKey = ["auth", "me"] as const;

export function useCurrentUser() {
  return useQuery({
    queryKey: currentUserKey,
    queryFn: authApi.me,
    retry: (count, error) => !(error instanceof ApiError && error.status === 401) && count < 2,
    staleTime: 5 * 60 * 1000,
  });
}

/** Signed-in users see the interface in their saved language. */
function useApplyUserLocale() {
  const { locale, setLocale } = useI18n();
  return (user: User) => {
    if (user.preferred_locale !== locale) setLocale(user.preferred_locale);
  };
}

export function useLogin(redirectTo: string) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const applyLocale = useApplyUserLocale();
  return useMutation({
    mutationFn: (input: LoginInput) => authApi.login(input),
    onSuccess: (user) => {
      queryClient.setQueryData(currentUserKey, user);
      applyLocale(user);
      router.replace(redirectTo);
    },
  });
}

export function useRegister() {
  const queryClient = useQueryClient();
  const router = useRouter();
  return useMutation({
    mutationFn: (input: RegisterInput) => authApi.register(input),
    onSuccess: (user) => {
      queryClient.setQueryData(currentUserKey, user);
      router.replace("/dashboard");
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
