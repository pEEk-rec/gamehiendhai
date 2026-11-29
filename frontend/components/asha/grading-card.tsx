"use client";

import type { Screening } from "@/services/asha-api";
import { Card, GRADE_TEXT } from "@/components/asha/ui";
import { cn } from "@/lib/utils";

// Grading & geometry, drawn so it can be read at a glance.
//
// The cornea is a circle (average radius 5.85 mm). From the edge of the cornea
// (limbus) to the pupil edge is split into the grade zones:
//   grade 1 = outer half, grade 2 = inner half, grade 3 = reaches the pupil.
// The growth is drawn from the side it was found on, up to its measured tip,
// using the same numbers the backend graded with (fraction to pupil, mm,
// pupil/cornea size), so the picture and the numbers always agree.

const CORNEA_RADIUS_MM = 5.85; // half of the average 11.7 mm corneal diameter
const REFERABLE_MM = 2.5;
const R = 100; // cornea radius in diagram units
const EYE = "M -186 0 Q 0 -165 186 0 Q 0 165 -186 0 Z"; // almond outline of the open eye

const ZONE = {
  g1: "#fde68a", // amber-200
  g2: "#fdba74", // orange-300
  g3: "#fca5a5", // red-300
};

// compact: for a half-width column next to the photo (diagram on top, the four
// key measurements below, no duplicate bar).
export function GradingCard({ s, compact = false }: { s: Screening; compact?: boolean }) {
  const g = s.image_result?.grading;
  const retake = s.severity === "retake";
  const grade = s.grade ?? 0;
  const mm = s.encroachment_mm;
  const measured = !retake && mm != null && !!g?.pterygium_found;

  // Pupil size relative to the cornea, from the photo when available.
  const ratio = g?.r_cornea_px && g?.r_pupil_px ? Math.min(0.7, Math.max(0.2, g.r_pupil_px / g.r_cornea_px)) : 0.35;
  const rp = R * ratio;
  const halfway = rp + (R - rp) / 2;
  // How far in from the limbus the tip is. Placed from the mm when measured, so
  // the tip, the 2.5 mm line and the mm label can never disagree.
  const depth = measured
    ? Math.min(R - rp, (mm! / CORNEA_RADIUS_MM) * R)
    : (grade ? [0, 0.25, 0.7, 1][grade] : 0) * (R - rp);
  const fraction = measured && g?.fraction_to_pupil != null ? Math.max(0, Math.min(1, g.fraction_to_pupil)) : depth / (R - rp);
  const tipR = R - depth;
  const referR = R - (REFERABLE_MM / CORNEA_RADIUS_MM) * R;
  const toPupilMm = measured ? Math.max(0, ((tipR - rp) / R) * CORNEA_RADIUS_MM) : null;
  const fromLeft = (g?.side ?? "left of image").startsWith("left");
  const dir = fromLeft ? -1 : 1; // growth comes in from this side
  const hasGrowth = !retake && grade > 0;
  const ir = s.image_result;
  const gradeSource = ir?.asha_grade != null ? `model ${ir.model_grade ?? "-"}, ASHA ${ir.asha_grade} (higher is used)` : "from the model";

  // Growth: a wedge from beyond the limbus (on the white of the eye) to the tip.
  const spread = 0.42; // radians either side of the horizontal
  const outer = R * 1.75;
  const wedge = hasGrowth
    ? `M ${dir * outer * Math.cos(spread)} ${-outer * Math.sin(spread)}
       Q ${dir * (R * 0.98)} ${-R * 0.33} ${dir * tipR} 0
       Q ${dir * (R * 0.98)} ${R * 0.33} ${dir * outer * Math.cos(spread)} ${outer * Math.sin(spread)} Z`
    : "";

  return (
    <Card title="Grading & geometry">
      {retake ? (
        <p className="text-sm text-muted-foreground">The photo could not be used, so nothing was measured. Retake the photo to get a grade.</p>
      ) : (
        <div className={cn("grid items-center gap-5", !compact && "md:grid-cols-[minmax(0,320px)_minmax(0,1fr)]")}>
          <figure className={cn("mx-auto w-full", compact ? "max-w-[360px]" : "max-w-[320px]")}>
            <svg viewBox="-190 -125 380 250" className="w-full" role="img"
              aria-label={hasGrowth ? `Grade ${grade}: growth ${mm ?? "?"} mm onto the cornea` : "No growth onto the cornea"}>
              <defs>
                <clipPath id="eye-white"><path d={EYE} /></clipPath>
              </defs>
              {/* white of the eye */}
              <path d={EYE} fill="#f8fafc" stroke="#cbd5e1" />
              {/* grade zones: outer half, inner half, pupil */}
              <circle r={R} fill={ZONE.g1} />
              <circle r={halfway} fill={ZONE.g2} />
              <circle r={rp} fill="#1f2937" />
              <circle r={rp} fill="none" stroke={ZONE.g3} strokeWidth={5} />
              {/* referable line: 2.5 mm in from the limbus */}
              <circle r={referR} fill="none" stroke="#b91c1c" strokeWidth={1.5} strokeDasharray="5 4" />
              <circle r={R} fill="none" stroke="#64748b" strokeWidth={2} />
              {hasGrowth && (
                <>
                  <g clipPath="url(#eye-white)">
                    <path d={wedge} fill="#ef4444" fillOpacity={0.55} stroke="#dc2626" strokeWidth={2} />
                  </g>
                  {/* measurement: limbus -> tip */}
                  <line x1={dir * R} y1={-R * 0.78} x2={dir * R} y2={-6} stroke="#0f172a" strokeWidth={1} strokeDasharray="2 2" />
                  <line x1={dir * tipR} y1={-R * 0.78} x2={dir * tipR} y2={-6} stroke="#0f172a" strokeWidth={1} strokeDasharray="2 2" />
                  <line x1={dir * R} y1={-R * 0.72} x2={dir * tipR} y2={-R * 0.72} stroke="#0f172a" strokeWidth={2}
                    markerStart="url(#arrow)" markerEnd="url(#arrow)" />
                  <text x={dir * (R + tipR) / 2} y={-R * 0.8} textAnchor="middle" fontSize={15} fontWeight={700} fill="#0f172a">
                    {mm != null ? `${mm.toFixed(1)} mm` : `grade ${grade}`}
                  </text>
                  <circle cx={dir * tipR} cy={0} r={5} fill="#facc15" stroke="#0f172a" strokeWidth={1.5} />
                </>
              )}
              <defs>
                <marker id="arrow" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#0f172a" />
                </marker>
              </defs>
            </svg>
            <figcaption className={cn("mt-1 grid gap-x-3 gap-y-1 text-[11px] text-muted-foreground", compact ? "grid-cols-2 sm:grid-cols-3" : "grid-cols-2")}>
              <Legend color={ZONE.g1} label="Grade 1 zone (outer half)" />
              <Legend color={ZONE.g2} label="Grade 2 zone (inner half)" />
              <Legend color={ZONE.g3} label="Grade 3 (reaches pupil)" />
              <Legend dashed label="2.5 mm referral line" />
              <Legend color="#ef4444" label="Growth" />
              <Legend color="#facc15" label="Growth tip" round />
            </figcaption>
          </figure>

          <div className="space-y-4">
            <div className="flex items-baseline gap-3">
              <p className={cn(compact ? "text-2xl" : "text-4xl", "font-semibold tabular-nums", grade >= 3 ? "text-destructive" : grade === 2 ? "text-warning" : "")}>
                {hasGrowth ? `Grade ${grade}` : "No growth"}
              </p>
              <p className="text-sm text-muted-foreground">{GRADE_TEXT[hasGrowth ? grade : 0]}</p>
            </div>

            <dl className={cn("grid grid-cols-2 gap-3", !compact && "sm:grid-cols-3")}>
              <Stat label="Growth onto cornea" value={mm != null && hasGrowth ? `${mm.toFixed(1)} mm` : hasGrowth ? "not measured" : "0 mm"}
                note={mm != null && hasGrowth ? (mm > REFERABLE_MM ? "above 2.5 mm: referable" : "below 2.5 mm") : undefined}
                tone={mm != null && mm > REFERABLE_MM ? "bad" : undefined} />
              <Stat label="Way to the pupil" value={hasGrowth ? `${Math.round(fraction * 100)}%` : "0%"} note="limbus = 0%, pupil = 100%" />
              <Stat label="Left before the pupil" value={toPupilMm != null ? `${toPupilMm.toFixed(1)} mm` : "-"}
                tone={toPupilMm != null && toPupilMm < 1 ? "bad" : undefined} />
              <Stat label="Grows in from" value={hasGrowth ? (fromLeft ? "left of photo" : "right of photo") : "-"} />
              {!compact && (
                <>
                  <Stat label="Pupil / cornea size" value={g?.r_cornea_px ? `${Math.round(ratio * 100)}%` : "-"} note="measured on the photo" />
                  <Stat label="Grade used" value={hasGrowth ? `${grade}` : "0"} note={gradeSource} />
                </>
              )}
            </dl>

            {/* the same scale as a bar, with the zones and the tip */}
            <div className={cn("space-y-1", compact && "hidden")}>
              <div className="relative h-5 overflow-hidden rounded-full">
                <div className="absolute inset-y-0 left-0 w-1/2" style={{ background: ZONE.g1 }} />
                <div className="absolute inset-y-0 left-1/2 w-1/2" style={{ background: ZONE.g2 }} />
                <div className="absolute inset-y-0 right-0 w-1.5" style={{ background: "#1f2937" }} />
                {hasGrowth && <div className="absolute inset-y-0 left-0 bg-red-500/60" style={{ width: `${fraction * 100}%` }} />}
                {hasGrowth && <div className="absolute inset-y-0 w-1 bg-slate-900" style={{ left: `calc(${fraction * 100}% - 2px)` }} />}
              </div>
              <div className="flex justify-between text-[11px] text-muted-foreground">
                <span>Limbus (edge of cornea)</span><span>Halfway</span><span>Pupil</span>
              </div>
            </div>

            <p className="text-[11px] text-muted-foreground">
              {compact && hasGrowth && <>Grade: {gradeSource}. </>}
              mm use the average cornea size (11.7 mm across), so expect about ±0.6 mm. Compare visits on the timeline rather than reading one number.
            </p>
          </div>
        </div>
      )}
    </Card>
  );
}

function Stat({ label, value, note, tone }: { label: string; value: string; note?: string; tone?: "bad" }) {
  return (
    <div className="rounded-lg border border-border p-2.5">
      <dt className="text-[11px] text-muted-foreground">{label}</dt>
      <dd className={cn("text-lg font-semibold tabular-nums", tone === "bad" && "text-destructive")}>{value}</dd>
      {note && <dd className="text-[10px] text-muted-foreground">{note}</dd>}
    </div>
  );
}

function Legend({ color, label, dashed, round }: { color?: string; label: string; dashed?: boolean; round?: boolean }) {
  return (
    <span className="flex items-center gap-1.5">
      {dashed ? (
        <span className="inline-block w-4 border-t-2 border-dashed border-red-700" />
      ) : (
        <span className={cn("inline-block size-3", round ? "rounded-full" : "rounded-sm")} style={{ background: color }} />
      )}
      {label}
    </span>
  );
}
