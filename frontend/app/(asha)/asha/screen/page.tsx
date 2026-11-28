"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Camera, Loader2, MapPin } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import { AshaApiError, createScreening } from "@/services/asha-api";
import { Card, ErrorBanner, GRADE_TEXT, inputClass } from "@/components/asha/ui";
import { cn } from "@/lib/utils";

const STEPS = ["Person", "Sun exposure", "Eye check", "Photo"];
const OCCUPATIONS = ["Farmer / agricultural labourer", "Fisherman", "Construction / outdoor labourer", "Street vendor", "Driver", "Homemaker", "Other"];

type YesNo = "" | "yes" | "no";

export default function NewScreening() {
  const { token, user, logout } = useLocalAuth();
  const router = useRouter();
  const [step, setStep] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);
  const [coords, setCoords] = useState<{ latitude: number; longitude: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [photo, setPhoto] = useState<File | null>(null);

  const [p, setP] = useState({
    person_name: "", person_phone: "", age: "", sex: "", village: user?.village || "", occupation: "", eye: "right",
  });
  const [a, setA] = useState({
    region_type: "", outdoor_work: "" as YesNo, outdoor_years: "", outdoor_hours_day: "", uses_sun_protection: "" as YesNo,
    can_read_write: "" as YesNo, smoker: "" as YesNo, kitchen_smoke: "" as YesNo, height_cm: "", weight_kg: "",
    gritty_eyes: "" as YesNo, blurred_vision: "" as YesNo, redness: "" as YesNo, growth_noticed: "" as YesNo,
    lesion_appearance: "", asha_grade: "",
  });

  const preview = useMemo(() => (photo ? URL.createObjectURL(photo) : null), [photo]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  // Sensible defaults from the occupation; the ASHA worker can still change them.
  const setOccupation = (occupation: string) => {
    setP((x) => ({ ...x, occupation }));
    setA((x) => ({
      ...x,
      region_type: occupation.startsWith("Fisherman") && !x.region_type ? "coastal" : x.region_type,
      outdoor_work: /(Farmer|Fisherman|Construction|vendor|Driver)/i.test(occupation) && !x.outdoor_work ? "yes" : x.outdoor_work,
    }));
  };

  const getGps = () => {
    if (!navigator.geolocation) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => { setCoords({ latitude: pos.coords.latitude, longitude: pos.coords.longitude }); setLocating(false); },
      () => setLocating(false),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const validateStep = (s: number) => {
    const fe: Record<string, string> = {};
    if (s === 0) {
      if (!p.person_name.trim()) fe.person_name = "Required";
      if (!p.age || Number(p.age) < 5 || Number(p.age) > 110) fe.age = "Enter age 5-110";
      if (!p.sex) fe.sex = "Select";
      if (p.person_phone && p.person_phone.replace(/\D/g, "").length < 10) fe.person_phone = "10-digit mobile";
    }
    if (s === 1 && !a.region_type) fe.region_type = "Select the area type";
    if (s === 3 && !photo) fe.photo = "Take or upload a photo of the eye";
    setFieldErrors(fe);
    return Object.keys(fe).length === 0;
  };

  const next = () => { if (validateStep(step)) setStep((x) => Math.min(STEPS.length - 1, x + 1)); };

  const submit = async () => {
    if (!validateStep(3) || !photo) return;
    setSubmitting(true);
    setError(null);
    try {
      const payload = {
        ...p,
        ...(coords || {}),
        answers: { ...a, age: p.age, sex: p.sex, occupation: p.occupation },
      };
      const result = await createScreening(token || "", photo, payload);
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
        {STEPS.map((s, i) => (
          <li key={s}>
            <button type="button" onClick={() => i < step && setStep(i)} className="w-full text-left">
              <div className={cn("h-1.5 rounded-full", i <= step ? "bg-primary" : "bg-muted")} />
              <span className={cn("mt-1 block text-[11px]", i === step ? "font-medium" : "text-muted-foreground")}>{i + 1}. {s}</span>
            </button>
          </li>
        ))}
      </ol>

      <ErrorBanner message={error} />

      {step === 0 && (
        <Card>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Full name *" error={fieldErrors.person_name} className="sm:col-span-2">
              <input className={inputClass} value={p.person_name} onChange={(e) => setP({ ...p, person_name: e.target.value })} aria-invalid={!!fieldErrors.person_name} />
            </Field>
            <Field label="Age *" error={fieldErrors.age}>
              <input className={inputClass} inputMode="numeric" value={p.age} onChange={(e) => setP({ ...p, age: e.target.value.replace(/\D/g, "") })} aria-invalid={!!fieldErrors.age} />
            </Field>
            <Field label="Sex *" error={fieldErrors.sex}>
              <Choice value={p.sex} onChange={(v) => setP({ ...p, sex: v })} options={[["male", "Male"], ["female", "Female"]]} />
            </Field>
            <Field label="Mobile (to track repeat visits)" error={fieldErrors.person_phone}>
              <input className={inputClass} inputMode="tel" value={p.person_phone} onChange={(e) => setP({ ...p, person_phone: e.target.value })} aria-invalid={!!fieldErrors.person_phone} />
            </Field>
            <Field label="Village / area">
              <input className={inputClass} value={p.village} onChange={(e) => setP({ ...p, village: e.target.value })} />
            </Field>
            <Field label="Main work" className="sm:col-span-2">
              <select className={inputClass} value={p.occupation} onChange={(e) => setOccupation(e.target.value)}>
                <option value="">Select...</option>
                {OCCUPATIONS.map((o) => <option key={o}>{o}</option>)}
              </select>
            </Field>
            <Field label="Which eye are you photographing?">
              <Choice value={p.eye} onChange={(v) => setP({ ...p, eye: v })} options={[["right", "Right eye"], ["left", "Left eye"]]} />
            </Field>
            <Field label="Location (finds the nearest eye doctor)">
              <button type="button" onClick={getGps} className="flex items-center gap-2 rounded-lg border border-border px-3 py-2.5 text-sm">
                <MapPin className="size-4" />
                {coords ? `GPS set (${coords.latitude.toFixed(3)}, ${coords.longitude.toFixed(3)})` : locating ? "Getting GPS..." : "Use GPS"}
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
            <label className={cn("flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed p-6 text-sm", fieldErrors.photo ? "border-destructive" : "border-border")}>
              {preview ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={preview} alt="Eye photo preview" className="max-h-72 rounded-lg" />
              ) : (
                <>
                  <Camera className="size-8 text-muted-foreground" />
                  <span>Tap to take a photo of the {p.eye} eye</span>
                </>
              )}
              <input type="file" accept="image/*" capture="environment" className="sr-only" onChange={(e) => setPhoto(e.target.files?.[0] || null)} />
            </label>
            {fieldErrors.photo && <p className="text-xs text-destructive">{fieldErrors.photo}</p>}
            {photo && <p className="text-xs text-muted-foreground">{photo.name} &middot; {(photo.size / 1024).toFixed(0)} KB &middot; tap the photo to retake</p>}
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
            {submitting && <Loader2 className="size-4 animate-spin" />}
            {submitting ? "Analysing..." : "Analyse & create report"}
          </button>
        )}
      </div>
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
