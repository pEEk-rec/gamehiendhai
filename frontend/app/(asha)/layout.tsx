"use client";

import Link from "next/link";
import Image from "next/image";
import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Camera, ClipboardList, LayoutDashboard, LogOut, Users } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import { cn } from "@/lib/utils";

const nav = [
  { href: "/asha", label: "Home", icon: LayoutDashboard, match: (p: string) => p === "/asha" },
  { href: "/asha/patients", label: "Patients", icon: Users, match: (p: string) => p.startsWith("/asha/patients") },
  { href: "/asha/screen", label: "New screening", icon: Camera, match: (p: string) => p.startsWith("/asha/screen") && !p.startsWith("/asha/screenings") },
  { href: "/asha/screenings", label: "Screenings", icon: ClipboardList, match: (p: string) => p.startsWith("/asha/screenings") },
];

export default function AshaLayout({ children }: { children: React.ReactNode }) {
  const { isLoading, user, token, logout } = useLocalAuth();
  const router = useRouter();
  const pathname = usePathname();
  const access = isLoading ? "loading" : !user || !token ? "signin" : user.role === "asha" ? "allow" : "forbidden";

  useEffect(() => {
    if (access === "signin") router.replace("/asha-signIn");
    if (access === "forbidden") router.replace(user?.role === "patient" ? "/patient" : "/dashboard");
  }, [access, router, user?.role]);

  if (access !== "allow") {
    return <div className="flex min-h-screen items-center justify-center text-sm text-muted-foreground">Loading...</div>;
  }

  return (
    <div className="min-h-screen pb-20 md:pb-0">
      <header className="sticky top-0 z-30 print:hidden border-b border-border bg-background/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-4 px-4">
          <Link href="/asha" className="flex items-center gap-2 font-serif text-xl tracking-tight">
            <Image src="/assets/Clarus.png" alt="" width={26} height={26} />
            CareSync <span className="hidden text-sm font-sans text-muted-foreground sm:inline">ASHA Eye Screening</span>
          </Link>
          <nav className="ml-6 hidden gap-1 md:flex" aria-label="ASHA navigation">
            {nav.map((n) => (
              <Link
                key={n.href}
                href={n.href}
                aria-current={n.match(pathname) ? "page" : undefined}
                className={cn("rounded-lg px-3 py-2 text-sm", n.match(pathname) ? "bg-accent font-medium" : "text-muted-foreground hover:bg-accent/60")}
              >
                {n.label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <span className="hidden text-right text-xs leading-tight sm:block">
              <span className="block font-medium">{user?.name}</span>
              <span className="text-muted-foreground">{[user?.village, user?.district].filter(Boolean).join(", ")}</span>
            </span>
            <button onClick={() => logout({ logoutParams: { returnTo: "/asha-signIn" } })} className="rounded-lg p-2 text-destructive hover:bg-destructive/10" aria-label="Sign out">
              <LogOut className="size-4" />
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-5">{children}</main>

      <nav className="fixed inset-x-0 bottom-0 z-30 print:hidden grid grid-cols-4 border-t border-border bg-background md:hidden" aria-label="ASHA navigation">
        {nav.map((n) => (
          <Link key={n.href} href={n.href} className={cn("flex flex-col items-center gap-0.5 py-2.5 text-[11px]", n.match(pathname) ? "font-medium text-foreground" : "text-muted-foreground")}>
            <n.icon className="size-5" />
            {n.label}
          </Link>
        ))}
      </nav>
    </div>
  );
}
