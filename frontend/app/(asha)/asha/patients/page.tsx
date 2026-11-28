"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ChevronRight, Search, UserPlus } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import { AshaApiError, listPatients, type PatientListItem } from "@/services/asha-api";
import { ErrorBanner, SeverityBadge, formatWhen, inputClass } from "@/components/asha/ui";
import { cn } from "@/lib/utils";

export default function PatientsPage() {
  const { token, logout } = useLocalAuth();
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<PatientListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const t = setTimeout(() => {
      listPatients(token || "", { q: q.trim() })
        .then((r) => !cancelled && setRows(r))
        .catch((err) => {
          if (cancelled) return;
          if (err instanceof AshaApiError && err.status === 401) logout({ logoutParams: { returnTo: "/asha-signIn" } });
          setError(err instanceof Error ? err.message : "Could not load patients");
        });
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [token, q, logout]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">My patients</h1>
          <p className="text-sm text-muted-foreground">People you have registered, most urgent first.</p>
        </div>
        <Link href="/asha/patients/new" className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground">
          <UserPlus className="size-4" /> Register patient
        </Link>
      </div>

      <div className="relative">
        <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
        <input className={cn(inputClass, "pl-9")} placeholder="Search name, village or phone" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>

      <ErrorBanner message={error} />

      {!rows ? (
        <p className="text-sm text-muted-foreground">Loading...</p>
      ) : rows.length === 0 ? (
        <div className="rounded-xl border border-border bg-card p-10 text-center text-sm text-muted-foreground">
          {q ? "No patients match your search." : "No patients yet. Register someone to start screening."}
        </div>
      ) : (
        <ul className="divide-y divide-border rounded-xl border border-border bg-card">
          {rows.map((p) => (
            <li key={p.id}>
              <Link href={`/asha/patients/${p.id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-accent/40">
                <div className="flex size-10 shrink-0 items-center justify-center rounded-full bg-muted text-sm font-semibold">
                  {p.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase()}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">
                    {p.name} <span className="font-normal text-muted-foreground">&middot; {p.age ?? "-"}y {p.sex ? p.sex.charAt(0).toUpperCase() : ""}</span>
                  </p>
                  <p className="truncate text-xs text-muted-foreground">
                    {p.village || "-"} &middot; {p.screening_count} screening{p.screening_count === 1 ? "" : "s"}
                    {p.last_at ? ` · last ${formatWhen(p.last_at)}` : ""}
                    {p.referral_status ? ` · referral ${p.referral_status.replace("_", " ")}` : ""}
                  </p>
                </div>
                {p.last_severity ? <SeverityBadge severity={p.last_severity} short /> : <span className="text-xs text-muted-foreground">Not screened</span>}
                <ChevronRight className="size-4 text-muted-foreground" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
