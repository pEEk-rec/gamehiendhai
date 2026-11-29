import { apiBase } from "@/lib/api-base";
import type { V3Decision } from "@/services/v3";
// ASHA worker portal API client (pterygium screening). Every /api/asha call sends the
// ASHA session token; the backend derives the worker from it.

import type { AuthSession } from "@/lib/local-auth";

const API_URL = apiBase();

export type Severity = "retake" | "none" | "low" | "moderate" | "high";

export type QualityIssue = { check: string; level: "warn" | "fail"; message: string };

export type ExplanationItem = { source: string; factor: string; detail: string; effect: string };

export type RiskContribution = { feature: string; label: string; value: number; contribution: number };

export type EyeDoctor = {
  id: string;
  name: string;
  city: string | null;
  clinic_name: string | null;
  address: string | null;
  contact_phone: string | null;
  email: string | null;
  distance_km: number | null;
  latitude: number;
  longitude: number;
};

export type Referral = {
  id: string;
  kind?: "screening" | "growth";
  screening_id: string;
  doctor_id: string;
  doctor_name: string;
  clinic_name: string | null;
  address: string | null;
  city: string | null;
  contact_phone: string | null;
  distance_km: number | null;
  urgency: "urgent" | "routine";
  trigger: "auto" | "manual";
  status: "sent" | "acknowledged" | "appointment_booked" | "seen" | "closed";
  delivery: Record<string, unknown>;
  doctor_note: string | null;
  created_at: string;
};

export type ModelsStatus = {
  risk_model: boolean;
  classifier: boolean;
  segmenter: boolean;
  domain_note?: string;
  risk_metrics?: { logistic_regression_cv: { auc: number } };
  classifier_metrics?: { auc_pterygium_vs_rest: number; chosen_threshold: number; operating_points: Record<string, { sensitivity: number; specificity: number }> };
  segmenter_metrics?: { iou: Record<string, number>; grading: Record<string, number> };
};

export type Markers = {
  cornea?: { cx: number; cy: number; rx: number; ry: number };
  pupil?: { cx: number; cy: number; rx: number; ry: number };
  apex?: { x: number; y: number };
  lesion_box?: { x0: number; y0: number; x1: number; y1: number };
  measurement?: { mm: number | null; fraction_to_pupil: number | null; grade: number | null; side: string | null };
};

export type GuidanceStep = { action: string; who: string; when: string; done?: boolean };

export type Guidance = {
  tone: "urgent" | "warning" | "info" | "good" | "neutral";
  headline: string;
  happening: string[];
  needed: GuidanceStep[];
  follow_up: string | null;
  warning_signs: string[];
  counselling: string[];
};

export type PipelineStep = {
  key: string;
  label: string;
  status: "ok" | "warn" | "fail" | "skip" | "found" | "urgent" | "pending";
  detail: string;
};

export type Screening = {
  id: string;
  patient_id: string | null;
  worker_id: string;
  worker_name: string;
  worker_phone: string | null;
  person_name: string;
  person_phone: string | null;
  age: number | null;
  sex: string | null;
  village: string | null;
  occupation: string | null;
  eye: "left" | "right" | "unknown";
  /** v3 decision layer; present on the create response (stored copy is in image_result.v3). */
  v3?: V3Decision | null;
  latitude: number | null;
  longitude: number | null;
  answers: Record<string, unknown>;
  quality: { status: "ok" | "warn" | "fail"; issues: QualityIssue[]; brightness: number; sharpness: number; width: number; height: number };
  image_result: {
    available: boolean;
    probabilities?: Record<string, number>;
    pterygium_probability?: number;
    threshold?: number;
    suspected: boolean;
    model_grade: number | null;
    asha_grade: number | null;
    location_source: string;
    markers?: Markers;
    grading?: {
      cornea_found: boolean; pterygium_found: boolean; grade: number | null; encroachment_mm: number | null; fraction_to_pupil: number | null; side: string | null;
      r_cornea_px?: number; r_pupil_px?: number; apex_xy?: [number, number]; center_xy?: [number, number];
    };
    /** v3 decision layer (trust gate, calibrated tier, LimbusScan); docs/FRONTEND_LIVE_DEMO.md. Absent on older screenings. */
    v3?: V3Decision | null;
  };
  risk_result: {
    available: boolean;
    probability: number;
    baseline: number;
    relative_risk: number;
    band: "low" | "moderate" | "high";
    contributions: RiskContribution[];
    imputed: string[];
    notes: string[];
    model_auc: number;
  };
  progression: {
    score: number;
    level: "low" | "moderate" | "high";
    points: { factor: string; points: number }[];
    growth: { previous_mm: number; change_mm: number; days: number; mm_per_year: number } | null;
    note?: string;
  };
  explanation: ExplanationItem[];
  pterygium_probability: number | null;
  grade: number | null;
  encroachment_mm: number | null;
  severity: Severity;
  recommendation: string;
  created_at: string;
  images?: {
    photo: string | null;
    segmentation: string | null;
    heatmap: string | null;
    lesion_layer?: string | null;
    attention_layer?: string | null;
  };
  guidance: Guidance;
  pipeline: PipelineStep[];
  referrals: Referral[];
  history: { id: string; created_at: string; grade: number | null; encroachment_mm: number | null; severity: Severity; pterygium_probability: number | null }[];
  nearby_doctors: EyeDoctor[];
  models: ModelsStatus;
  auto_referral?: (Referral & { doctor: EyeDoctor }) | null;
  referral?: Referral;
};

export type ScreeningListItem = Pick<
  Screening,
  "id" | "person_name" | "person_phone" | "age" | "sex" | "village" | "eye" | "grade" | "encroachment_mm" | "severity" | "pterygium_probability" | "created_at"
> & { patient_id: string | null; referral_count: number; referral_status: Referral["status"] | null };

export type Patient = {
  id: string;
  worker_id: string;
  name: string;
  phone: string | null;
  age: number | null;
  sex: string | null;
  village: string | null;
  occupation: string | null;
  latitude: number | null;
  longitude: number | null;
  notes: string | null;
  created_at: string;
  growth_report_at?: string | null;
};

export type PatientListItem = Patient & {
  screening_count: number;
  last_at: string | null;
  last_severity: Severity | null;
  last_grade: number | null;
  last_screening_id: string | null;
  worst_severity: Severity | null;
  referral_status: Referral["status"] | null;
};

export type PatientScreening = {
  id: string;
  eye: "left" | "right" | "unknown";
  created_at: string;
  severity: Severity;
  grade: number | null;
  encroachment_mm: number | null;
  pterygium_probability: number | null;
  recommendation: string;
  referral_status: Referral["status"] | null;
  referred_to: string | null;
  /** Small JPEG data URIs for the growth timeline. */
  thumb?: string | null;
  overlay_thumb?: string | null;
};

export type PatientDetail = Patient & {
  screenings: PatientScreening[];
  latest_by_eye: Partial<Record<"left" | "right" | "unknown", PatientScreening>>;
};

export type PatientInput = {
  name: string;
  phone?: string | null;
  age?: number | null;
  sex?: string | null;
  village?: string | null;
  occupation?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  notes?: string | null;
};

export type AshaDashboard = {
  total: number;
  patients: number;
  by_severity: Record<Severity, number>;
  villages: { village: string; screened: number; suspected: number; high: number }[];
  referrals: Record<string, number>;
  priority: { id: string; patient_id: string | null; person_name: string; village: string | null; severity: Severity; grade: number | null; created_at: string }[];
  models: ModelsStatus;
};

export class AshaApiError extends Error {
  status: number;
  fieldErrors: Record<string, string>;
  constructor(status: number, message: string, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

async function parseError(response: Response): Promise<AshaApiError> {
  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail) && "message" in detail) {
    return new AshaApiError(response.status, detail.message, detail.field_errors || {});
  }
  if (Array.isArray(detail)) {
    const fe: Record<string, string> = {};
    for (const issue of detail) {
      const f = issue?.loc?.[issue.loc.length - 1];
      if (typeof f === "string") fe[f] = issue.msg;
    }
    return new AshaApiError(response.status, "Please correct the highlighted fields", fe);
  }
  if (response.status === 401) return new AshaApiError(401, "Your session has expired. Please sign in again.");
  return new AshaApiError(response.status, typeof detail === "string" ? detail : `Request failed (${response.status})`);
}

async function request<T>(path: string, init: RequestInit = {}, token?: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api${path}`, {
      ...init,
      headers: { ...(init.headers || {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    });
  } catch {
    throw new AshaApiError(0, "Could not reach the server. Check your connection.");
  }
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const ashaLogin = (email: string, password: string) =>
  request<AuthSession>("/asha/auth/login", json({ email, password }));

export const ashaRegister = (input: {
  name: string; email: string; password: string; phone?: string; village?: string; district?: string; state?: string;
  latitude?: number | null; longitude?: number | null;
}) => request<AuthSession>("/asha/auth/register", json(input));

export const getAshaDashboard = (token: string) => request<AshaDashboard>("/asha/dashboard", {}, token);

export const listScreenings = (token: string, params: { severity?: string; q?: string } = {}) => {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]);
  return request<ScreeningListItem[]>(`/asha/screenings${qs.toString() ? `?${qs}` : ""}`, {}, token);
};

export const getScreening = (token: string, id: string) => request<Screening>(`/asha/screenings/${id}`, {}, token);

export function createScreening(token: string, image: File, payload: Record<string, unknown>) {
  const fd = new FormData();
  fd.append("image", image);
  fd.append("payload", JSON.stringify(payload));
  return request<Screening>("/asha/screenings", { method: "POST", body: fd }, token);
}

export type FramePreview = {
  available: boolean;
  ready: boolean;
  cornea_found: boolean | null;
  pterygium_probability: number | null;
  threshold?: number;
  suspected: boolean | null;
  top_class?: string;
  grade: number | null;
  encroachment_mm: number | null;
  cornea_box: [number, number, number, number] | null;
  pterygium_box: [number, number, number, number] | null;
  quality: { status: "ok" | "warn" | "fail"; issues: { check: string; level: string; message: string }[]; brightness: number; sharpness: number };
};

// Live check of one camera frame (not saved).
export function previewFrame(token: string, frame: Blob, signal?: AbortSignal) {
  const fd = new FormData();
  fd.append("image", frame, "frame.jpg");
  return request<FramePreview>("/asha/preview", { method: "POST", body: fd, signal }, token);
}

// Same live check for the public demo page (no ASHA login).
export function previewDemoFrame(frame: Blob, signal?: AbortSignal) {
  const fd = new FormData();
  fd.append("image", frame, "frame.jpg");
  return request<FramePreview>("/demo/preview", { method: "POST", body: fd, signal });
}

// Saved reports come back as HTML, not JSON.
async function requestHtml(path: string, token?: string): Promise<string> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  } catch {
    throw new AshaApiError(0, "Could not reach the server. Check your connection.");
  }
  if (!response.ok) throw await parseError(response);
  return response.text();
}

export const getScreeningReportHtml = (token: string, id: string) => requestHtml(`/asha/screenings/${id}/report`, token);
export const getGrowthReportHtml = (token: string, patientId: string) => requestHtml(`/asha/patients/${patientId}/report`, token);
export const getReferralReportHtml = (doctorId: string, referralId: string) =>
  requestHtml(`/eye-referrals/${referralId}/report?doctor_id=${encodeURIComponent(doctorId)}`);

export const sendGrowthReport = (token: string, patientId: string, doctorId?: string) =>
  request<Referral & { doctor: EyeDoctor }>(`/asha/patients/${patientId}/send-report`, json({ doctor_id: doctorId || null }), token);

export const listEyeDoctors = (token: string, lat?: number | null, lon?: number | null) => {
  const qs = new URLSearchParams();
  if (lat != null && lon != null) { qs.set("lat", String(lat)); qs.set("lon", String(lon)); }
  return request<EyeDoctor[]>(`/asha/eye-doctors${qs.toString() ? `?${qs}` : ""}`, {}, token);
};

export const referScreening = (token: string, id: string, doctorId?: string) =>
  request<Referral & { doctor: EyeDoctor }>(`/asha/screenings/${id}/refer`, json({ doctor_id: doctorId || null }), token);

export const listPatients = (token: string, params: { q?: string; severity?: string } = {}) => {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]);
  return request<PatientListItem[]>(`/asha/patients${qs.toString() ? `?${qs}` : ""}`, {}, token);
};

export const getPatient = (token: string, id: string) => request<PatientDetail>(`/asha/patients/${id}`, {}, token);

export const createPatient = (token: string, input: PatientInput) =>
  request<Patient>("/asha/patients", json(input), token);

export const updatePatient = (token: string, id: string, input: PatientInput) =>
  request<Patient>(`/asha/patients/${id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) }, token);

export const getModelsStatus = (token: string) => request<ModelsStatus>("/asha/models", {}, token);

export type SupportedLanguage = {
  code: string;
  name: string;
  native: string;
  state: string;
};

export type VoiceSummary = {
  screening_id: string;
  person_name: string;
  severity: Severity;
  language_code: string;
  language_name: string;
  language_native: string;
  state_region: string;
  supported_languages: SupportedLanguage[];
  condition: string;
  remedies: string;
  next_stage: string;
  full_script: string;
  audio_base64: string | null;
  provider: "sarvam_ai" | "browser_speech_fallback";
  sarvam_status: string;
  has_sarvam_key: boolean;
};

export const getVoiceSummary = (token: string, screeningId: string, languageCode: string = "kn-IN", customApiKey?: string) =>
  request<VoiceSummary>(
    `/asha/screenings/${screeningId}/voice-summary`,
    json({ language_code: languageCode, custom_api_key: customApiKey || null }),
    token
  );

// Doctor inbox ------------------------------------------------------------------

export type DoctorReferral = Referral & {
  person_name: string; person_phone: string | null; age: number | null; sex: string | null; village: string | null;
  eye: string; grade: number | null; encroachment_mm: number | null; severity: Severity;
  pterygium_probability: number | null; recommendation: string; screened_at: string; worker_name: string; worker_phone: string | null;
};

export const getDoctorReferrals = (doctorId: string) =>
  request<DoctorReferral[]>(`/eye-referrals?doctor_id=${encodeURIComponent(doctorId)}`);

export const getReferralScreening = (doctorId: string, referralId: string) =>
  request<Screening>(`/eye-referrals/${referralId}/screening?doctor_id=${encodeURIComponent(doctorId)}`);

export const updateDoctorReferral = (doctorId: string, referralId: string, body: { status?: string; doctor_note?: string }) =>
  request<Referral>(`/eye-referrals/${referralId}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ doctor_id: doctorId, ...body }) });
