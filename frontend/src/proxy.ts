import { NextResponse, type NextRequest } from "next/server";

import { AUTH_PATHS, loginPathFor, PROTECTED_PREFIXES, SESSION_COOKIE } from "@/lib/routes";

/**
 * Optimistic redirects based on the presence of the session cookie. This is a UX shortcut only:
 * the backend validates the session on every API request, and the app shell handles expiry.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const hasSession = request.cookies.has(SESSION_COOKIE);

  const isProtected = PROTECTED_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
  if (isProtected && !hasSession) {
    return NextResponse.redirect(new URL(loginPathFor(pathname + search), request.url));
  }
  if (AUTH_PATHS.includes(pathname) && hasSession && !request.nextUrl.searchParams.has("expired")) {
    return NextResponse.redirect(new URL("/dashboard", request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/dashboard/:path*", "/contracts/:path*", "/settings/:path*", "/login", "/register"],
};
