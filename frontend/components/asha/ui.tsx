"use client";

import { AlertTriangle, Info, MapPin, Phone } from "lucide-react";
import { cn } from "@/lib/utils";
import type { EyeDoctor, Screening, Severity } from "@/services/asha-api";
import { EyeMarkers, GuidanceCard, ScreeningDecision } from "@/components/asha/result";
import { GradingCard } from "@/components/asha/grading-card";
import { ReportDetails } from "@/components/asha/report-details";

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

/** Full screening report, shared by the ASHA portal and the doctor's referral inbox.
 *  Order: verdict and key numbers, photo and grade side by side, what to do,
 *  the referral (footer), then supporting detail behind tabs. The v3 AI decision (tier, LimbusScan) sits under the verdict;
 *  doctor feedback buttons appear only where a doctor reads the report. */
export function ScreeningReport({ s, footer, doctorFeedback = false }: { s: Screening; footer?: React.ReactNode; doctorFeedback?: boolean }) {
  const ir = s.image_result || ({} as Screening["image_result"]);
  const p = s.pterygium_probability;
  const ref = s.referrals?.[s.referrals.length - 1];
  const retake = s.severity === "retake";
  const grade = s.grade ?? 0;

  return (
    <div className="space-y-4">
      <section className={cn("rounded-xl border p-4 sm:p-5", SEVERITY_META[s.severity].className)}>
        <p className="text-xl font-semibold">{SEVERITY_META[s.severity].label}</p>
        <p className="mt-1 text-sm text-foreground">{s.recommendation}</p>
        <dl className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
          <KeyFact label="Grade" value={retake ? "-" : grade ? `Grade ${grade}` : "No growth"} />
          <KeyFact label="Growth onto cornea" value={s.encroachment_mm != null && grade ? `${s.encroachment_mm.toFixed(1)} mm` : retake ? "-" : grade ? "not measured" : "0 mm"} />
          <KeyFact
            label="Looks like pterygium"
            value={p != null ? `${Math.round(p * 100)}%` : "-"}
            note={p != null ? (p >= (ir.threshold ?? 0.5) ? "flagged by the photo model" : "below the flag level") : "photo model not used"}
          />
          {ref ? (
            <KeyFact label="Referred to" value={ref.doctor_name} note={`${ref.status.replace("_", " ")} \u00b7 ${ref.urgency}`} />
          ) : (
            <KeyFact label="Next check" value={s.guidance?.follow_up || "-"} />
          )}
        </dl>
      </section>

      <ScreeningDecision s={s} feedback={doctorFeedback} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Eye photo with AI markers">
          {s.images?.photo ? <EyeMarkers s={s} /> : <p className="text-sm text-muted-foreground">No photo stored.</p>}
        </Card>
        <GradingCard s={s} compact />
      </div>

      {s.guidance && <GuidanceCard g={s.guidance} />}

      {footer}

      <ReportDetails s={s} />

      <p className="flex items-start gap-2 text-[11px] text-muted-foreground">
        <Info className="mt-0.5 size-3.5 shrink-0" />
        Decision support for community screening - not a diagnosis. Image models were trained on public slit-lamp datasets and need validation on local
        phone photos; the risk model was trained on ICMR-EYE SEE data (rural India, age 40+). An ophthalmologist makes the final assessment.
      </p>
    </div>
  );
}

function KeyFact({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="min-w-0 rounded-lg bg-background/70 px-3 py-2">
      <dt className="text-[11px] text-muted-foreground">{label}</dt>
      <dd className="truncate text-base font-semibold tabular-nums">{value}</dd>
      {note && <dd className="truncate text-[11px] text-muted-foreground first-letter:uppercase">{note}</dd>}
    </div>
  );
}
