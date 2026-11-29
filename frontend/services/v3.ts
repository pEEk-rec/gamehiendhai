// v3 decision layer: response shapes (docs/contracts.md, docs/mock_response_v3.json) and the two shadow-mode endpoints.
// The backend decides everything here; the frontend only renders these fields.

import { apiBase } from "@/lib/api-base";

const API_URL = apiBase();

export type Tier = "refer" | "doctor_review" | "monitor" | "monitor_3m" | "rescreen_12m" | "routine" | "retake";
export type DeploymentMode = "validated" | "assisted" | "shadow";
export type Symptom = "redness" | "irritation" | "watering" | "growth_noticed";
export type DoctorLabel = "pterygium" | "not_pterygium" | "unsure";

export type LimbusScan = {
  clock_position: number | null;
  side?: "nasal" | "temporal" | "superior" | "inferior" | null;
  angular_extent_deg?: number | null;
  peak_deg?: number | null;
  profile_relative_every_10deg?: number[] | null;
  strip_png?: string | null;
  overlay_png?: string | null;
  legend?: string | null;
};

export type V3Decision = {
  tier: Tier | string;
  tier_label: string;
  reasons: string[];
  next_visit?: string | null;
  deployment_mode: DeploymentMode;
  deployment_notice?: string | null;
  phone_ai?: { detector: string; score: number; flag: "refer" | "review" | "not_flagged" } | null;
  trust?: { passed: boolean; reasons: string[]; provisional?: boolean } | null;
  quality?: { status?: string; issues: { check: string; level: string; message: string }[] } | null;
  retake?: boolean;
  mm?: number | null;
  mm_borderline?: boolean;
  grading?: { grade: number | null; encroachment_mm: number | null } | null;
  limbus_scan?: LimbusScan | null;
  case_id?: string | null;
  result_file?: string | null; // backend/results/<name>.json holding this photo's raw model scores
};

type Interval = { value: number | null; low: number | null; high: number | null } | null;
export type ShadowStats = {
  mode: string;
  n_cases_logged: number;
  n_with_doctor_label: number;
  agreement: { n_scored: number; overall_agreement?: Interval; sensitivity?: Interval; specificity?: Interval };
  promotion_rule?: string | null;
};

export async function sendDoctorFeedback(case_id: string, doctor_label: DoctorLabel, note?: string) {
  const res = await fetch(`${API_URL}/api/demo/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ case_id, doctor_label, ...(note ? { note } : {}) }),
  });
  if (!res.ok) throw new Error(((await res.json().catch(() => ({}))) as { detail?: string }).detail || `Feedback failed (${res.status})`);
}

export async function getShadowStats(signal?: AbortSignal): Promise<ShadowStats> {
  const res = await fetch(`${API_URL}/api/demo/shadow-stats`, { signal });
  if (!res.ok) throw new Error(`shadow-stats ${res.status}`);
  return res.json();
}

// The ASHA screening GET returns the stored v3 block without its two LimbusScan images, so the create response's
// full block is kept for this browser session and used when the new result opens.
const KEY = (id: string) => `v3:${id}`;
export function rememberV3(screeningId: string, v3: V3Decision | null | undefined) {
  if (!v3) return;
  try { sessionStorage.setItem(KEY(screeningId), JSON.stringify(v3)); } catch { /* storage full or blocked: images just won't show */ }
}
export function recallV3(screeningId: string): V3Decision | null {
  try { const raw = sessionStorage.getItem(KEY(screeningId)); return raw ? (JSON.parse(raw) as V3Decision) : null; } catch { return null; }
}
