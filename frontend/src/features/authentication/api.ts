import { apiFetch } from "@/lib/api-client";
import type { CodeSent, Locale, User } from "@/types/api";

export interface RegisterCodeInput {
  email: string;
  full_name: string;
  preferred_locale: Locale;
}

export interface VerifyCodeInput {
  email: string;
  code: string;
}

export const authApi = {
  me: () => apiFetch<User>("/api/auth/me"),
  requestLoginCode: (email: string) =>
    apiFetch<CodeSent>("/api/auth/login/code", { method: "POST", body: JSON.stringify({ email }) }),
  requestRegisterCode: (input: RegisterCodeInput) =>
    apiFetch<CodeSent>("/api/auth/register/code", { method: "POST", body: JSON.stringify(input) }),
  verifyCode: (input: VerifyCodeInput) =>
    apiFetch<User>("/api/auth/verify", { method: "POST", body: JSON.stringify(input) }),
  logout: () => apiFetch<void>("/api/auth/logout", { method: "POST" }),
  updateLocale: (preferred_locale: Locale) =>
    apiFetch<User>("/api/auth/me", { method: "PATCH", body: JSON.stringify({ preferred_locale }) }),
};
