"use client";

import { useState } from "react";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import type { Screening } from "@/services/asha-api";
import { SeverityBadge, formatWhen } from "@/components/asha/ui";
import { PipelineSteps } from "@/components/asha/result";
import { cn } from "@/lib/utils";

// The supporting detail of a screening, behind tabs so the result page leads
// with what matters (verdict, photo, grade, what to do) and stays short.

type Tab = "why" | "risk" | "steps" | "quality" | "person" | "history";

export function ReportDetails({ s }: { s: Screening }) {
  const tabs: { key: Tab; label: string; show: boolean }[] = [
    { key: "why", label: "Why this result", show: s.explanation.length > 0 },
    { key: "risk", label: "Risk & progression", show: true },
    { key: "steps", label: "AI steps", show: (s.pipeline || []).length > 0 },
    { key: "quality", label: s.quality.issues.length ? `Photo quality (${s.quality.issues.length})` : "Photo quality", show: true },
    { key: "person", label: "Person", show: true },
    { key: "history", label: `History (${s.history.length})`, show: s.history.length > 1 },
  ];
  const visible = tabs.filter((t) => t.show);
  const [tab, setTab] = useState<Tab>(visible[0]?.key ?? "risk");

  return (
    <section className="rounded-xl border border-border bg-card">
      <div className="flex gap-1 overflow-x-auto border-b border-border px-2 pt-2" role="tablist" aria-label="Screening details">
        {visible.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={cn(
              "shrink-0 rounded-t-lg border-b-2 px-3 py-2 text-sm whitespace-nowrap",
              tab === t.key ? "border-primary font-medium text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="p-4" role="tabpanel">
        {tab === "why" && <Why s={s} />}
        {tab === "risk" && <Risk s={s} />}
        {tab === "steps" && <PipelineSteps steps={s.pipeline || []} />}
        {tab === "quality" && <Quality s={s} />}
        {tab === "person" && <Person s={s} />}
        {tab === "history" && <History s={s} />}
      </div>
    </section>
  );
}

function Why({ s }: { s: Screening }) {
  return (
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
  );
}

function Risk({ s }: { s: Screening }) {
  const risk = s.risk_result;
  const max = Math.max(0.01, ...(risk?.contributions || []).map((c) => Math.abs(c.contribution)));
  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div className="space-y-3">
        {risk?.available ? (
          <>
            <p className="text-sm">
              Questionnaire risk: <b className="capitalize">{risk.band}</b>, {risk.relative_risk}x the average rural adult
              ({Math.round(risk.probability * 100)}% vs {Math.round(risk.baseline * 100)}%)
            </p>
            <div className="space-y-1.5">
              {risk.contributions.slice(0, 7).map((c) => (
                <div key={c.feature} className="grid grid-cols-[1fr_110px] items-center gap-2 text-xs">
                  <span className="truncate">{c.label}</span>
                  <div className="relative h-2 rounded bg-muted">
                    <div className="absolute inset-y-0 left-1/2 w-px bg-border" />
                    <div
                      className={cn("absolute inset-y-0 rounded", c.contribution > 0 ? "left-1/2 bg-destructive/70" : "right-1/2 bg-success/70")}
                      style={{ width: `${(Math.abs(c.contribution) / max) * 50}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
            {risk.imputed.length > 0 && <p className="text-[11px] text-muted-foreground">Not answered (average used): {risk.imputed.join(", ")}</p>}
          </>
        ) : (
          <p className="text-sm text-muted-foreground">Risk model not available.</p>
        )}
      </div>
      <div>
        <p className="text-sm">Likelihood of progression: <b className="capitalize">{s.progression.level}</b> ({s.progression.score}/100)</p>
        <ul className="mt-1 list-disc pl-5 text-xs text-muted-foreground">
          {s.progression.points.map((p) => <li key={p.factor}>{p.factor} (+{p.points})</li>)}
        </ul>
        {s.progression.growth && (
          <p className="mt-2 text-xs">
            Change since last screening: {s.progression.growth.change_mm > 0 ? "+" : ""}{s.progression.growth.change_mm} mm in {s.progression.growth.days} days
          </p>
        )}
      </div>
    </div>
  );
}

function Quality({ s }: { s: Screening }) {
  return (
    <div>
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
    </div>
  );
}

function Person({ s }: { s: Screening }) {
  const rows: [string, React.ReactNode][] = [
    ["Name", s.person_name], ["Age / sex", `${s.age ?? "-"} / ${s.sex || "-"}`], ["Village", s.village || "-"],
    ["Phone", s.person_phone ? <a className="underline" href={`tel:${s.person_phone}`}>{s.person_phone}</a> : "-"],
    ["Work", s.occupation || "-"], ["Eye", <span key="e" className="capitalize">{s.eye}</span>], ["ASHA", s.worker_name],
  ];
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_1fr_auto_1fr]">
      {rows.map(([k, v]) => (
        <div key={k} className="contents"><dt className="text-muted-foreground">{k}</dt><dd>{v}</dd></div>
      ))}
    </dl>
  );
}

function History({ s }: { s: Screening }) {
  return (
    <table className="w-full text-sm">
      <thead className="text-left text-xs text-muted-foreground"><tr><th className="py-1">Date</th><th>Grade</th><th>mm</th><th>Severity</th></tr></thead>
      <tbody>
        {s.history.map((h) => (
          <tr key={h.id} className={cn("border-t border-border", h.id === s.id && "font-medium")}>
            <td className="py-1.5">{formatWhen(h.created_at)}</td><td>{h.grade ?? "-"}</td><td>{h.encroachment_mm ?? "-"}</td>
            <td><SeverityBadge severity={h.severity} short /></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
