"use client";

import { useState } from "react";
import { MapPin } from "lucide-react";
import { inputClass } from "@/components/asha/ui";
import type { PatientInput } from "@/services/asha-api";
import { cn } from "@/lib/utils";

export const OCCUPATIONS = [
  "Farmer / agricultural labourer",
  "Fisherman",
  "Construction / outdoor labourer",
  "Street vendor",
  "Driver",
  "Homemaker",
  "Other",
];

export type PatientFormValue = {
  name: string;
  phone: string;
  age: string;
  sex: string;
  village: string;
  occupation: string;
  notes: string;
  latitude: number | null;
  longitude: number | null;
};

export const emptyPatient = (village = ""): PatientFormValue => ({
  name: "", phone: "", age: "", sex: "", village, occupation: "", notes: "", latitude: null, longitude: null,
});

export function toPatientInput(v: PatientFormValue): PatientInput {
  return {
    name: v.name.trim(),
    phone: v.phone.trim() || null,
    age: v.age ? Number(v.age) : null,
    sex: v.sex || null,
    village: v.village.trim() || null,
    occupation: v.occupation || null,
    notes: v.notes.trim() || null,
    latitude: v.latitude,
    longitude: v.longitude,
  };
}

export function validatePatient(v: PatientFormValue): Record<string, string> {
  const fe: Record<string, string> = {};
  if (!v.name.trim()) fe.name = "Required";
  if (!v.age || Number(v.age) < 1 || Number(v.age) > 110) fe.age = "Enter age 1-110";
  if (!v.sex) fe.sex = "Select";
  if (v.phone && v.phone.replace(/\D/g, "").length < 10) fe.phone = "10-digit mobile";
  return fe;
}

export function PatientFields({
  value,
  onChange,
  errors = {},
  showNotes = true,
}: {
  value: PatientFormValue;
  onChange: (v: PatientFormValue) => void;
  errors?: Record<string, string>;
  showNotes?: boolean;
}) {
  const [locating, setLocating] = useState(false);
  const set = <K extends keyof PatientFormValue>(k: K, v: PatientFormValue[K]) => onChange({ ...value, [k]: v });

  const gps = () => {
    if (!navigator.geolocation) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        onChange({ ...value, latitude: pos.coords.latitude, longitude: pos.coords.longitude });
        setLocating(false);
      },
      () => setLocating(false),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Full name *" error={errors.name} className="sm:col-span-2">
        <input className={inputClass} value={value.name} onChange={(e) => set("name", e.target.value)} aria-invalid={!!errors.name} />
      </Field>
      <Field label="Age *" error={errors.age}>
        <input className={inputClass} inputMode="numeric" value={value.age} onChange={(e) => set("age", e.target.value.replace(/\D/g, ""))} aria-invalid={!!errors.age} />
      </Field>
      <Field label="Sex *" error={errors.sex}>
        <div className="flex gap-2">
          {[["male", "Male"], ["female", "Female"], ["other", "Other"]].map(([v, l]) => (
            <button key={v} type="button" onClick={() => set("sex", v)} aria-pressed={value.sex === v}
              className={cn("rounded-lg border px-3 py-2 text-sm", value.sex === v ? "border-primary bg-primary text-primary-foreground" : "border-border bg-background")}>
              {l}
            </button>
          ))}
        </div>
      </Field>
      <Field label="Mobile number" error={errors.phone}>
        <input className={inputClass} inputMode="tel" value={value.phone} onChange={(e) => set("phone", e.target.value)} aria-invalid={!!errors.phone} />
      </Field>
      <Field label="Village / area">
        <input className={inputClass} value={value.village} onChange={(e) => set("village", e.target.value)} />
      </Field>
      <Field label="Main work">
        <select className={inputClass} value={value.occupation} onChange={(e) => set("occupation", e.target.value)}>
          <option value="">Select...</option>
          {OCCUPATIONS.map((o) => <option key={o}>{o}</option>)}
        </select>
      </Field>
      <Field label="Home location (finds the nearest eye doctor)">
        <button type="button" onClick={gps} className="flex items-center gap-2 rounded-lg border border-border px-3 py-2.5 text-sm">
          <MapPin className="size-4" />
          {value.latitude != null ? `GPS set (${value.latitude.toFixed(3)}, ${value.longitude?.toFixed(3)})` : locating ? "Getting GPS..." : "Use GPS"}
        </button>
      </Field>
      {showNotes && (
        <Field label="Notes" className="sm:col-span-2">
          <textarea className={inputClass} rows={2} value={value.notes} onChange={(e) => set("notes", e.target.value)} placeholder="e.g. uses reading glasses, diabetic" />
        </Field>
      )}
    </div>
  );
}

export function Field({ label, error, className, children }: { label: string; error?: string; className?: string; children: React.ReactNode }) {
  return (
    <div className={className}>
      <span className="mb-1 block text-xs font-medium text-muted-foreground">{label}</span>
      {children}
      {error && <span className="text-xs text-destructive">{error}</span>}
    </div>
  );
}
