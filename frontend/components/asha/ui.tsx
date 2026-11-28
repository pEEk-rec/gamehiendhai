"use client";

import { AlertTriangle, CheckCircle2, Info, MapPin, Phone } from "lucide-react";
import { cn } from "@/lib/utils";
import type { EyeDoctor, Screening, Severity } from "@/services/asha-api";

export const inputClass =
  "w-full rounded-lg border border-border bg-background px-3 py-2.5 text-sm placeholder-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary aria-invalid:border-destructive";

export const SEVERITY_META: Record<Severity, { label: string; className: string; dot: string }> = {
  high: { label: "High - urgent referral", className: "bg-destructive/10 text-destructive border-destructive/30", dot: "bg-destructive" },
  moderate: { label: "Moderate - refer soon", className: "bg-warning/10 text-warning border-warning/30", dot: "bg-warning" },
  low: { label: "Low - early stage", className: "bg-success/10 text-success border-success/30", dot: "bg-success" },
  none: { label: "No pterygium seen", className: "bg-muted text-muted-foreground border-border", dot: "bg-muted-foreground" },
  retake: { label: "Retake photo", className: "bg-muted text-foreground border-border", dot: "bg-foreground" },
};

export function SeverityBadge({ severity, short = false }: { severity: Severity; short?: boolean }) {
  const m = SEVERITY_META[severity];
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium", m.className)}>
      <span className={cn("size-1.5 rounded-full", m.dot)} />
      {short ? severity.charAt(0).toUpperCase() + severity.slice(1) : m.label}
    </span>
  );
}

export function formatWhen(value: string | null | undefined) {
  if (!value) return "-";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function Card({ title, children, action, className }: { title?: string; children: React.ReactNode; action?: React.ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-xl border border-border bg-card", className)}>
      {title && (
        <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
          <h2 className="text-sm font-semibold">{title}</h2>
          {action}
        </div>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function ErrorBanner({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div role="alert" className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
      <AlertTriangle className="mt-0.5 size-4 shrink-0" />
      <span>{message}</span>
    </div>
  );
}

function Meter({ value, max = 1, className }: { value: number; max?: number; className?: string }) {
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
      <div className={cn("h-full rounded-full", className)} style={{ width: `${Math.min(100, (value / max) * 100)}%` }} />
    </div>
  );
}

/** The extent grading picture: limbus -> pupil, with the lesion apex marked. */
export function ExtentScale({ fraction, grade }: { fraction: number | null; grade: number | null }) {
  const f = Math.max(0, Math.min(1, fraction ?? 0));
  return (
    <div className="space-y-1">
      <div className="relative h-6 rounded-full bg-gradient-to-r from-success/25 via-warning/25 to-destructive/30">
        <div className="absolute inset-y-0 left-1/2 w-px bg-border" />
        <div className="absolute -top-1 h-8 w-1 rounded bg-foreground" style={{ left: `calc(${f * 100}% - 2px)` }} />
      </div>
      <div className="flex justify-between text-[11px] text-muted-foreground">
        <span>Limbus (edge of cornea)</span>
        <span>Halfway</span>
        <span>Pupil</span>
      </div>
      {grade !== null && <p className="text-xs text-muted-foreground">Grade {grade}: {GRADE_TEXT[grade] ?? ""}</p>}
    </div>
  );
}

export const GRADE_TEXT: Record<number, string> = {
  0: "no growth on the cornea",
  1: "growth in the outer half of the cornea",
  2: "growth past halfway to the pupil",
  3: "growth reaches the pupil - can block vision",
};

export function DoctorCard({ doctor, action }: { doctor: EyeDoctor; action?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-border bg-background p-3">
      <div className="min-w-0">
        <p className="text-sm font-medium">{doctor.name}</p>
        <p className="text-xs text-muted-foreground">{doctor.clinic_name} &middot; {doctor.address}</p>
        <p className="mt-1 flex flex-wrap gap-3 text-xs text-muted-foreground">
          {doctor.distance_km !== null && <span className="inline-flex items-center gap-1"><MapPin className="size-3" />{doctor.distance_km} km</span>}
          {doctor.contact_phone && <a href={`tel:${doctor.contact_phone}`} className="inline-flex items-center gap-1 underline"><Phone className="size-3" />{doctor.contact_phone}</a>}
        </p>
      </div>
      {action}
    </div>
  );
}

/** Full screening report, shared by the ASHA portal and the doctor's referral inbox. */
export function ScreeningReport({ s, footer }: { s: Screening; footer?: React.ReactNode }) {
  const img = s.images || { photo: null, segmentation: null, heatmap: null };
  const ir = s.image_result || ({} as Screening["image_result"]);
  const grading = ir.grading;
  const risk = s.risk_result;
  const maxContribution = Math.max(0.01, ...(risk?.contributions || []).map((c) => Math.abs(c.contribution)));

  return (
    <div className="space-y-4">
      <div className={cn("rounded-xl border p-4", SEVERITY_META[s.severity].className)}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-lg font-semibold">{SEVERITY_META[s.severity].label}</p>
          <span className="text-xs">{formatWhen(s.created_at)}</span>
        </div>
        <p className="mt-1 text-sm text-foreground">{s.recommendation}</p>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Person" className="lg:col-span-1">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
            <dt className="text-muted-foreground">Name</dt><dd>{s.person_name}</dd>
            <dt className="text-muted-foreground">Age / sex</dt><dd>{s.age ?? "-"} / {s.sex || "-"}</dd>
            <dt className="text-muted-foreground">Village</dt><dd>{s.village || "-"}</dd>
            <dt className="text-muted-foreground">Phone</dt><dd>{s.person_phone || "-"}</dd>
            <dt className="text-muted-foreground">Work</dt><dd>{s.occupation || "-"}</dd>
            <dt className="text-muted-foreground">Eye</dt><dd className="capitalize">{s.eye}</dd>
            <dt className="text-muted-foreground">ASHA</dt><dd>{s.worker_name}</dd>
          </dl>
        </Card>

        <Card title="Findings" className="lg:col-span-2">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <p className="text-xs text-muted-foreground">Looks like pterygium (image model)</p>
              {s.pterygium_probability !== null ? (
                <>
                  <p className="text-2xl font-semibold tabular-nums">{Math.round(s.pterygium_probability * 100)}%</p>
                  <Meter value={s.pterygium_probability} className={s.pterygium_probability >= (ir.threshold ?? 0.5) ? "bg-destructive" : "bg-success"} />
                  <p className="text-[11px] text-muted-foreground">Flagged at {Math.round((ir.threshold ?? 0.5) * 100)}% or more</p>
                </>
              ) : (
                <p className="text-sm text-muted-foreground">Image model not available - ASHA visual check used.</p>
              )}
            </div>
            <div className="space-y-1">
              <p className="text-xs text-muted-foreground">Growth onto the cornea</p>
              <p className="text-2xl font-semibold tabular-nums">{s.encroachment_mm !== null ? `${s.encroachment_mm} mm` : "-"}</p>
              <p className="text-[11px] text-muted-foreground">Referable above 2.5 mm (SEED study)</p>
            </div>
            <div className="sm:col-span-2">
              <ExtentScale fraction={grading?.fraction_to_pupil ?? (s.grade ? [0, 0.25, 0.7, 1][s.grade] : 0)} grade={s.grade} />
              {ir.asha_grade !== null && ir.asha_grade !== undefined && (
                <p className="mt-1 text-xs text-muted-foreground">ASHA visual grade: {ir.asha_grade} &middot; Model grade: {ir.model_grade ?? "-"}</p>
              )}
            </div>
          </div>
        </Card>
      </div>

      {(img.photo || img.segmentation || img.heatmap) && (
        <Card title="Photos">
          <div className="grid gap-3 sm:grid-cols-3">
            {[
              [img.photo, "Original photo"],
              [img.segmentation, "Cornea (green), pupil (blue), growth (red), tip of growth (yellow)"],
              [img.heatmap, "Where the model looked (red = most important)"],
            ].map(([src, cap]) =>
              src ? (
                <figure key={cap} className="space-y-1">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={src} alt={cap ?? ""} className="w-full rounded-lg border border-border" />
                  <figcaption className="text-[11px] text-muted-foreground">{cap}</figcaption>
                </figure>
              ) : null,
            )}
          </div>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Why this result">
          <ul className="space-y-2">
            {s.explanation.map((x, i) => (
              <li key={i} className="flex gap-2 text-sm">
                <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", x.effect === "raises" ? "bg-destructive" : x.effect === "lowers" ? "bg-success" : "bg-muted-foreground")} />
                <span>
                  <span className="font-medium">{x.factor}</span>
                  {x.detail && <span className="text-muted-foreground"> - {x.detail}</span>}
                  <span className="ml-1 rounded bg-muted px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-muted-foreground">{x.source}</span>
                </span>
              </li>
            ))}
          </ul>
        </Card>

        <Card title="Risk & progression">
          {risk?.available ? (
            <div className="space-y-3">
              <p className="text-sm">
                Questionnaire risk: <b className="capitalize">{risk.band}</b> ({risk.relative_risk}x the average adult in rural India,{" "}
                {Math.round(risk.probability * 100)}% vs {Math.round(risk.baseline * 100)}%)
              </p>
              <div className="space-y-1.5">
                {risk.contributions.slice(0, 7).map((c) => (
                  <div key={c.feature} className="grid grid-cols-[1fr_120px] items-center gap-2 text-xs">
                    <span className="truncate">{c.label}</span>
                    <div className="relative h-2 rounded bg-muted">
                      <div className="absolute inset-y-0 left-1/2 w-px bg-border" />
                      <div
                        className={cn("absolute inset-y-0 rounded", c.contribution > 0 ? "left-1/2 bg-destructive/70" : "right-1/2 bg-success/70")}
                        style={{ width: `${(Math.abs(c.contribution) / maxContribution) * 50}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
              {risk.imputed.length > 0 && <p className="text-[11px] text-muted-foreground">Not answered (population average used): {risk.imputed.join(", ")}</p>}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">Risk model not available.</p>
          )}
          <div className="mt-4 border-t border-border pt-3">
            <p className="text-sm">Likelihood of progression: <b className="capitalize">{s.progression.level}</b> ({s.progression.score}/100)</p>
            <ul className="mt-1 list-disc pl-5 text-xs text-muted-foreground">
              {s.progression.points.map((p) => <li key={p.factor}>{p.factor} (+{p.points})</li>)}
            </ul>
            {s.progression.growth && (
              <p className="mt-1 text-xs">Change since last screening: {s.progression.growth.change_mm > 0 ? "+" : ""}{s.progression.growth.change_mm} mm in {s.progression.growth.days} days</p>
            )}
          </div>
        </Card>
      </div>

      {s.history.length > 1 && (
        <Card title="Screening history (same person, same eye)">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-muted-foreground"><tr><th className="py-1">Date</th><th>Grade</th><th>mm</th><th>Severity</th></tr></thead>
            <tbody>
              {s.history.map((h) => (
                <tr key={h.id} className={cn("border-t border-border", h.id === s.id && "font-medium")}>
                  <td className="py-1.5">{formatWhen(h.created_at)}</td><td>{h.grade ?? "-"}</td><td>{h.encroachment_mm ?? "-"}</td><td><SeverityBadge severity={h.severity} short /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <Card title="Data quality">
        {s.quality.issues.length === 0 ? (
          <p className="flex items-center gap-2 text-sm text-success"><CheckCircle2 className="size-4" />All photo and questionnaire checks passed.</p>
        ) : (
          <ul className="space-y-1">
            {s.quality.issues.map((i, k) => (
              <li key={k} className={cn("flex items-start gap-2 text-sm", i.level === "fail" ? "text-destructive" : "text-warning")}>
                <AlertTriangle className="mt-0.5 size-4 shrink-0" />{i.message}
              </li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-[11px] text-muted-foreground">
          Photo: {s.quality.width}x{s.quality.height}px, brightness {s.quality.brightness}, sharpness {s.quality.sharpness}
        </p>
      </Card>

      {footer}

      <p className="flex items-start gap-2 text-[11px] text-muted-foreground">
        <Info className="mt-0.5 size-3.5 shrink-0" />
        Decision support for community screening - not a diagnosis. Image models were trained on public slit-lamp datasets and need validation on local
        phone photos; the risk model was trained on ICMR-EYE SEE data (rural India, age 40+). An ophthalmologist makes the final assessment.
      </p>
    </div>
  );
}
