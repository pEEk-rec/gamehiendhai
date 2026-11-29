"use client";

import { useState } from "react";
import { AlertTriangle, CalendarClock, CheckCircle2, Circle, CircleDashed, Info, ShieldAlert, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Guidance, PipelineStep, Screening } from "@/services/asha-api";
import { recallV3, type V3Decision } from "@/services/v3";
import { V3Result } from "@/components/v3-result";

type LayerKey = "cornea" | "pupil" | "lesion" | "apex" | "attention";

const LAYERS: { key: LayerKey; label: string; swatch: string }[] = [
  { key: "cornea", label: "Cornea edge (limbus)", swatch: "border-2 border-[#22c55e]" },
  { key: "pupil", label: "Pupil", swatch: "border-2 border-[#3b82f6]" },
  { key: "lesion", label: "Detected growth", swatch: "bg-[#ef4444]/70" },
  { key: "apex", label: "Growth tip & distance", swatch: "bg-[#facc15]" },
  { key: "attention", label: "Where the AI looked", swatch: "bg-gradient-to-r from-[#fde047] to-[#ef4444]" },
];

/** The eye photo with the AI's findings drawn on top. Coordinates are fractions of the photo. */
export function EyeMarkers({ s }: { s: Screening }) {
  const img = s.images || { photo: null, segmentation: null, heatmap: null };
  const m = s.image_result?.markers || {};
  const available = {
    cornea: !!m.cornea,
    pupil: !!m.pupil,
    lesion: !!img.lesion_layer,
    apex: !!m.apex,
    attention: !!img.attention_layer,
  };
  const [view, setView] = useState<"markers" | "segmentation" | "heatmap">("markers");
  const [on, setOn] = useState<Record<LayerKey, boolean>>({ cornea: true, pupil: true, lesion: true, apex: true, attention: false });
  if (!img.photo) return null;

  const show = (k: LayerKey) => on[k] && available[k];
  const meas = m.measurement;
  // Label the tip on the side facing away from the pupil so it doesn't cover the cornea.
  const tipLabelLeft = m.apex && m.cornea ? m.apex.x < m.cornea.cx : true;

  // Only this screening's own model outputs: a view is offered only when its image exists.
  const views = ([
    ["markers", "AI markers", img.photo],
    ["segmentation", "Segmentation", img.segmentation],
    ["heatmap", "Heatmap", img.heatmap],
  ] as const).filter(([, , src]) => !!src);
  const alt = view === "segmentation" ? img.segmentation : view === "heatmap" ? img.heatmap : null;

  return (
    <div className="space-y-3">
      {views.length > 1 && (
        <div className="inline-flex rounded-lg border border-border bg-muted/40 p-0.5 text-xs print:hidden" role="group" aria-label="Photo view">
          {views.map(([k, label]) => (
            <button key={k} type="button" aria-pressed={view === k} onClick={() => setView(k)}
              className={cn("rounded px-2.5 py-1", view === k ? "bg-background font-medium text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground")}>
              {label}
            </button>
          ))}
        </div>
      )}

      {alt ? (
        <div className="space-y-1">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={alt} alt={view === "segmentation" ? "Segmentation mask" : "Attention heatmap"} className="block w-full rounded-lg border border-border" />
          <p className="text-[11px] text-muted-foreground">
            {view === "segmentation" ? "Model mask: green cornea, red growth, blue pupil." : "Where the photo model looked: warmer areas mattered more."}
          </p>
        </div>
      ) : (
        <>
          <div className="relative overflow-hidden rounded-lg border border-border bg-black/5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={img.photo} alt="Eye photo" className="block w-full" />
            {show("attention") && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={img.attention_layer!} alt="" className="pointer-events-none absolute inset-0 h-full w-full mix-blend-multiply" />
            )}
            {show("lesion") && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={img.lesion_layer!} alt="" className="pointer-events-none absolute inset-0 h-full w-full [image-rendering:auto]" />
            )}
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
              {show("cornea") && m.cornea && (
                <ellipse cx={m.cornea.cx * 100} cy={m.cornea.cy * 100} rx={m.cornea.rx * 100} ry={m.cornea.ry * 100}
                  fill="none" stroke="#22c55e" strokeWidth={2.5} strokeDasharray="6 4" vectorEffect="non-scaling-stroke" />
              )}
              {show("pupil") && m.pupil && (
                <ellipse cx={m.pupil.cx * 100} cy={m.pupil.cy * 100} rx={m.pupil.rx * 100} ry={m.pupil.ry * 100}
                  fill="none" stroke="#3b82f6" strokeWidth={2.5} vectorEffect="non-scaling-stroke" />
              )}
              {show("lesion") && m.lesion_box && (
                <rect x={m.lesion_box.x0 * 100} y={m.lesion_box.y0 * 100} width={(m.lesion_box.x1 - m.lesion_box.x0) * 100}
                  height={(m.lesion_box.y1 - m.lesion_box.y0) * 100} fill="none" stroke="#ef4444" strokeWidth={1.5}
                  strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
              )}
              {show("apex") && m.apex && m.cornea && (
                <>
                  <line x1={m.apex.x * 100} y1={m.apex.y * 100} x2={m.cornea.cx * 100} y2={m.cornea.cy * 100}
                    stroke="#facc15" strokeWidth={2} strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
                  <circle cx={m.apex.x * 100} cy={m.apex.y * 100} r={0.9} fill="#facc15" stroke="#1f1916" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
                </>
              )}
            </svg>
            {show("apex") && m.apex && meas && (
              <div
                className="absolute -translate-y-1/2 rounded-md bg-[#1f1916]/85 px-2 py-1 text-[11px] font-medium leading-tight text-white shadow"
                style={{ top: `${m.apex.y * 100}%`, ...(tipLabelLeft ? { right: `${(1 - m.apex.x) * 100 + 2}%` } : { left: `${m.apex.x * 100 + 2}%` }) }}
              >
                Tip of growth
                <br />
                {meas.mm != null ? `${meas.mm} mm onto cornea` : ""}
                {meas.grade != null && <span className="text-[#facc15]"> &middot; G{meas.grade}</span>}
              </div>
            )}
            {show("pupil") && m.pupil && (
              <div className="absolute -translate-x-1/2 rounded bg-[#3b82f6]/85 px-1.5 py-0.5 text-[10px] text-white"
                style={{ left: `${m.pupil.cx * 100}%`, top: `${(m.pupil.cy + m.pupil.ry) * 100 + 1.5}%` }}>
                Pupil
              </div>
            )}
            {show("cornea") && m.cornea && (
              <div className="absolute -translate-x-1/2 -translate-y-full rounded bg-[#22c55e]/85 px-1.5 py-0.5 text-[10px] text-white"
                style={{ left: `${m.cornea.cx * 100}%`, top: `${(m.cornea.cy - m.cornea.ry) * 100 - 1}%` }}>
                Cornea edge
              </div>
            )}
          </div>

          <div className="flex flex-wrap gap-2" role="group" aria-label="Marker layers">
            {LAYERS.filter((l) => available[l.key]).map((l) => (
              <button
                key={l.key}
                type="button"
                aria-pressed={on[l.key]}
                onClick={() => setOn((o) => ({ ...o, [l.key]: !o[l.key] }))}
                className={cn("inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs transition-opacity",
                  on[l.key] ? "border-foreground/30 bg-background" : "border-border opacity-50")}
              >
                <span className={cn("inline-block size-3 rounded-full", l.swatch)} />
                {l.label}
              </button>
            ))}
            {!Object.values(available).some(Boolean) && (
              <p className="text-xs text-muted-foreground">No AI markers for this photo (image models were not available or the eye was not found).</p>
            )}
          </div>
        </>
      )}
    </div>
  );
}

/** The screening's v3 block (screening.v3, else the stored image_result.v3), with the LimbusScan images
 *  from this session's create response when the stored copy has none. */
export function screeningV3(s: Screening): V3Decision | null {
  const v = s.v3 ?? s.image_result?.v3 ?? null;
  if (!v) return null;
  const fresh = typeof window !== "undefined" ? recallV3(s.id) : null;
  if (!fresh?.limbus_scan || !v.limbus_scan || v.limbus_scan.overlay_png || v.limbus_scan.strip_png) return v;
  return { ...v, limbus_scan: { ...v.limbus_scan, overlay_png: fresh.limbus_scan.overlay_png, strip_png: fresh.limbus_scan.strip_png } };
}

/** AI decision card for the ASHA / doctor result screen. Nothing when the screening has no v3 block (older or failed). */
export function ScreeningDecision({ s, feedback }: { s: Screening; feedback: boolean }) {
  const v = screeningV3(s);
  if (!v) return null;
  return (
    <section className="rounded-xl border border-border bg-card p-4 sm:p-5">
      <h2 className="mb-3 text-sm font-semibold">AI decision</h2>
      <V3Result v={v} feedback={feedback} />
    </section>
  );
}

const STEP_STYLE: Record<PipelineStep["status"], { icon: typeof CheckCircle2; className: string }> = {
  ok: { icon: CheckCircle2, className: "text-success" },
  found: { icon: AlertTriangle, className: "text-warning" },
  urgent: { icon: ShieldAlert, className: "text-destructive" },
  warn: { icon: AlertTriangle, className: "text-warning" },
  fail: { icon: XCircle, className: "text-destructive" },
  skip: { icon: CircleDashed, className: "text-muted-foreground" },
  pending: { icon: Circle, className: "text-muted-foreground" },
};

export function PipelineSteps({ steps }: { steps: PipelineStep[] }) {
  return (
    <ol className="space-y-0">
      {steps.map((st, i) => {
        const { icon: Icon, className } = STEP_STYLE[st.status] || STEP_STYLE.ok;
        return (
          <li key={st.key} className="relative flex gap-3 pb-3 last:pb-0">
            {i < steps.length - 1 && <span className="absolute left-[9px] top-5 h-full w-px bg-border" aria-hidden />}
            <Icon className={cn("relative z-10 mt-0.5 size-[18px] shrink-0 bg-card", className)} />
            <div className="min-w-0">
              <p className="text-sm font-medium">{st.label}</p>
              <p className="text-xs text-muted-foreground">{st.detail}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

const TONE: Record<Guidance["tone"], string> = {
  urgent: "border-destructive/40 bg-destructive/5",
  warning: "border-warning/40 bg-warning/5",
  info: "border-success/40 bg-success/5",
  good: "border-success/40 bg-success/5",
  neutral: "border-border bg-card",
};

export function GuidanceCard({ g }: { g: Guidance }) {
  return (
    <section className={cn("rounded-xl border p-4 sm:p-5", TONE[g.tone])}>
      <h2 className="text-base font-semibold">{g.headline}</h2>
      <div className="mt-3 grid gap-5 md:grid-cols-2">
        <div>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">What is going on</h3>
          <ul className="space-y-2">
            {g.happening.map((h, i) => (
              <li key={i} className="flex gap-2 text-sm"><Info className="mt-0.5 size-4 shrink-0 text-muted-foreground" />{h}</li>
            ))}
          </ul>
        </div>
        <div>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">What is needed</h3>
          <ol className="space-y-2">
            {g.needed.map((n, i) => (
              <li key={i} className="flex gap-2 text-sm">
                {n.done ? (
                  <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" />
                ) : (
                  <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full border border-foreground/40 text-[10px]">{i + 1}</span>
                )}
                <span className={cn(n.done && "text-muted-foreground")}>
                  {n.action}
                  <span className="mt-0.5 block text-[11px] text-muted-foreground">{n.who} &middot; {n.when}</span>
                </span>
              </li>
            ))}
          </ol>
          {g.follow_up && (
            <p className="mt-3 inline-flex items-center gap-2 rounded-lg bg-background px-3 py-2 text-sm">
              <CalendarClock className="size-4" /> Next follow-up: <b>{g.follow_up}</b>
            </p>
          )}
        </div>
      </div>
      {(g.counselling.length > 0 || g.warning_signs.length > 0) && (
        <details className="group mt-4 border-t border-foreground/10 pt-3">
          <summary className="cursor-pointer list-none text-sm font-medium [&::-webkit-details-marker]:hidden">
            <span className="mr-1 inline-block transition-transform group-open:rotate-90">&#9656;</span>
            What to tell the patient, and when to come back sooner
          </summary>
        <div className="mt-3 grid gap-5 md:grid-cols-2">
          {g.counselling.length > 0 && (
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">Tell the patient</h3>
              <ul className="list-disc space-y-1 pl-5 text-sm">{g.counselling.map((c, i) => <li key={i}>{c}</li>)}</ul>
            </div>
          )}
          {g.warning_signs.length > 0 && (
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-destructive">Come back sooner if</h3>
              <ul className="list-disc space-y-1 pl-5 text-sm">{g.warning_signs.map((w, i) => <li key={i}>{w}</li>)}</ul>
            </div>
          )}
        </div>
        </details>
      )}
    </section>
  );
}

/** Shown while the screening is analysed: steps light up in sequence until the result arrives. */
export const PIPELINE_PREVIEW = [
  "Checking photo quality",
  "Finding the cornea and pupil",
  "Detecting pterygium",
  "Measuring the growth",
  "Scoring risk from the questionnaire",
  "Deciding severity and referral",
];

export function PipelineProgress({ active }: { active: number }) {
  return (
    <ol className="space-y-2.5">
      {PIPELINE_PREVIEW.map((label, i) => (
        <li key={label} className={cn("flex items-center gap-3 text-sm transition-opacity", i > active && "opacity-40")}>
          {i < active ? (
            <CheckCircle2 className="size-5 text-success" />
          ) : i === active ? (
            <span className="size-5 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          ) : (
            <Circle className="size-5 text-muted-foreground" />
          )}
          {label}
        </li>
      ))}
    </ol>
  );
}
