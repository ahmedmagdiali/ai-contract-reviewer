import { z } from "zod";

import type { Dictionary } from "@/lib/i18n/dictionaries";

// Mirrors backend validation (app/schemas/auth.py) so users get errors before submitting.
export function emailSchema(t: Dictionary) {
  return z.object({ email: z.email(t.auth.validation.emailInvalid) });
}

export function registerSchema(t: Dictionary) {
  return z.object({
    full_name: z.string().trim().min(1, t.auth.validation.nameRequired).max(200),
    email: z.email(t.auth.validation.emailInvalid),
  });
}

export function codeSchema(t: Dictionary) {
  return z.object({ code: z.string().regex(/^\d{6}$/, t.auth.validation.codeInvalid) });
}

export type EmailValues = z.infer<ReturnType<typeof emailSchema>>;
export type RegisterValues = z.infer<ReturnType<typeof registerSchema>>;
export type CodeValues = z.infer<ReturnType<typeof codeSchema>>;
