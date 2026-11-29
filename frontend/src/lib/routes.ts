export const PUBLIC_PATHS = ["/", "/login", "/register"];
export const AUTH_PATHS = ["/login", "/register"];
export const PROTECTED_PREFIXES = ["/dashboard", "/contracts", "/settings"];

export const SESSION_COOKIE = "acr_session";

/**
 * Only same-site relative paths are accepted as post-login redirects (prevents open redirects).
 * Backslashes and control characters are refused outright: browsers strip tabs/newlines and treat
 * "\\" like "/", so "/\t/evil.com" or "/\\evil.com" would otherwise become "//evil.com".
 */
export function safeRedirectPath(value: string | null | undefined, fallback = "/dashboard"): string {
  if (!value || !value.startsWith("/") || /[\\\u0000-\u001f\u007f]/.test(value)) return fallback;
  if (value.startsWith("//")) return fallback;
  try {
    // Must resolve to this origin.
    const resolved = new URL(value, "https://placeholder.invalid");
    if (resolved.origin !== "https://placeholder.invalid") return fallback;
    return resolved.pathname + resolved.search + resolved.hash;
  } catch {
    return fallback;
  }
}

export function loginPathFor(next: string, expired = false): string {
  const params = new URLSearchParams({ next });
  if (expired) params.set("expired", "1");
  return `/login?${params.toString()}`;
}
