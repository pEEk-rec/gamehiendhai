"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ChevronRight, Search } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import { AshaApiError, listScreenings, type ScreeningListItem, type Severity } from "@/services/asha-api";
import { ErrorBanner, SeverityBadge, formatWhen, inputClass } from "@/components/asha/ui";
import { cn } from "@/lib/utils";

const FILTERS: ("" | Severity)[] = ["", "high", "moderate", "low", "none", "retake"];

function ScreeningsList() {
  const { token, logout } = useLocalAuth();
  const router = useRouter();
  const params = useSearchParams();
  const severity = params.get("severity") || "";
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<ScreeningListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await listScreenings(token || "", { severity, q: q.trim() }));
    } catch (err) {
      if (err instanceof AshaApiError && err.status === 401) logout({ logoutParams: { returnTo: "/asha-signIn" } });
      setError(err instanceof Error ? err.message : "Could not load");
    }
  }, [token, severity, q, logout]);

  useEffect(() => {
    const t = setTimeout(load, 250);
    return () => clearTimeout(t);
  }, [load]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">Screenings</h1>
        <Link href="/asha/screen" className="rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground">New screening</Link>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-56 flex-1">
          <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <input className={cn(inputClass, "pl-9")} placeholder="Search name, village or phone" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="flex flex-wrap gap-1">
          {FILTERS.map((f) => (
            <button
              key={f || "all"}
              onClick={() => router.replace(f ? `/asha/screenings?severity=${f}` : "/asha/screenings")}
              className={cn("rounded-full border px-3 py-1 text-xs capitalize", severity === f ? "border-primary bg-primary text-primary-foreground" : "border-border")}
            >
              {f || "All"}
            </button>
          ))}
        </div>
      </div>

      <ErrorBanner message={error} />

      {!rows ? (
        <p className="text-sm text-muted-foreground">Loading...</p>
      ) : rows.length === 0 ? (
        <div className="rounded-xl border border-border bg-card p-10 text-center text-sm text-muted-foreground">No screenings yet.</div>
      ) : (
        <ul className="divide-y divide-border rounded-xl border border-border bg-card">
          {rows.map((r) => (
            <li key={r.id}>
              <Link href={`/asha/screenings/${r.id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-accent/40">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{r.person_name} <span className="font-normal text-muted-foreground">&middot; {r.age ?? "-"}y &middot; {r.eye} eye</span></p>
                  <p className="text-xs text-muted-foreground">
                    {r.village || "-"} &middot; {formatWhen(r.created_at)}
                    {r.grade ? ` · grade ${r.grade}` : ""}
                    {r.encroachment_mm ? ` · ${r.encroachment_mm} mm` : ""}
                    {r.referral_status ? ` · referral ${r.referral_status.replace("_", " ")}` : ""}
                  </p>
                </div>
                <SeverityBadge severity={r.severity} short />
                <ChevronRight className="size-4 text-muted-foreground" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function ScreeningsPage() {
  return (
    <Suspense fallback={<p className="text-sm text-muted-foreground">Loading...</p>}>
      <ScreeningsList />
    </Suspense>
  );
}
