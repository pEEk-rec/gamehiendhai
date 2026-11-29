"use client";

import Link from "next/link";
import { ChevronRight } from "lucide-react";
import type { PatientScreening } from "@/services/asha-api";
import { SEVERITY_META, SeverityBadge, formatWhen } from "@/components/asha/ui";
import { cn } from "@/lib/utils";

// Per-eye screening timeline: every visit oldest -> newest, with how far the
// growth reached (mm onto the cornea) and the change since the previous measured
// visit. A small chart shows the trend once an eye has two measurements.

const DAY = 86_400_000;

type Row = PatientScreening & { change_mm: number | null; days_since: number | null };

function withChanges(list: PatientScreening[]): Row[] {
  const sorted = [...list].sort((a, b) => +new Date(a.created_at) - +new Date(b.created_at));
  let last: PatientScreening | null = null;
  return sorted.map((s) => {
    const measured = s.severity !== "retake" && s.encroachment_mm != null;
    const row: Row = {
      ...s,
      change_mm: measured && last ? +(s.encroachment_mm! - last.encroachment_mm!).toFixed(2) : null,
      days_since: measured && last ? Math.max(1, Math.round((+new Date(s.created_at) - +new Date(last.created_at)) / DAY)) : null,
    };
    if (measured) last = s;
    return row;
  });
}

export function ScreeningTimeline({ screenings }: { screenings: PatientScreening[] }) {
  if (screenings.length === 0) return <p className="text-sm text-muted-foreground">Not screened yet.</p>;
  const eyes = (["right", "left", "unknown"] as const).filter((e) => screenings.some((s) => s.eye === e));
  return (
    <div className="grid gap-6 md:grid-cols-2">
      {eyes.map((eye) => (
        <EyeTimeline key={eye} eye={eye} rows={withChanges(screenings.filter((s) => s.eye === eye))} />
      ))}
    </div>
  );
}

function EyeTimeline({ eye, rows }: { eye: string; rows: Row[] }) {
  const measured = rows.filter((r) => r.severity !== "retake" && r.encroachment_mm != null);
  const first = measured[0];
  const latest = measured[measured.length - 1];
  const spanDays = first && latest && latest !== first ? (+new Date(latest.created_at) - +new Date(first.created_at)) / DAY : 0;
  const total = first && latest && latest !== first ? latest.encroachment_mm! - first.encroachment_mm! : null;
  const perYear = total != null && spanDays >= 30 ? (total / spanDays) * 365 : null;

  return (
    <section className="min-w-0">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          {eye === "unknown" ? "Eye not recorded" : `${eye} eye`} · {rows.length} visit{rows.length === 1 ? "" : "s"}
        </h3>
        {total != null && (
          <p className={cn("text-xs font-medium", total > 0.25 ? "text-destructive" : "text-muted-foreground")}>
            {total > 0 ? "+" : ""}{total.toFixed(1)} mm overall{perYear != null ? ` (${perYear > 0 ? "+" : ""}${perYear.toFixed(1)} mm/yr)` : ""}
          </p>
        )}
      </div>

      {measured.length >= 2 && <TrendChart rows={measured} />}

      <ol className="relative ml-2 border-l border-border">
        {[...rows].reverse().map((r) => (
          <li key={r.id} className="relative pl-5">
            <span className={cn("absolute -left-[5px] top-4 size-2.5 rounded-full ring-2 ring-card", SEVERITY_META[r.severity].dot)} />
            <Link href={`/asha/screenings/${r.id}`} className="flex items-center gap-3 rounded-lg py-2.5 hover:bg-muted/50">
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">{formatWhen(r.created_at)}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {r.severity === "retake" ? "Photo not usable — retake" : r.grade ? `Grade ${r.grade}` : "No growth"}
                  {r.encroachment_mm ? ` · ${r.encroachment_mm} mm` : ""}
                  {r.change_mm != null && (
                    <span className={cn(r.change_mm >= 0.5 ? "text-destructive" : "")}>
                      {` · ${r.change_mm > 0 ? "+" : ""}${r.change_mm.toFixed(1)} mm in ${r.days_since} d`}
                    </span>
                  )}
                  {r.referred_to ? ` · referred to ${r.referred_to} (${r.referral_status?.replace("_", " ")})` : ""}
                </p>
              </div>
              <SeverityBadge severity={r.severity} short />
              <ChevronRight className="size-4 text-muted-foreground" />
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}

// Encroachment (mm) over time, with the 2.5 mm referable line.
function TrendChart({ rows }: { rows: Row[] }) {
  const W = 320, H = 110, P = { l: 30, r: 10, t: 10, b: 20 };
  const t0 = +new Date(rows[0].created_at);
  const t1 = Math.max(t0 + DAY, +new Date(rows[rows.length - 1].created_at));
  const maxMm = Math.max(3.5, ...rows.map((r) => r.encroachment_mm!)) * 1.1;
  const x = (t: number) => P.l + ((t - t0) / (t1 - t0)) * (W - P.l - P.r);
  const y = (mm: number) => H - P.b - (mm / maxMm) * (H - P.t - P.b);
  const pts = rows.map((r) => [x(+new Date(r.created_at)), y(r.encroachment_mm!)] as const);
  const fmt = (t: number) => new Date(t).toLocaleDateString(undefined, { month: "short", year: "2-digit" });

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="mb-3 w-full text-muted-foreground" role="img"
      aria-label={`Growth from ${rows[0].encroachment_mm} mm to ${rows[rows.length - 1].encroachment_mm} mm`}>
      <line x1={P.l} x2={W - P.r} y1={y(2.5)} y2={y(2.5)} stroke="currentColor" strokeDasharray="3 3" strokeOpacity={0.5} />
      <text x={W - P.r} y={y(2.5) - 3} textAnchor="end" fontSize={9} fill="currentColor">2.5 mm referable</text>
      <line x1={P.l} x2={W - P.r} y1={H - P.b} y2={H - P.b} stroke="currentColor" strokeOpacity={0.3} />
      {[0, 2.5].map((v) => (
        <text key={v} x={P.l - 4} y={y(v) + 3} textAnchor="end" fontSize={9} fill="currentColor">{v}</text>
      ))}
      <text x={P.l} y={H - 5} fontSize={9} fill="currentColor">{fmt(t0)}</text>
      <text x={W - P.r} y={H - 5} textAnchor="end" fontSize={9} fill="currentColor">{fmt(t1)}</text>
      <polyline points={pts.map((p) => p.join(",")).join(" ")} fill="none" stroke="var(--primary)" strokeWidth={2} />
      {pts.map(([px, py], i) => (
        <circle key={rows[i].id} cx={px} cy={py} r={3.5} fill="var(--primary)">
          <title>{`${formatWhen(rows[i].created_at)}: ${rows[i].encroachment_mm} mm`}</title>
        </circle>
      ))}
    </svg>
  );
}
