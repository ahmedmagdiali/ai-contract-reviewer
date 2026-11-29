"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { FileText, LayoutDashboard, LogOut, Settings, Upload, UserRound } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentUser, useLogout } from "@/features/authentication/hooks";
import { ApiError } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import { useI18n } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

import { AccountLocaleSwitcher } from "./locale-switcher";
import { Logo } from "./logo";

export function AppShell({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const pathname = usePathname();
  // An expired session (401) is redirected to /login by the global query error handler.
  const { data: user, error, isPending, refetch } = useCurrentUser();
  const logout = useLogout();

  const navItems = [
    { href: "/dashboard", label: t.nav.dashboard, icon: LayoutDashboard, exact: true },
    { href: "/contracts", label: t.nav.contracts, icon: FileText, exact: false },
    { href: "/contracts/upload", label: t.nav.upload, icon: Upload, exact: true },
    { href: "/settings", label: t.nav.settings, icon: Settings, exact: true },
  ];
  const isActive = (href: string, exact: boolean) =>
    exact ? pathname === href : pathname === href || (pathname.startsWith(`${href}/`) && pathname !== "/contracts/upload");

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b bg-background/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-4 px-4 sm:px-6">
          <Logo href="/dashboard" />
          <nav aria-label={t.nav.mainNavigation} className="ms-6 hidden items-center gap-1 md:flex">
            {navItems.map(({ href, label, icon: Icon, exact }) => (
              <Link
                key={href}
                href={href}
                aria-current={isActive(href, exact) ? "page" : undefined}
                className={cn(
                  "flex items-center gap-2 rounded-md px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
                  isActive(href, exact) && "bg-muted font-medium text-foreground",
                )}
              >
                <Icon className="size-4" aria-hidden />
                {label}
              </Link>
            ))}
          </nav>
          <div className="ms-auto flex items-center gap-1">
            <AccountLocaleSwitcher />
            {isPending ? (
              <Skeleton className="size-8 rounded-full" />
            ) : user ? (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="ghost" size="icon" aria-label={t.nav.accountMenu} className="rounded-full">
                    <span className="grid size-8 place-items-center rounded-full bg-primary/10 text-sm font-semibold text-primary">
                      {user.full_name.trim().charAt(0).toUpperCase() || <UserRound className="size-4" />}
                    </span>
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-60">
                  <DropdownMenuLabel className="font-normal">
                    <div className="truncate text-sm font-medium">{user.full_name}</div>
                    <div className="truncate text-xs text-muted-foreground">{user.email}</div>
                  </DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onSelect={() => logout.mutate()} disabled={logout.isPending}>
                    <LogOut aria-hidden />
                    {t.auth.signOut}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            ) : null}
          </div>
        </div>
        <nav aria-label={t.nav.mainNavigation} className="flex gap-1 overflow-x-auto border-t px-2 py-1.5 md:hidden">
          {navItems.map(({ href, label, icon: Icon, exact }) => (
            <Link
              key={href}
              href={href}
              aria-current={isActive(href, exact) ? "page" : undefined}
              className={cn(
                "flex shrink-0 items-center gap-1.5 rounded-md px-3 py-2 text-sm text-muted-foreground",
                isActive(href, exact) && "bg-muted font-medium text-foreground",
              )}
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </Link>
          ))}
        </nav>
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6">
        {user ? (
          children
        ) : error && !(error instanceof ApiError && error.status === 401) ? (
          <div role="alert" className="mx-auto max-w-md py-16 text-center">
            <p className="text-sm text-muted-foreground">{describeError(error, t)}</p>
            <Button className="mt-4" variant="outline" onClick={() => refetch()}>
              {t.common.retry}
            </Button>
          </div>
        ) : (
          <ShellLoading />
        )}
      </main>
    </div>
  );
}

function ShellLoading() {
  return (
    <div className="space-y-4" aria-busy>
      <Skeleton className="h-8 w-64" />
      <Skeleton className="h-4 w-96 max-w-full" />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-24" />
        ))}
      </div>
    </div>
  );
}
