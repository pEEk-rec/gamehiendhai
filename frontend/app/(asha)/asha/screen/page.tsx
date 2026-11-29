"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Camera, Check, MapPin, Search, Smartphone, Upload, UserPlus, X } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import { rememberV3, type Symptom } from "@/services/v3";
import { AshaApiError, createScreening, getPatient, listPatients, previewFrame, type Patient, type PatientListItem } from "@/services/asha-api";
import { Card, ErrorBanner, GRADE_TEXT, SeverityBadge, inputClass } from "@/components/asha/ui";
import { PatientFields, emptyPatient, toPatientInput, validatePatient } from "@/components/asha/patient-form";
import { PipelineProgress, PIPELINE_PREVIEW } from "@/components/asha/result";
import { CameraCapture } from "@/components/asha/camera-capture";
import { cn } from "@/lib/utils";

const STEPS = ["Patient", "Sun exposure", "Eye check", "Photo"];

type YesNo = "" | "yes" | "no";

// Questionnaire answers that are v3 `symptoms` (docs/contracts.md).
const SYMPTOM_OF = { redness: "redness", gritty_eyes: "irritation", watering: "watering", growth_noticed: "growth_noticed" } as const;

const OUTDOOR = /(Farmer|Fisherman|Construction|vendor|Driver)/i;

export default function NewScreeningPage() {
  return (
    <Suspense fallback={<p className="text-sm text-muted-foreground">Loading...</p>}>
      <NewScreening />
    </Suspense>
  );
}

function NewScreening() {
  const { token, user, logout } = useLocalAuth();
  const livePreview = useCallback((frame: Blob, signal: AbortSignal) => previewFrame(token || "", frame, signal), [token]);
  const router = useRouter();
  const params = useSearchParams();
  const [step, setStep] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);
  const [progress, setProgress] = useState(0);
  const [coords, setCoords] = useState<{ latitude: number; longitude: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [photo, setPhoto] = useState<File | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);

  const [mode, setMode] = useState<"existing" | "new">("existing");
  const [selected, setSelected] = useState<Patient | null>(null);
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<PatientListItem[] | null>(null);
  const [newPatient, setNewPatient] = useState(() => emptyPatient(user?.village || ""));
  const [eye, setEye] = useState(params.get("eye") === "left" ? "left" : "right");

  const [a, setA] = useState({
    region_type: "", outdoor_work: "" as YesNo, outdoor_years: "", outdoor_hours_day: "", uses_sun_protection: "" as YesNo,
    can_read_write: "" as YesNo, smoker: "" as YesNo, kitchen_smoke: "" as YesNo, height_cm: "", weight_kg: "",
    gritty_eyes: "" as YesNo, blurred_vision: "" as YesNo, redness: "" as YesNo, watering: "" as YesNo, growth_noticed: "" as YesNo,
    lesion_appearance: "", asha_grade: "",
  });

  const preview = useMemo(() => (photo ? URL.createObjectURL(photo) : null), [photo]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  // Sensible questionnaire defaults from the occupation; the ASHA worker can still change them.
  const applyOccupation = (occupation: string | null | undefined) => {
    if (!occupation) return;
    setA((x) => ({
      ...x,
      region_type: occupation.startsWith("Fisherman") && !x.region_type ? "coastal" : x.region_type,
      outdoor_work: OUTDOOR.test(occupation) && !x.outdoor_work ? "yes" : x.outdoor_work,
    }));
  };

  const choose = (pt: Patient) => {
    setSelected(pt);
    applyOccupation(pt.occupation);
  };

  // Preselect the patient from ?patient=<id> (e.g. "New screening" on a patient profile).
  const preselect = params.get("patient");
  useEffect(() => {
    if (!preselect) return;
    let cancelled = false;
    getPatient(token || "", preselect)
      .then((pt) => {
        if (cancelled) return;
        setSelected(pt);
        if (pt.occupation) {
          setA((x) => ({
            ...x,
            region_type: pt.occupation!.startsWith("Fisherman") && !x.region_type ? "coastal" : x.region_type,
            outdoor_work: OUTDOOR.test(pt.occupation!) && !x.outdoor_work ? "yes" : x.outdoor_work,
          }));
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [preselect, token]);

  useEffect(() => {
    if (selected || mode !== "existing") return;
    let cancelled = false;
    const t = setTimeout(() => {
      listPatients(token || "", { q: query.trim() })
        .then((r) => !cancelled && setMatches(r.slice(0, 8)))
        .catch((err) => {
          if (!cancelled && err instanceof AshaApiError && err.status === 401) logout({ logoutParams: { returnTo: "/asha-signIn" } });
        });
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [query, selected, mode, token, logout]);

  // Animate the pipeline while the server analyses the photo.
  useEffect(() => {
    if (!submitting) return;
    const t = setInterval(() => setProgress((n) => Math.min(PIPELINE_PREVIEW.length - 1, n + 1)), 650);
    return () => clearInterval(t);
  }, [submitting]);

  const getGps = () => {
    if (!navigator.geolocation) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => { setCoords({ latitude: pos.coords.latitude, longitude: pos.coords.longitude }); setLocating(false); },
      () => setLocating(false),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const validateStep = (st: number) => {
    let fe: Record<string, string> = {};
    if (st === 0) {
      if (selected) fe = {};
      else if (mode === "new") fe = validatePatient(newPatient);
      else fe = { patient: "Choose a registered patient, or register a new one" };
    }
    if (st === 1 && !a.region_type) fe.region_type = "Select the area type";
    if (st === 3 && !photo) fe.photo = "Take or upload a photo of the eye";
    setFieldErrors(fe);
    return Object.keys(fe).length === 0;
  };

  const next = () => {
    if (!validateStep(step)) return;
    if (step === 0 && !selected && mode === "new") applyOccupation(newPatient.occupation);
    setStep((x) => Math.min(STEPS.length - 1, x + 1));
  };

  const submit = async () => {
    if (!validateStep(3) || !photo) return;
    setSubmitting(true);
    setProgress(0);
    setError(null);
    try {
      const np = toPatientInput(newPatient);
      const person = selected
        ? { patient_id: selected.id, age: selected.age, sex: selected.sex, occupation: selected.occupation }
        : {
            person_name: np.name, person_phone: np.phone, age: np.age, sex: np.sex, village: np.village,
            occupation: np.occupation, latitude: np.latitude, longitude: np.longitude,
          };
      const payload = {
        ...person,
        eye,
        ...(coords || {}),
        answers: { ...a, age: person.age, sex: person.sex, occupation: person.occupation },
        symptoms: (Object.entries(SYMPTOM_OF) as [keyof typeof SYMPTOM_OF, Symptom][]).filter(([q]) => a[q] === "yes").map(([, sym]) => sym),
        deployment_mode: "assisted", // phone photo (docs/contracts.md); "validated" only at a slit-lamp clinic
      };
      const result = await createScreening(token || "", photo, payload);
      rememberV3(result.id, result.v3);
      setProgress(PIPELINE_PREVIEW.length);
      router.push(`/asha/screenings/${result.id}?new=1`);
    } catch (err) {
      if (err instanceof AshaApiError) {
        if (err.status === 401) logout({ logoutParams: { returnTo: "/asha-signIn" } });
        setFieldErrors(err.fieldErrors);
      }
      setError(err instanceof Error ? err.message : "Screening failed");
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">New eye screening</h1>
        <p className="text-sm text-muted-foreground">Takes about 3 minutes. One eye per screening.</p>
      </div>

      <ol className="grid grid-cols-4 gap-2">
        {STEPS.map((label, i) => (
          <li key={label}>
            <button type="button" onClick={() => i < step && setStep(i)} className="w-full text-left">
              <div className={cn("h-1.5 rounded-full", i <= step ? "bg-primary" : "bg-muted")} />
              <span className={cn("mt-1 block text-[11px]", i === step ? "font-medium" : "text-muted-foreground")}>{i + 1}. {label}</span>
            </button>
          </li>
        ))}
      </ol>

      <ErrorBanner message={error} />

      {step === 0 && (
        <Card>
          {selected ? (
            <div className="flex items-center justify-between gap-3 rounded-lg border border-primary/40 bg-background p-3">
              <div>
                <p className="text-sm font-medium">{selected.name}</p>
                <p className="text-xs text-muted-foreground">
                  {selected.age ?? "-"}y &middot; {selected.sex || "-"} &middot; {selected.village || "-"} &middot; {selected.occupation || "-"}
                </p>
              </div>
              {!preselect && (
                <button type="button" onClick={() => setSelected(null)} className="inline-flex items-center gap-1 text-xs underline">
                  <X className="size-3" />Change
                </button>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex gap-2">
                <button type="button" onClick={() => setMode("existing")} aria-pressed={mode === "existing"}
                  className={cn("flex-1 rounded-lg border px-3 py-2 text-sm", mode === "existing" ? "border-primary bg-primary text-primary-foreground" : "border-border")}>
                  <Search className="mr-1.5 inline size-4" />Registered patient
                </button>
                <button type="button" onClick={() => setMode("new")} aria-pressed={mode === "new"}
                  className={cn("flex-1 rounded-lg border px-3 py-2 text-sm", mode === "new" ? "border-primary bg-primary text-primary-foreground" : "border-border")}>
                  <UserPlus className="mr-1.5 inline size-4" />New patient
                </button>
              </div>
              {mode === "existing" ? (
                <>
                  <input className={inputClass} placeholder="Search your patients by name, village or phone" value={query} onChange={(e) => setQuery(e.target.value)} autoFocus />
                  {fieldErrors.patient && <p className="text-xs text-destructive">{fieldErrors.patient}</p>}
                  {!matches ? (
                    <p className="text-sm text-muted-foreground">Loading...</p>
                  ) : matches.length === 0 ? (
                    <p className="text-sm text-muted-foreground">No registered patients found. Use &quot;New patient&quot;.</p>
                  ) : (
                    <ul className="divide-y divide-border rounded-lg border border-border">
                      {matches.map((m) => (
                        <li key={m.id}>
                          <button type="button" onClick={() => choose(m)} className="flex w-full items-center gap-3 px-3 py-2.5 text-left hover:bg-accent/40">
                            <div className="min-w-0 flex-1">
                              <p className="truncate text-sm font-medium">{m.name}</p>
                              <p className="truncate text-xs text-muted-foreground">{m.age ?? "-"}y &middot; {m.village || "-"} &middot; {m.screening_count} screening(s)</p>
                            </div>
                            {m.last_severity && <SeverityBadge severity={m.last_severity} short />}
                            <Check className="size-4 text-muted-foreground" />
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              ) : (
                <>
                  <PatientFields value={newPatient} onChange={setNewPatient} errors={fieldErrors} showNotes={false} />
                  <p className="text-xs text-muted-foreground">They will be added to your patient list.</p>
                </>
              )}
            </div>
          )}

          <div className="mt-4 grid gap-3 border-t border-border pt-4 sm:grid-cols-2">
            <Field label="Which eye are you photographing?">
              <Choice value={eye} onChange={setEye} options={[["right", "Right eye"], ["left", "Left eye"]]} />
            </Field>
            <Field label="Where is the screening happening?">
              <button type="button" onClick={getGps} className="flex items-center gap-2 rounded-lg border border-border px-3 py-2.5 text-sm">
                <MapPin className="size-4" />
                {coords ? `GPS set (${coords.latitude.toFixed(3)}, ${coords.longitude.toFixed(3)})` : locating ? "Getting GPS..." : "Use GPS (optional)"}
              </button>
            </Field>
          </div>
        </Card>
      )}

      {step === 1 && (
        <Card>
          <div className="grid gap-4">
            <Field label="Type of area *" error={fieldErrors.region_type}>
              <Choice value={a.region_type} onChange={(v) => setA({ ...a, region_type: v })} options={[["coastal", "Coastal"], ["plains", "Plains"], ["hilly", "Hilly"]]} />
            </Field>
            <YesNoField label="Works mainly outdoors?" value={a.outdoor_work} onChange={(v) => setA({ ...a, outdoor_work: v })} />
            <div className="grid grid-cols-2 gap-3">
              <Field label="Years working outdoors">
                <input className={inputClass} inputMode="numeric" value={a.outdoor_years} onChange={(e) => setA({ ...a, outdoor_years: e.target.value.replace(/[^\d.]/g, "") })} />
              </Field>
              <Field label="Hours in the sun per day">
                <input className={inputClass} inputMode="decimal" value={a.outdoor_hours_day} onChange={(e) => setA({ ...a, outdoor_hours_day: e.target.value.replace(/[^\d.]/g, "") })} />
              </Field>
            </div>
            <YesNoField label="Wears a hat, cap or sunglasses outdoors?" value={a.uses_sun_protection} onChange={(v) => setA({ ...a, uses_sun_protection: v })} />
            <YesNoField label="Can read and write?" value={a.can_read_write} onChange={(v) => setA({ ...a, can_read_write: v })} />
            <div className="grid grid-cols-2 gap-3">
              <YesNoField label="Smokes / beedi?" value={a.smoker} onChange={(v) => setA({ ...a, smoker: v })} />
              <YesNoField label="Cooks with wood / dung?" value={a.kitchen_smoke} onChange={(v) => setA({ ...a, kitchen_smoke: v })} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Height (cm, optional)">
                <input className={inputClass} inputMode="numeric" value={a.height_cm} onChange={(e) => setA({ ...a, height_cm: e.target.value.replace(/[^\d.]/g, "") })} />
              </Field>
              <Field label="Weight (kg, optional)">
                <input className={inputClass} inputMode="numeric" value={a.weight_kg} onChange={(e) => setA({ ...a, weight_kg: e.target.value.replace(/[^\d.]/g, "") })} />
              </Field>
            </div>
          </div>
        </Card>
      )}

      {step === 2 && (
        <Card>
          <div className="grid gap-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <YesNoField label="Gritty / sandy feeling in the eye?" value={a.gritty_eyes} onChange={(v) => setA({ ...a, gritty_eyes: v })} />
              <YesNoField label="Blurred vision?" value={a.blurred_vision} onChange={(v) => setA({ ...a, blurred_vision: v })} />
              <YesNoField label="Eye often red / irritated?" value={a.redness} onChange={(v) => setA({ ...a, redness: v })} />
              <YesNoField label="Eye often watering?" value={a.watering} onChange={(v) => setA({ ...a, watering: v })} />
              <YesNoField label="Has noticed a growth on the eye?" value={a.growth_noticed} onChange={(v) => setA({ ...a, growth_noticed: v })} />
            </div>
            <Field label="Look at the eye. Which picture matches best? (your own check)">
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {[0, 1, 2, 3].map((g) => (
                  <button
                    key={g}
                    type="button"
                    onClick={() => setA({ ...a, asha_grade: String(g) })}
                    className={cn("rounded-lg border p-2 text-left", a.asha_grade === String(g) ? "border-primary ring-2 ring-primary" : "border-border")}
                  >
                    <EyeGradeIcon grade={g} />
                    <p className="mt-1 text-xs font-medium">{g === 0 ? "No growth" : `Grade ${g}`}</p>
                    <p className="text-[11px] leading-tight text-muted-foreground">{GRADE_TEXT[g]}</p>
                  </button>
                ))}
              </div>
              <button type="button" onClick={() => setA({ ...a, asha_grade: "" })} className="mt-1 text-xs underline text-muted-foreground">Not sure</button>
            </Field>
            {a.asha_grade && a.asha_grade !== "0" && (
              <Field label="How does the growth look?">
                <Choice
                  value={a.lesion_appearance}
                  onChange={(v) => setA({ ...a, lesion_appearance: v })}
                  options={[["thin", "Thin, pale (vessels clearly seen)"], ["moderate", "In between"], ["fleshy", "Thick, red, fleshy"]]}
                />
              </Field>
            )}
          </div>
        </Card>
      )}

      {step === 3 && (
        <Card>
          <div className="space-y-3">
            <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
              <li>Good daylight, no flash glare on the eye.</li>
              <li>Ask the person to look straight ahead and open the eye wide.</li>
              <li>Fill the frame with one eye, from about 10-15 cm. Tap the screen to focus.</li>
            </ul>
            {cameraOpen ? (
              <CameraCapture
                eye={eye}
                analyze={livePreview}
                onCapture={(file) => { setPhoto(file); setCameraOpen(false); }}
                onClose={() => setCameraOpen(false)}
              />
            ) : (
              <>
                <div className={cn("flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed p-6 text-sm", fieldErrors.photo ? "border-destructive" : "border-border")}>
                  {preview ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={preview} alt="Eye photo preview" className="max-h-72 rounded-lg" />
                  ) : (
                    <>
                      <Camera className="size-8 text-muted-foreground" />
                      <span>Take a photo of the {eye} eye</span>
                    </>
                  )}
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <button type="button" onClick={() => setCameraOpen(true)} className="inline-flex items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground">
                    <Smartphone className="size-4" /> {photo ? "Retake with camera" : "Take photo with camera"}
                  </button>
                  <label className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-lg border border-border px-4 py-2.5 text-sm">
                    <Upload className="size-4" /> {photo ? "Choose a different photo" : "Upload from gallery"}
                    <input type="file" accept="image/*" className="sr-only" onChange={(e) => setPhoto(e.target.files?.[0] || null)} />
                  </label>
                </div>
                <p className="text-xs text-muted-foreground">The camera shows an eye-shaped box: keep the eye inside it until the box turns green, then capture. On a phone the rear camera is used; on a Mac, a connected iPhone is picked automatically.</p>
              </>
            )}
            {fieldErrors.photo && <p className="text-xs text-destructive">{fieldErrors.photo}</p>}
            {photo && !cameraOpen && <p className="text-xs text-muted-foreground">{photo.name} &middot; {(photo.size / 1024).toFixed(0)} KB</p>}
          </div>
        </Card>
      )}

      <div className="flex items-center justify-between gap-3">
        <button type="button" onClick={() => setStep((x) => Math.max(0, x - 1))} disabled={step === 0 || submitting} className="rounded-lg border border-border px-4 py-2.5 text-sm disabled:opacity-40">
          Back
        </button>
        {step < STEPS.length - 1 ? (
          <button type="button" onClick={next} className="rounded-lg bg-primary px-5 py-2.5 text-sm font-medium text-primary-foreground">Next</button>
        ) : (
          <button type="button" onClick={submit} disabled={submitting} className="inline-flex items-center gap-2 rounded-lg bg-primary px-5 py-2.5 text-sm font-medium text-primary-foreground disabled:opacity-60">
            {submitting ? "Analysing..." : "Analyse & create report"}
          </button>
        )}
      </div>

      {submitting && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 px-4 backdrop-blur-sm" role="status" aria-live="polite">
          <div className="w-full max-w-sm rounded-xl border border-border bg-card p-6 shadow-lg">
            <p className="mb-1 text-lg font-semibold">Analysing the {eye} eye</p>
            <p className="mb-4 text-xs text-muted-foreground">The AI pipeline is running. This takes a few seconds.</p>
            <PipelineProgress active={progress} />
          </div>
        </div>
      )}
    </div>
  );
}

function Field({ label, error, className, children }: { label: string; error?: string; className?: string; children: React.ReactNode }) {
  return (
    <div className={className}>
      <span className="mb-1 block text-xs font-medium text-muted-foreground">{label}</span>
      {children}
      {error && <span className="text-xs text-destructive">{error}</span>}
    </div>
  );
}

function Choice({ value, onChange, options }: { value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map(([v, label]) => (
        <button
          key={v}
          type="button"
          onClick={() => onChange(v)}
          aria-pressed={value === v}
          className={cn("rounded-lg border px-3 py-2 text-sm", value === v ? "border-primary bg-primary text-primary-foreground" : "border-border bg-background")}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

function YesNoField({ label, value, onChange }: { label: string; value: YesNo; onChange: (v: YesNo) => void }) {
  return (
    <Field label={label}>
      <Choice value={value} onChange={(v) => onChange(v as YesNo)} options={[["yes", "Yes"], ["no", "No"]]} />
    </Field>
  );
}

/** Simple front view of an eye: white sclera, brown iris (cornea), black pupil, red wedge from the nasal side. */
function EyeGradeIcon({ grade }: { grade: number }) {
  // cornea edge (limbus) at x=29, pupil margin at x=42
  const tip = [0, 33, 39, 46][grade];
  return (
    <svg viewBox="0 0 100 60" className="w-full" aria-hidden>
      <path d="M2 30 Q50 -8 98 30 Q50 68 2 30 Z" fill="#fff" stroke="#8C7B70" strokeWidth="1.5" />
      <circle cx="50" cy="30" r="21" fill="#8a5a3c" />
      <circle cx="50" cy="30" r="8" fill="#1f1a17" />
      {grade > 0 && <path d={`M6 22 L${tip} 28 L${tip} 32 L6 38 Z`} fill="#d9534f" opacity="0.85" />}
    </svg>
  );
}
