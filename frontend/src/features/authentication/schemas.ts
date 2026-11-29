import { z } from "zod";

import type { Dictionary } from "@/lib/i18n/dictionaries";

// Mirrors backend validation (app/schemas/auth.py) so users get errors before submitting.
export function loginSchema(t: Dictionary) {
  return z.object({
    email: z.email(t.auth.validation.emailInvalid),
    password: z.string().min(1, t.auth.validation.passwordRequired).max(128, t.auth.validation.passwordTooLong),
  });
}

export function registerSchema(t: Dictionary) {
  return z.object({
    full_name: z.string().trim().min(1, t.auth.validation.nameRequired).max(200),
    email: z.email(t.auth.validation.emailInvalid),
    password: z
      .string()
      .min(10, t.auth.validation.passwordTooShort)
      .max(128, t.auth.validation.passwordTooLong),
  });
}

export type LoginValues = z.infer<ReturnType<typeof loginSchema>>;
export type RegisterValues = z.infer<ReturnType<typeof registerSchema>>;
