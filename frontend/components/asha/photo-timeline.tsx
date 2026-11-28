"use client";

import Link from "next/link";
import { useState } from "react";
import { ChevronLeft, ChevronRight, ImageOff, Minus, TrendingDown, TrendingUp, X } from "lucide-react";
import type { PatientScreening, Severity } from "@/services/asha-api";
import { SeverityBadge, formatWhen } from "@/components/asha/ui";

// Progress of each eye over time: is the growth getting worse, getting better, or
// steady? Every visit is compared with the one before it, and the eye as a whole is
// judged first visit -> latest visit.
//
// What we compare, most reliable first:
//   1. growth size in mm onto the cornea (when the model could measure it)
//   2. grade (0 none ... 4 reaches the pupil)
//   3. overall severity

type Eye = "right" | "left" | "unknown";
type Direction = "worse" | "better" | "steady";

const EYES: Eye[] = ["right", "left", "unknown"];
const STEADY_MM = 0.2; // smaller changes are within measurement noise
const SEVERITY_RANK: Partial<Record<Severity, number>> = { none: 0, low: 1, moderate: 2, high: 3 };

const isUsable = (s: PatientScreening) => s.severity !== "retake";

function compare(before: PatientScreening, after: PatientScreening): { dir: Direction; why: string } {
  const a = before.encroachment_mm, b = after.encroachment_mm;
  if (a != null && b != null) {
    const d = b - a;
    if (d >= STEADY_MM) return { dir: "worse", why: `growth ${a.toFixed(1)} → ${b.toFixed(1)} mm (+${d.toFixed(1)} mm)` };
    if (d <= -STEADY_MM) return { dir: "better", why: `growth ${a.toFixed(1)} → ${b.toFixed(1)} mm (${d.toFixed(1)} mm)` };
  }
  const ga = before.grade ?? 0, gb = after.grade ?? 0;
  if (gb > ga) return { dir: "worse", why: gb && !ga ? `new growth seen (grade ${gb})` : `grade ${ga} → ${gb}` };
  if (gb < ga) return { dir: "better", why: gb ? `grade ${ga} → ${gb}` : "no growth seen any more" };
  const ra = SEVERITY_RANK[before.severity] ?? 0, rb = SEVERITY_RANK[after.severity] ?? 0;
  if (rb > ra) return { dir: "worse", why: `risk ${before.severity} → ${after.severity}` };
  if (rb < ra) return { dir: "better", why: `risk ${before.severity} → ${after.severity}` };
  if (a != null && b != null) return { dir: "steady", why: `growth about the same (${b.toFixed(1)} mm)` };
  return { dir: "steady", why: gb ? `still grade ${gb}` : "still no growth" };
}

const STYLE: Record<Direction, { label: string; Icon: typeof TrendingUp; tone: string; box: string }> = {
  worse: { label: "Getting worse", Icon: TrendingUp, tone: "text-destructive", box: "border-destructive/40 bg-destructive/5" },
  better: { label: "Getting better", Icon: TrendingDown, tone: "text-success", box: "border-success/40 bg-success/5" },
  steady: { label: "Steady", Icon: Minus, tone: "text-muted-foreground", box: "border-border bg-muted/40" },
};

function monthsBetween(a: string, b: string) {
  const days = Math.abs(new Date(b).getTime() - new Date(a).getTime()) / 86_400_000;
  if (days < 1) return "the same day";
  if (days < 45) return `${Math.round(days)} day${Math.round(days) === 1 ? "" : "s"}`;
  const m = Math.round(days / 30.4);
  return `${m} month${m === 1 ? "" : "s"}`;
}

export function PhotoTimeline({ screenings }: { screenings: PatientScreening[] }) {
  const [showOutline, setShowOutline] = useState(false);
  const byEye = EYES.map((eye) => ({
    eye,
    items: screenings
      .filter((s) => s.eye === eye)
      .sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime()),
  })).filter((g) => g.items.length > 0);

  if (byEye.length === 0) return <p className="text-sm text-muted-foreground">No photos yet. Take a screening to start the timeline.</p>;

  return (
    <div className="space-y-6">
      <label className="flex w-fit cursor-pointer items-center gap-2 text-xs text-muted-foreground">
        <input type="checkbox" checked={showOutline} onChange={(e) => setShowOutline(e.target.checked)} className="accent-primary" />
        Show detected growth on photos (red)
      </label>
      {byEye.map(({ eye, items }) => (
        <EyeProgress key={eye} eye={eye} items={items} showOutline={showOutline} />
      ))}
    </div>
  );
}

function EyeProgress({ eye, items, showOutline }: { eye: Eye; items: PatientScreening[]; showOutline: boolean }) {
  const usable = items.filter(isUsable);
  const first = usable[0];
  const last = usable[usable.length - 1];
  const overall = first && last && first !== last ? compare(first, last) : null;
  const recent = usable.length >= 3 ? compare(usable[usable.length - 2], last) : null;
  const measured = usable.filter((s) => s.encroachment_mm != null);
  const eyeName = eye === "unknown" ? "Eye not recorded" : `${eye[0].toUpperCase()}${eye.slice(1)} eye`;
  const [open, setOpen] = useState<number | null>(null);
  const photoOf = (s: PatientScreening) => (showOutline && s.overlay_thumb) || s.thumb;

  return (
    <section className="space-y-3">
      <ProgressSummary eyeName={eyeName} overall={overall} recent={recent} first={first} last={last} checks={usable.length} />

      {first && last && first !== last && (
        <div className="grid max-w-xl grid-cols-2 gap-3">
          {[{ s: first, label: "First check" }, { s: last, label: "Latest check" }].map(({ s, label }) => (
            <button key={s.id} type="button" onClick={() => setOpen(items.indexOf(s))} className="overflow-hidden rounded-lg border border-border bg-card text-left hover:border-primary">
              <Photo src={photoOf(s)} alt={`${eyeName}, ${label}`} />
              <p className="px-2 py-1.5 text-xs"><b>{label}</b> &middot; {formatWhen(s.created_at)}{s.encroachment_mm != null ? ` · ${s.encroachment_mm.toFixed(1)} mm` : ""}</p>
            </button>
          ))}
        </div>
      )}

      {measured.length >= 2 && <GrowthChart items={measured} />}

      <ol className="flex gap-3 overflow-x-auto pb-2">
        {items.map((s, i) => {
          const prev = isUsable(s) ? items.slice(0, i).reverse().find(isUsable) : undefined;
          const change = prev ? compare(prev, s) : null;
          return (
            <li key={s.id} className="flex shrink-0 items-start gap-3">
              {i > 0 && <span className="mt-20 h-px w-4 bg-border" aria-hidden />}
              <div className="w-56 overflow-hidden rounded-lg border border-border bg-card">
                <button type="button" onClick={() => setOpen(i)} className="block w-full hover:opacity-90" aria-label={`View photo from visit ${i + 1}`}>
                  <Photo src={photoOf(s)} alt={`${eyeName}, ${formatWhen(s.created_at)}`} />
                </button>
                <div className="space-y-1 p-2">
                  <p className="text-xs font-semibold">Visit {i + 1} &middot; {formatWhen(s.created_at)}</p>
                  <SeverityBadge severity={s.severity} short />
                  <p className="text-xs text-muted-foreground">
                    {!isUsable(s) ? "Photo unclear, not compared" : s.grade ? `Grade ${s.grade}` : "No growth"}
                    {s.encroachment_mm != null ? ` · ${s.encroachment_mm.toFixed(1)} mm` : ""}
                  </p>
                  {change ? (
                    <ChangeTag dir={change.dir} why={change.why} />
                  ) : isUsable(s) && !items.slice(0, i).some(isUsable) ? (
                    <p className="text-[11px] text-muted-foreground">First check (baseline)</p>
                  ) : null}
                  <Link href={`/asha/screenings/${s.id}`} className="block pt-1 text-[11px] underline">Open report</Link>
                </div>
              </div>
            </li>
          );
        })}
      </ol>

      {open != null && items[open] && (
        <PhotoViewer
          items={items}
          index={open}
          eyeName={eyeName}
          photoOf={photoOf}
          onIndex={setOpen}
          onClose={() => setOpen(null)}
        />
      )}
    </section>
  );
}

function Photo({ src, alt }: { src?: string | null; alt: string }) {
  return (
    <div className="aspect-[4/3] bg-muted">
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element -- data URI thumbnail
        <img src={src} alt={alt} className="size-full object-cover" />
      ) : (
        <div className="grid size-full place-items-center gap-1 text-xs text-muted-foreground"><ImageOff className="size-5" />No photo</div>
      )}
    </div>
  );
}

// Full-size view of one visit's photo; arrows step through the eye's visits.
function PhotoViewer({ items, index, eyeName, photoOf, onIndex, onClose }: {
  items: PatientScreening[];
  index: number;
  eyeName: string;
  photoOf: (s: PatientScreening) => string | null | undefined;
  onIndex: (i: number) => void;
  onClose: () => void;
}) {
  const s = items[index];
  const go = (d: number) => onIndex(Math.min(items.length - 1, Math.max(0, index + d)));
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`${eyeName} photo, visit ${index + 1}`}
      tabIndex={-1}
      ref={(el) => el?.focus()}
      onKeyDown={(e) => { if (e.key === "Escape") onClose(); if (e.key === "ArrowLeft") go(-1); if (e.key === "ArrowRight") go(1); }}
      onClick={onClose}
      className="fixed inset-0 z-50 grid place-items-center bg-black/80 p-4 outline-none"
    >
      <div onClick={(e) => e.stopPropagation()} className="w-full max-w-3xl overflow-hidden rounded-xl bg-card">
        <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-2">
          <p className="text-sm font-medium">{eyeName} &middot; Visit {index + 1} of {items.length} &middot; {formatWhen(s.created_at)}</p>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-md p-1 text-muted-foreground hover:text-foreground"><X className="size-4" /></button>
        </div>
        <div className="relative bg-black">
          {photoOf(s) ? (
            // eslint-disable-next-line @next/next/no-img-element -- data URI thumbnail
            <img src={photoOf(s) as string} alt={`${eyeName}, visit ${index + 1}`} className="mx-auto max-h-[70vh] w-full object-contain" />
          ) : (
            <p className="grid h-64 place-items-center text-sm text-white/70">No photo saved for this visit</p>
          )}
          <button type="button" onClick={() => go(-1)} disabled={index === 0} aria-label="Previous visit" className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full bg-black/60 p-2 text-white disabled:opacity-30"><ChevronLeft className="size-5" /></button>
          <button type="button" onClick={() => go(1)} disabled={index === items.length - 1} aria-label="Next visit" className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full bg-black/60 p-2 text-white disabled:opacity-30"><ChevronRight className="size-5" /></button>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
          <span className="flex items-center gap-2">
            <SeverityBadge severity={s.severity} short />
            {s.severity === "retake" ? "Photo unclear" : s.grade ? `Grade ${s.grade}` : "No growth"}
            {s.encroachment_mm != null ? ` · ${s.encroachment_mm.toFixed(1)} mm` : ""}
          </span>
          <Link href={`/asha/screenings/${s.id}`} className="text-xs underline">Open full report</Link>
        </div>
      </div>
    </div>
  );
}

function ProgressSummary({ eyeName, overall, recent, first, last, checks }: {
  eyeName: string;
  overall: { dir: Direction; why: string } | null;
  recent: { dir: Direction; why: string } | null;
  first?: PatientScreening;
  last?: PatientScreening;
  checks: number;
}) {
  if (!overall || !first || !last) {
    return (
      <div className="rounded-xl border border-border bg-muted/40 p-4">
        <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">{eyeName}</p>
        <p className="mt-1 text-sm">
          {checks === 0 ? "No clear photo yet." : "Only one clear check so far. Screen again at the next visit to see if it is getting better or worse."}
        </p>
      </div>
    );
  }
  const { label, Icon, tone, box } = STYLE[overall.dir];
  return (
    <div className={`rounded-xl border p-4 ${box}`}>
      <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">{eyeName} &middot; progress</p>
      <p className={`mt-1 flex items-center gap-2 text-lg font-semibold ${tone}`}>
        <Icon className="size-5" />{label}
      </p>
      <p className="text-sm">
        {overall.why[0].toUpperCase() + overall.why.slice(1)} over {monthsBetween(first.created_at, last.created_at)} ({checks} checks, {formatWhen(first.created_at)} to {formatWhen(last.created_at)}).
      </p>
      {recent && recent.dir !== overall.dir && (
        <p className="mt-1 text-xs text-muted-foreground">Since the previous visit: <span className={STYLE[recent.dir].tone}>{STYLE[recent.dir].label.toLowerCase()}</span> ({recent.why}).</p>
      )}
      {overall.dir === "worse" && <p className="mt-2 text-xs font-medium text-destructive">Growing: send the latest report to an eye doctor.</p>}
    </div>
  );
}

function ChangeTag({ dir, why }: { dir: Direction; why: string }) {
  const { label, Icon, tone } = STYLE[dir];
  return (
    <p className={`text-[11px] font-medium ${tone}`}>
      <span className="inline-flex items-center gap-1"><Icon className="size-3" />{label}</span>
      <span className="block font-normal text-muted-foreground">{why}</span>
    </p>
  );
}

// Growth size (mm onto the cornea) over time.
function GrowthChart({ items }: { items: PatientScreening[] }) {
  const W = 360, H = 110, P = 22;
  const t = items.map((s) => new Date(s.created_at).getTime());
  const mm = items.map((s) => s.encroachment_mm as number);
  const t0 = Math.min(...t), t1 = Math.max(...t);
  const maxMm = Math.max(1, ...mm) * 1.2;
  const x = (i: number) => (t1 === t0 ? P + (i / Math.max(1, items.length - 1)) * (W - 2 * P) : P + ((t[i] - t0) / (t1 - t0)) * (W - 2 * P));
  const y = (v: number) => H - P - (v / maxMm) * (H - 2 * P);
  const pts = items.map((_, i) => `${x(i)},${y(mm[i])}`).join(" ");
  return (
    <figure className="max-w-md">
      <figcaption className="mb-1 text-xs text-muted-foreground">Growth size on the cornea (mm), each visit</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-28 w-full text-primary" role="img" aria-label="Growth size over time in millimetres">
        <line x1={P} x2={W - P} y1={H - P} y2={H - P} className="stroke-border" />
        <polyline points={pts} fill="none" stroke="currentColor" strokeWidth={2} />
        {items.map((s, i) => (
          <g key={s.id}>
            <circle cx={x(i)} cy={y(mm[i])} r={3.5} fill="currentColor" />
            <text x={x(i)} y={y(mm[i]) - 7} textAnchor="middle" className="fill-foreground text-[10px]">{mm[i].toFixed(1)}</text>
          </g>
        ))}
        <text x={P} y={H - 6} className="fill-muted-foreground text-[9px]">{formatWhen(items[0].created_at)}</text>
        <text x={W - P} y={H - 6} textAnchor="end" className="fill-muted-foreground text-[9px]">{formatWhen(items[items.length - 1].created_at)}</text>
      </svg>
    </figure>
  );
}
