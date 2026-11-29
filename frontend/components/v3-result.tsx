"use client";

// Rendering of the v3 decision layer, shared by the public demo page and the ASHA / doctor result screens.
// All wording (tier_label, reasons, next_visit, deployment_notice, trust.reasons, legend) comes from the API;
// colour is chosen by the `tier` enum only (docs/FRONTEND_LIVE_DEMO.md, section 0).

import { useEffect, useState } from "react";
import { AlertTriangle, Camera, Check, Info, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { getShadowStats, sendDoctorFeedback, type DoctorLabel, type LimbusScan, type ShadowStats, type V3Decision } from "@/services/v3";

const TIER_TONE: Record<string, string> = {
  refer: "border-destructive/40 bg-destructive/10 text-destructive",
  doctor_review: "border-warning/40 bg-warning/10 text-warning",
  monitor: "border-yellow-500/40 bg-yellow-500/10 text-yellow-700 dark:text-yellow-400",
  monitor_3m: "border-yellow-500/40 bg-yellow-500/10 text-yellow-700 dark:text-yellow-400",
  rescreen_12m: "border-success/40 bg-success/10 text-success",
  routine: "border-success/40 bg-success/10 text-success",
  retake: "border-border bg-muted text-muted-foreground",
};

export function TierBadge({ tier, label, className }: { tier: string; label: string; className?: string }) {
  return (
    <span className={cn("inline-flex items-center rounded-full border px-3 py-1 text-sm font-semibold", TIER_TONE[tier] ?? TIER_TONE.retake, className)}>
      {label}
    </span>
  );
}

export function DeploymentNotice({ text }: { text?: string | null }) {
  if (!text) return null;
  return (
    <p role="note" className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/5 px-3 py-2 text-xs text-foreground">
      <Info className="mt-0.5 size-3.5 shrink-0 text-warning" />
      {text}
    </p>
  );
}

/** Tier badge, next visit, reasons and the one mm value. */
export function V3Summary({ v }: { v: V3Decision }) {
  const grade = v.grading?.grade;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <TierBadge tier={v.tier} label={v.tier_label} />
        {v.next_visit && <span className="text-sm text-muted-foreground">Next visit: <b className="text-foreground">{v.next_visit}</b></span>}
      </div>
      {v.reasons.length > 0 && (
        <ul className="list-disc space-y-1 pl-5 text-sm">{v.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
      )}
      {(v.mm != null || grade != null || v.phone_ai) && (
        <div className="flex flex-wrap gap-2 text-xs">
          {v.mm != null && (
            <Chip>
              {v.mm.toFixed(1)} mm onto cornea
              {v.mm_borderline && <span className="ml-1.5 rounded bg-warning/15 px-1 text-warning">borderline</span>}
            </Chip>
          )}
          {grade != null && <Chip>Grade {grade}</Chip>}
          {v.phone_ai && <Chip>Phone AI flag: {v.phone_ai.flag.replace("_", " ")}</Chip>}
        </div>
      )}
    </div>
  );
}

function Chip({ children }: { children: React.ReactNode }) {
  return <span className="inline-flex items-center rounded-full border border-border bg-background px-2.5 py-1 tabular-nums">{children}</span>;
}

const clock = (c: number) => `${Math.round(c) % 12 || 12} o'clock`;

/** LimbusScan: clock-face overlay, unwrapped limbus strip, relative depth profile, and where / how wide chips. */
export function LimbusScanPanel({ ls }: { ls: LimbusScan }) {
  const profile = ls.profile_relative_every_10deg;
  const hasChart = !!profile && profile.length === 36;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2 text-xs">
        {ls.clock_position != null && <Chip>{clock(ls.clock_position)}</Chip>}
        {ls.side && <Chip>{ls.side}</Chip>}
        {ls.angular_extent_deg != null && <Chip>{ls.angular_extent_deg}&deg; wide</Chip>}
      </div>
      <div className={cn("grid gap-4", ls.overlay_png && hasChart && "sm:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]")}>
        {ls.overlay_png && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={ls.overlay_png} alt="LimbusScan: clock face on the eye" className="w-full rounded-lg border border-border" />
        )}
        {hasChart && <DepthChart profile={profile!} />}
      </div>
      {ls.strip_png && (
        <figure className="space-y-1">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={ls.strip_png} alt="Unwrapped limbus strip" className="w-full rounded-lg border border-border" />
          {ls.legend && <figcaption className="text-[11px] text-muted-foreground">{ls.legend}</figcaption>}
        </figure>
      )}
    </div>
  );
}

/** Polar (clock-face) plot of the 36 relative depth values, 12 o'clock first, clockwise. Shape only, no mm. */
function DepthChart({ profile }: { profile: number[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const C = 100, R = 78;
  const pt = (i: number, v: number) => {
    const a = (i * 10 * Math.PI) / 180;
    return [C + R * v * Math.sin(a), C - R * v * Math.cos(a)] as const;
  };
  const path = profile.map((v, i) => pt(i, Math.max(0, Math.min(1, v))).join(",")).join(" ");
  return (
    <figure className="space-y-1">
      <svg viewBox="0 0 200 200" className="mx-auto w-full max-w-[260px]" role="img" aria-label="Relative depth of the growth around the limbus">
        {[0.5, 1].map((f) => <circle key={f} cx={C} cy={C} r={R * f} fill="none" className="stroke-border" strokeWidth={1} />)}
        {[0, 3, 6, 9].map((h) => {
          const [x, y] = pt(h * 3, 1.15);
          return <text key={h} x={x} y={y} textAnchor="middle" dominantBaseline="middle" className="fill-muted-foreground text-[9px]">{h || 12}</text>;
        })}
        <polygon points={path} className="fill-primary/20 stroke-primary" strokeWidth={2} strokeLinejoin="round" />
        {profile.map((v, i) => {
          const [x, y] = pt(i, Math.max(0, Math.min(1, v)));
          return (
            <g key={i} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <circle cx={x} cy={y} r={9} fill="transparent" />
              {hover === i && <circle cx={x} cy={y} r={4} className="fill-primary stroke-card" strokeWidth={2} />}
            </g>
          );
        })}
      </svg>
      <figcaption className="text-center text-[11px] text-muted-foreground">
        {hover != null
          ? `${clock(hover / 3)} (${hover * 10}°): relative depth ${profile[hover].toFixed(2)}`
          : "Relative depth around the limbus (shape and extent, not mm)"}
      </figcaption>
    </figure>
  );
}

/** Shown instead of the result when the trust gate refused the photo. */
export function RetakeCard({ v, onRetake }: { v: Pick<V3Decision, "tier_label" | "next_visit" | "trust" | "quality">; onRetake?: () => void }) {
  const reasons = [...new Set([...(v.trust?.reasons ?? []), ...(v.quality?.issues ?? []).map((i) => i.message)])];
  return (
    <section className="rounded-xl border border-border bg-muted/50 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <TierBadge tier="retake" label={v.tier_label} />
        {v.next_visit && <span className="text-sm text-muted-foreground">{v.next_visit}</span>}
      </div>
      <ul className="mt-3 space-y-1.5 text-sm">
        {reasons.map((r) => <li key={r} className="flex gap-2"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" />{r}</li>)}
      </ul>
      {onRetake && (
        <button type="button" onClick={onRetake} className="mt-4 inline-flex items-center gap-2 rounded-lg border border-border bg-background px-3 py-2 text-sm">
          <Camera className="size-4" /> Retake photo
        </button>
      )}
    </section>
  );
}

const LABELS: [DoctorLabel, string][] = [["pterygium", "Pterygium"], ["not_pterygium", "Not pterygium"], ["unsure", "Unsure"]];

/** The doctor's label for a logged phone case, sent back with its case_id; the agreement counter updates after. */
export function DoctorFeedback({ caseId, onSent }: { caseId: string; onSent?: () => void }) {
  const [sent, setSent] = useState<DoctorLabel | null>(null);
  const [busy, setBusy] = useState<DoctorLabel | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  const send = async (label: DoctorLabel) => {
    setBusy(label);
    setError(null);
    try {
      await sendDoctorFeedback(caseId, label);
      setSent(label);
      setTick((t) => t + 1);
      onSent?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-2 print:hidden">
      <p className="text-xs font-medium text-muted-foreground">Doctor&apos;s label for this case</p>
      <div className="flex flex-wrap gap-2">
        {LABELS.map(([k, t]) => (
          <button key={k} type="button" onClick={() => send(k)} disabled={!!busy} aria-pressed={sent === k}
            className={cn("inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs disabled:opacity-60",
              sent === k ? "border-primary bg-primary text-primary-foreground" : "border-border bg-background")}>
            {busy === k ? <Loader2 className="size-3.5 animate-spin" /> : sent === k && <Check className="size-3.5" />}
            {t}
          </button>
        ))}
      </div>
      {error && <p className="text-xs text-destructive">{error}</p>}
      <ShadowCounter refresh={tick} compact />
    </div>
  );
}

const pct = (x: number | null | undefined) => (x == null ? "-" : `${Math.round(x * 100)}%`);

/** Live "agreement so far" between the phone AI and doctor labels, polled from /api/demo/shadow-stats. */
export function ShadowCounter({ refresh = 0, compact = false, pollMs = 5000 }: { refresh?: number; compact?: boolean; pollMs?: number }) {
  const [s, setS] = useState<ShadowStats | null>(null);
  useEffect(() => {
    const ctrl = new AbortController();
    const load = () => getShadowStats(ctrl.signal).then(setS).catch(() => undefined);
    load();
    const id = setInterval(load, pollMs);
    return () => { ctrl.abort(); clearInterval(id); };
  }, [refresh, pollMs]);
  if (!s) return null;
  const a = s.agreement.overall_agreement;
  const value = a?.value != null ? `${pct(a.value)} (95% CI ${pct(a.low)}-${pct(a.high)})` : "not enough labelled cases yet";

  if (compact) {
    return <p className="text-[11px] text-muted-foreground">AI-doctor agreement so far: {value} &middot; {s.n_with_doctor_label} labelled of {s.n_cases_logged}</p>;
  }
  return (
    <section className="space-y-2">
      <div className="flex items-baseline gap-3">
        <p className="text-3xl font-semibold tabular-nums">{a?.value != null ? pct(a.value) : "-"}</p>
        <p className="text-xs text-muted-foreground">agreement so far{a?.value != null && ` (95% CI ${pct(a.low)}-${pct(a.high)})`}</p>
      </div>
      <p className="text-xs text-muted-foreground">
        {a?.value == null && "Not enough labelled cases yet. "}
        {s.n_with_doctor_label} doctor-labelled of {s.n_cases_logged} logged phone cases
      </p>
      {s.promotion_rule && <p className="text-[11px] text-muted-foreground">{s.promotion_rule}</p>}
    </section>
  );
}

/** The whole v3 block for a screening: notice, retake card or result, LimbusScan, doctor feedback. */
export function V3Result({ v, feedback = true }: { v: V3Decision; feedback?: boolean }) {
  const retake = v.tier === "retake" || v.retake || v.trust?.passed === false;
  return (
    <div className="space-y-4">
      <DeploymentNotice text={v.deployment_notice} />
      {retake ? <RetakeCard v={v} /> : <V3Summary v={v} />}
      {!retake && v.limbus_scan && <LimbusScanPanel ls={v.limbus_scan} />}
      {feedback && v.case_id && <DoctorFeedback caseId={v.case_id} />}
      <BackendScores r={v} />
    </div>
  );
}

// Raw numbers each model returned for this photo, as the backend sent them, with the resN file they were saved to.
type Raw = Record<string, unknown>;
const num = (x: unknown, d = 3) => (typeof x === "number" ? String(Number(x.toFixed(d))) : x == null ? "-" : String(x));

export function BackendScores({ r }: { r: Raw }) {
  const g = (r.grading ?? {}) as Raw;
  const ls = (r.limbus_scan ?? {}) as Raw;
  const phone = (r.phone_ai ?? null) as Raw | null;
  const det = (r.eye_detection ?? null) as Raw | null;
  const trust = (r.trust ?? null) as Raw | null;
  const probs = (r.probabilities ?? {}) as Record<string, number>;
  const rows: [string, string, string][] = [
    ["Classifier", "Pterygium probability", num(r.pterygium_probability)],
    ["Classifier", "Calibrated probability", num(r.p_calibrated)],
    ["Classifier", "Flag threshold", num(r.flag_threshold)],
    ...Object.entries(probs).map(([k, p]) => ["Classifier", `Class: ${k}`, num(p)] as [string, string, string]),
    ["Segmenter", "Grade", num(g.grade)],
    ["Segmenter", "Growth onto cornea (mm)", num(g.encroachment_mm, 2)],
    ["Segmenter", "Fraction to pupil", num(g.fraction_to_pupil)],
    ["LimbusScan", "Clock position", num(ls.clock_position, 1)],
    ["LimbusScan", "Angular extent (deg)", num(ls.angular_extent_deg, 0)],
    ["Phone detector", "Score", phone ? `${num(phone.score)} (${String(phone.flag)})` : "-"],
    ["Eye detector", "Eye score", det ? num(det.eye_score) : "-"],
    ["Trust gate", "Passed", trust ? String(trust.passed) : "-"],
    ["Decision", "Tier", `${num(r.tier)} (${num(r.deployment_mode)})`],
  ];
  const shown = rows.filter(([, , val]) => val !== "-");
  const file = typeof r.result_file === "string" ? r.result_file : null;
  return (
    <details className="rounded-lg border border-border bg-background p-3 text-xs">
      <summary className="cursor-pointer font-medium">
        Backend result{file ? ` - saved as ${file}.json` : ""}
      </summary>
      <table className="mt-2 w-full">
        <tbody>
          {shown.map(([model, label, val]) => (
            <tr key={model + label} className="border-t border-border">
              <td className="py-1 pr-2 text-muted-foreground">{model}</td>
              <td className="py-1 pr-2">{label}</td>
              <td className="py-1 text-right font-mono tabular-nums">{val}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <details className="mt-2">
        <summary className="cursor-pointer text-muted-foreground">Full JSON</summary>
        <pre className="mt-1 max-h-80 overflow-auto rounded bg-muted p-2 text-[11px]">
          {JSON.stringify(r, (k, val) => (k.endsWith("_png") || k === "images" || (typeof val === "string" && val.startsWith("data:")) ? undefined : val), 2)}
        </pre>
      </details>
    </details>
  );
}
