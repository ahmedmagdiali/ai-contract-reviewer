import { apiFetch } from "@/lib/api-client";
import type { Locale, User } from "@/types/api";

export interface LoginInput {
  email: string;
  password: string;
}

export interface RegisterInput extends LoginInput {
  full_name: string;
  preferred_locale: Locale;
}

export const authApi = {
  me: () => apiFetch<User>("/api/auth/me"),
  login: (input: LoginInput) => apiFetch<User>("/api/auth/login", { method: "POST", body: JSON.stringify(input) }),
  register: (input: RegisterInput) =>
    apiFetch<User>("/api/auth/register", { method: "POST", body: JSON.stringify(input) }),
  logout: () => apiFetch<void>("/api/auth/logout", { method: "POST" }),
  updateLocale: (preferred_locale: Locale) =>
    apiFetch<User>("/api/auth/me", { method: "PATCH", body: JSON.stringify({ preferred_locale }) }),
};
