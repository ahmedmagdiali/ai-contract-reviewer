import Link from "next/link";
import { CheckCircle2, CircleDashed, FileText, Languages, ShieldCheck } from "lucide-react";

import { LocaleSwitcher } from "@/components/layout/locale-switcher";
import { Logo } from "@/components/layout/logo";
import { Button } from "@/components/ui/button";
import { getDictionary } from "@/lib/i18n/dictionaries";
import { getRequestLocale } from "@/lib/i18n/server";

const featureIcons = [ShieldCheck, FileText, Languages];

export default async function LandingPage() {
  const t = getDictionary(await getRequestLocale());

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b bg-background">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-2 px-4 sm:px-6">
          <Logo />
          <div className="ms-auto flex items-center gap-1">
            <LocaleSwitcher />
            <Button variant="ghost" size="sm" asChild>
              <Link href="/login">{t.landing.navSignIn}</Link>
            </Button>
            <Button size="sm" asChild className="hidden sm:inline-flex">
              <Link href="/register">{t.landing.navGetStarted}</Link>
            </Button>
          </div>
        </div>
      </header>

      <main className="flex-1">
        <section className="mx-auto max-w-6xl px-4 pt-20 pb-16 sm:px-6 sm:pt-28">
          <p className="text-sm font-medium text-primary">{t.landing.eyebrow}</p>
          <h1 className="mt-3 max-w-3xl text-4xl font-semibold tracking-tight text-balance sm:text-5xl">
            {t.landing.title}
          </h1>
          <p className="mt-5 max-w-2xl text-lg leading-relaxed text-muted-foreground">{t.landing.subtitle}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button size="lg" asChild className="h-11 px-5">
              <Link href="/register">{t.landing.ctaPrimary}</Link>
            </Button>
            <Button size="lg" variant="outline" asChild className="h-11 px-5">
              <Link href="/login">{t.landing.ctaSecondary}</Link>
            </Button>
          </div>
        </section>

        <section className="border-y bg-card">
          <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6">
            <h2 className="text-xl font-semibold tracking-tight">{t.landing.featuresTitle}</h2>
            <div className="mt-8 grid gap-8 md:grid-cols-3">
              {t.landing.features.map((feature, index) => {
                const Icon = featureIcons[index] ?? FileText;
                return (
                  <div key={feature.title}>
                    <span className="grid size-10 place-items-center rounded-lg bg-primary/10 text-primary">
                      <Icon className="size-5" aria-hidden />
                    </span>
                    <h3 className="mt-4 font-medium">{feature.title}</h3>
                    <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{feature.body}</p>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-4 py-16 sm:px-6">
          <h2 className="text-xl font-semibold tracking-tight">{t.landing.statusTitle}</h2>
          <div className="mt-8 grid gap-6 md:grid-cols-2">
            <StatusList title={t.landing.statusAvailable} items={t.landing.statusAvailableItems} done />
            <StatusList title={t.landing.statusNext} items={t.landing.statusNextItems} done={false} />
          </div>
        </section>
      </main>

      <footer className="border-t">
        <p className="mx-auto max-w-6xl px-4 py-6 text-xs leading-relaxed text-muted-foreground sm:px-6">
          {t.landing.disclaimer}
        </p>
      </footer>
    </div>
  );
}

function StatusList({ title, items, done }: { title: string; items: string[]; done: boolean }) {
  const Icon = done ? CheckCircle2 : CircleDashed;
  return (
    <div className="rounded-xl border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground">{title}</h3>
      <ul className="mt-4 space-y-3">
        {items.map((item) => (
          <li key={item} className="flex items-center gap-3 text-sm">
            <Icon className={done ? "size-4 text-emerald-600" : "size-4 text-muted-foreground"} aria-hidden />
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}
