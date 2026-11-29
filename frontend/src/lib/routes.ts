export const PUBLIC_PATHS = ["/", "/login", "/register"];
export const AUTH_PATHS = ["/login", "/register"];
export const PROTECTED_PREFIXES = ["/dashboard", "/contracts", "/settings"];

export const SESSION_COOKIE = "acr_session";

/** Only same-site relative paths are accepted as post-login redirects (prevents open redirects). */
export function safeRedirectPath(value: string | null | undefined, fallback = "/dashboard"): string {
  if (!value || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) return fallback;
  return value;
}

export function loginPathFor(next: string, expired = false): string {
  const params = new URLSearchParams({ next });
  if (expired) params.set("expired", "1");
  return `/login?${params.toString()}`;
}
