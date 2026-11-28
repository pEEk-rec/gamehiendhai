"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Camera, ChevronRight } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import { AshaApiError, getAshaDashboard, type AshaDashboard, type Severity } from "@/services/asha-api";
import { Card, ErrorBanner, SEVERITY_META, SeverityBadge, formatWhen } from "@/components/asha/ui";
import { cn } from "@/lib/utils";

const ORDER: Severity[] = ["high", "moderate", "low", "none", "retake"];

export default function AshaHome() {
  const { token, user, logout } = useLocalAuth();
  const [data, setData] = useState<AshaDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getAshaDashboard(token || "")
      .then((d) => !cancelled && setData(d))
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof AshaApiError && err.status === 401) logout({ logoutParams: { returnTo: "/asha-signIn" } });
        setError(err instanceof Error ? err.message : "Could not load");
      });
    return () => {
      cancelled = true;
    };
  }, [token, logout]);

  const total = data?.total ?? 0;
  const suspected = data ? data.by_severity.high + data.by_severity.moderate + data.by_severity.low : 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Namaste, {user?.name?.split(" ")[0]}</h1>
          <p className="text-sm text-muted-foreground">Pterygium screening for outdoor workers in your area.</p>
        </div>
        <Link href="/asha/screen" className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-3 text-sm font-medium text-primary-foreground">
          <Camera className="size-4" /> Start new screening
        </Link>
      </div>

      <ErrorBanner message={error} />

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="People screened" value={total} />
        <Stat label="Pterygium suspected" value={suspected} hint={total ? `${Math.round((suspected / Math.max(1, total - (data?.by_severity.retake ?? 0))) * 100)}% of valid screenings` : undefined} />
        <Stat label="Urgent (high)" value={data?.by_severity.high ?? 0} tone="text-destructive" />
        <Stat label="Referrals sent" value={Object.values(data?.referrals ?? {}).reduce((a, b) => a + b, 0)} />
      </div>

      {data && total > 0 && (
        <Card title="Results by severity">
          <div className="flex h-4 overflow-hidden rounded-full bg-muted">
            {ORDER.map((s) =>
              data.by_severity[s] ? (
                <div key={s} className={cn(SEVERITY_META[s].dot)} style={{ width: `${(data.by_severity[s] / total) * 100}%` }} title={`${s}: ${data.by_severity[s]}`} />
              ) : null,
            )}
          </div>
          <div className="mt-3 flex flex-wrap gap-3">
            {ORDER.map((s) => (
              <Link key={s} href={`/asha/screenings?severity=${s}`} className="flex items-center gap-2 text-sm">
                <SeverityBadge severity={s} short /> <span className="tabular-nums">{data.by_severity[s]}</span>
              </Link>
            ))}
          </div>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Follow up first" action={<Link href="/asha/screenings" className="text-xs underline">All screenings</Link>}>
          {!data ? (
            <p className="text-sm text-muted-foreground">Loading...</p>
          ) : data.priority.length === 0 ? (
            <p className="text-sm text-muted-foreground">No one needs follow-up right now.</p>
          ) : (
            <ul className="divide-y divide-border">
              {data.priority.map((p) => (
                <li key={p.id}>
                  <Link href={`/asha/screenings/${p.id}`} className="flex items-center gap-3 py-2.5">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">{p.person_name}</p>
                      <p className="text-xs text-muted-foreground">{p.village || "-"} &middot; grade {p.grade ?? "-"} &middot; {formatWhen(p.created_at)}</p>
                    </div>
                    <SeverityBadge severity={p.severity} short />
                    <ChevronRight className="size-4 text-muted-foreground" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Villages">
          {!data || data.villages.length === 0 ? (
            <p className="text-sm text-muted-foreground">Village summary appears after your first screenings.</p>
          ) : (
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-muted-foreground">
                <tr><th className="py-1">Village</th><th className="text-right">Screened</th><th className="text-right">Suspected</th><th className="text-right">Urgent</th></tr>
              </thead>
              <tbody>
                {data.villages.map((v) => (
                  <tr key={v.village} className="border-t border-border">
                    <td className="py-1.5">{v.village}</td>
                    <td className="text-right tabular-nums">{v.screened}</td>
                    <td className="text-right tabular-nums">{v.suspected}</td>
                    <td className={cn("text-right tabular-nums", v.high > 0 && "font-semibold text-destructive")}>{v.high}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>

      {data && !(data.models.classifier && data.models.segmenter) && (
        <p className="rounded-lg border border-warning/30 bg-warning/5 px-4 py-3 text-sm text-warning">
          Image models are not installed on the server yet; screenings use the questionnaire and your visual grade only.
        </p>
      )}
    </div>
  );
}

function Stat({ label, value, hint, tone }: { label: string; value: number; hint?: string; tone?: string }) {
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">{label}</p>
      <p className={cn("mt-1 text-2xl font-semibold tabular-nums", tone)}>{value}</p>
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}
